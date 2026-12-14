import unittest
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from unittest.mock import Mock, patch
from uuid import uuid4

import requests

from app import create_app
from app.extensions import db
from app.models.costos import GastoRuta
from app.models.empresa import Empresa
from app.models.flota import Chofer, DocumentacionChofer, DocumentacionVehiculo, Vehiculo
from app.models.operacion import PaqueteTuristico, Servicio, Solicitud
from app.models.seguridad import Rol, Usuario, UsuarioRol
from app.models.sync import EventoSync
from app.services.asignacion import (
    _driver_documents_are_current,
    _driver_is_available,
    _workload_for_driver,
    generar_alternativas,
)
from app.services.costos import _calculate
from app.services.estado import cambiar_estado
from app.services.liquidacion import cerrar_liquidacion, conciliar_liquidacion
from app.services.sync import procesar_evento
from app.utils.osrm import calculate_tramos, optimize_waypoints, route_leg, route_waypoints
from app.utils.security import hash_password, issue_access_token, verify_password
from app.utils.tenant import get_current_empresa_id, set_tenant_context


class AppStatusTests(unittest.TestCase):
    @patch("app.requests.get")
    def test_health_checks_database_and_osrm(self, get):
        response_body = Mock()
        response_body.json.return_value = {"code": "Ok", "routes": [{}]}
        response_body.raise_for_status.return_value = None
        get.return_value = response_body
        app = create_app("testing")

        response = app.test_client().get("/ready")

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json["status"], "ok")
        self.assertEqual(response.json["checks"], {"postgresql": "ok", "osrm": "ok"})
        self.assertEqual(response.headers["X-Content-Type-Options"], "nosniff")
        with app.app_context():
            db.session.remove()
            db.engine.dispose()

    @patch("app.requests.get", side_effect=requests.Timeout("OSRM unavailable"))
    def test_health_reports_degraded_when_osrm_is_unavailable(self, get):
        app = create_app("testing")

        response = app.test_client().get("/health")

        self.assertEqual(response.status_code, 503)
        self.assertEqual(response.json["status"], "degraded")
        self.assertEqual(response.json["checks"]["osrm"], "error")
        with app.app_context():
            db.session.remove()
            db.engine.dispose()


class OsrmTests(unittest.TestCase):
    def setUp(self):
        self.app = create_app("testing")
        self.context = self.app.app_context()
        self.context.push()

    def tearDown(self):
        self.context.pop()

    @patch("app.utils.osrm.requests.get")
    def test_route_uses_lon_lat_geojson_and_five_second_timeout(self, get):
        get.return_value.json.return_value = {
            "code": "Ok",
            "routes": [{"distance": 1234, "duration": 120, "geometry": {"type": "LineString"}}],
        }
        get.return_value.raise_for_status.return_value = None

        result = route_leg((-68.1, -16.5), (-68.2, -16.6))

        self.assertEqual(result["distance_km"], 1.23)
        self.assertEqual(result["duration_min"], 2.0)
        args, kwargs = get.call_args
        self.assertIn("-68.1,-16.5;-68.2,-16.6", args[0])
        self.assertEqual(kwargs["params"], {"overview": "full", "geometries": "geojson"})
        self.assertEqual(kwargs["timeout"], 5)

    @patch("app.utils.osrm.requests.get")
    def test_route_waypoints_calculates_each_leg_in_order(self, get):
        geometry = {
            "type": "LineString",
            "coordinates": [[-68.1, -16.5], [-68.2, -16.6], [-68.3, -16.7]],
        }
        get.return_value.json.return_value = {
            "code": "Ok",
            "routes": [
                {
                    "distance": 6000,
                    "duration": 900,
                    "geometry": geometry,
                    "legs": [
                        {"distance": 2000, "duration": 300},
                        {"distance": 4000, "duration": 600},
                    ],
                }
            ],
        }
        get.return_value.raise_for_status.return_value = None

        result = route_waypoints([(-68.1, -16.5), (-68.2, -16.6), (-68.3, -16.7)])

        self.assertEqual(result["distance_km"], 6.0)
        self.assertEqual(result["duration_min"], 15.0)
        self.assertEqual(
            result["legs"],
            [
                {"distance_km": 2.0, "duration_min": 5.0},
                {"distance_km": 4.0, "duration_min": 10.0},
            ],
        )
        self.assertEqual(result["geometry"], geometry)
        args, kwargs = get.call_args
        self.assertIn("-68.1,-16.5;-68.2,-16.6;-68.3,-16.7", args[0])
        self.assertEqual(kwargs["timeout"], 5)

    def test_route_waypoints_rejects_too_few_points(self):
        with self.assertRaisesRegex(ValueError, "entre 2 y 25"):
            route_waypoints([(-68.1, -16.5)])

    @patch("app.utils.osrm.requests.get")
    def test_optimize_waypoints_returns_osrm_order_and_split_metrics(self, get):
        geometry = {"type": "LineString", "coordinates": [[-68.1, -16.5], [-68.3, -16.7]]}
        get.return_value.json.return_value = {
            "code": "Ok",
            "trips": [
                {
                    "distance": 5000,
                    "duration": 600,
                    "geometry": geometry,
                    "legs": [
                        {"distance": 2000, "duration": 240},
                        {"distance": 3000, "duration": 360},
                    ],
                }
            ],
            "waypoints": [
                {"waypoint_index": 0},
                {"waypoint_index": 2},
                {"waypoint_index": 1},
            ],
        }
        get.return_value.raise_for_status.return_value = None

        route = optimize_waypoints(
            [(-68.1, -16.5), (-68.2, -16.6), (-68.3, -16.7)]
        )

        self.assertEqual(route["waypoint_order"], [0, 2, 1])
        self.assertEqual(route["distance_km"], 5.0)
        self.assertEqual(route["legs"][0]["distance_km"], 2.0)
        self.assertEqual(route["geometry"], geometry)
        args, kwargs = get.call_args
        self.assertIn("/trip/v1/driving/", args[0])
        self.assertEqual(kwargs["params"]["roundtrip"], "false")
        self.assertEqual(kwargs["timeout"], 5)

    @patch("app.utils.osrm.route_leg")
    def test_one_failed_leg_falls_back_for_both_legs(self, route):
        route.side_effect = [
            {"distance_km": 10.0, "duration_min": 20.0, "geometry": {"type": "LineString"}},
            requests.Timeout("OSRM timeout"),
        ]

        first, second = calculate_tramos(
            (-68.1, -16.5),
            (-68.2, -16.6),
            (-68.3, -16.7),
            42.5,
        )

        self.assertEqual(first["distance_km"], 0.0)
        self.assertEqual(second["distance_km"], 42.5)
        self.assertIsNone(first["geometry"])
        self.assertIsNone(second["geometry"])
        self.assertEqual(first["fuente_distancia"], "fallback")
        self.assertEqual(second["fuente_distancia"], "fallback")


class CostTests(unittest.TestCase):
    def test_cost_includes_empty_kilometre_penalty(self):
        result = _calculate(
            distance_empty_km=10,
            distance_tour_km=20,
            consumption_km_per_litre=10,
            fuel_price_per_litre=4,
            daily_per_diem=100,
            days=2,
            eligible_people=1,
            tolls=5,
        )

        self.assertEqual(result["costo_combustible"], 12.0)
        self.assertEqual(result["costo_viaticos"], 200.0)
        self.assertEqual(result["penalizacion_km_vacio"], 20.0)
        self.assertEqual(result["costo_estimado"], 237.0)

    def test_cost_rejects_invalid_values(self):
        valid = {
            "distance_empty_km": Decimal("1"),
            "distance_tour_km": Decimal("2"),
            "consumption_km_per_litre": Decimal("5"),
            "fuel_price_per_litre": Decimal("4"),
            "daily_per_diem": Decimal("10"),
            "days": 1,
            "eligible_people": 1,
            "tolls": Decimal("0"),
        }
        invalid_cases = (
            {"consumption_km_per_litre": Decimal("0")},
            {"days": 0},
            {"eligible_people": -1},
            {"distance_empty_km": Decimal("-1")},
            {"fuel_price_per_litre": Decimal("NaN")},
        )
        for invalid_values in invalid_cases:
            with self.subTest(values=invalid_values):
                with self.assertRaises(ValueError):
                    _calculate(**(valid | invalid_values))


class SharedServiceTests(unittest.TestCase):
    def setUp(self):
        self.app = create_app("testing")
        self.context = self.app.app_context()
        self.context.push()
        db.create_all()

    def tearDown(self):
        db.session.remove()
        db.drop_all()
        db.engine.dispose()
        self.context.pop()

    def test_sync_event_is_idempotent(self):
        payload = {"offline": True}

        first, first_duplicate = procesar_evento(1, "sync-key-1", "gasto", payload)
        db.session.commit()
        second, second_duplicate = procesar_evento(1, "sync-key-1", "gasto", payload)

        self.assertIsInstance(first, EventoSync)
        self.assertTrue(first.procesado)
        self.assertFalse(first_duplicate)
        self.assertEqual(second.id, first.id)
        self.assertTrue(second_duplicate)

    def test_liquidation_reconciles_costs_and_becomes_immutable(self):
        company = Empresa(nombre="Empresa liquidación test")
        db.session.add(company)
        db.session.flush()
        package = PaqueteTuristico(
            empresa_id=company.id,
            nombre="Tour liquidación",
            destino_latitud=-16.6,
            destino_longitud=-68.2,
            distancia_estimada_km=10,
        )
        vehicle = Vehiculo(
            empresa_id=company.id,
            placa="LIQ-001",
            tipo="Bus",
            capacidad=10,
            rendimiento_km_l=5,
        )
        driver = Chofer(
            empresa_id=company.id,
            nombre="Chofer liquidación",
            licencia_categoria="C",
            licencia_vigencia=datetime(2035, 1, 1).date(),
        )
        db.session.add_all([package, vehicle, driver])
        db.session.flush()
        request = Solicitud(
            empresa_id=company.id,
            paquete_id=package.id,
            pasajeros=1,
            hotel_nombre="Hotel liquidación",
            hotel_latitud=-16.5,
            hotel_longitud=-68.1,
            salida=datetime(2030, 1, 1, 8, tzinfo=UTC),
            retorno=datetime(2030, 1, 1, 12, tzinfo=UTC),
        )
        db.session.add(request)
        db.session.flush()
        service = Servicio(
            empresa_id=company.id,
            solicitud_id=request.id,
            vehiculo_id=vehicle.id,
            chofer_id=driver.id,
            estado="Liquidado",
            costo_estimado=Decimal("100.00"),
        )
        db.session.add(service)
        db.session.flush()
        db.session.add(
            GastoRuta(
                empresa_id=company.id,
                servicio_id=service.id,
                tipo="Combustible",
                monto=Decimal("25.50"),
            )
        )
        db.session.commit()

        with self.assertRaisesRegex(ValueError, "debe estar en estado Liquidado"):
            conciliar_liquidacion(Mock(id=999, estado="Finalizado"), company.id)

        settlement = conciliar_liquidacion(service, company.id)
        self.assertEqual(settlement.monto_total, Decimal("125.50"))
        db.session.commit()
        closed = cerrar_liquidacion(settlement)
        self.assertTrue(closed.cerrado)
        self.assertIsNotNone(closed.cerrada_at)
        db.session.commit()
        with self.assertRaisesRegex(ValueError, "cerrada e inmutable"):
            conciliar_liquidacion(service, company.id)

    def test_password_hash_verification(self):
        password_hash = hash_password("password-de-prueba")

        self.assertTrue(verify_password(password_hash, "password-de-prueba"))
        self.assertFalse(verify_password(password_hash, "otra-password"))
        self.assertFalse(verify_password(None, "password-de-prueba"))
        with self.assertRaisesRegex(ValueError, "no puede estar vacía"):
            hash_password("")


class TenantContextTests(unittest.TestCase):
    def setUp(self):
        self.app = create_app("testing")
        self.context = self.app.app_context()
        self.context.push()

    def tearDown(self):
        db.session.remove()
        db.engine.dispose()
        self.context.pop()

    def test_tenant_context_is_validated_and_available(self):
        self.assertEqual(set_tenant_context("17"), 17)
        self.assertEqual(get_current_empresa_id(), 17)
        with self.assertRaisesRegex(ValueError, "entero positivo"):
            set_tenant_context(True)
        with self.assertRaisesRegex(ValueError, "entero positivo"):
            set_tenant_context(0)

    def test_missing_tenant_context_is_explicit(self):
        with self.assertRaisesRegex(RuntimeError, "No hay contexto de empresa"):
            get_current_empresa_id()


class AssignmentTests(unittest.TestCase):
    def setUp(self):
        self.app = create_app("testing")
        self.context = self.app.app_context()
        self.context.push()
        db.create_all()

    def tearDown(self):
        db.session.remove()
        db.drop_all()
        db.engine.dispose()
        self.context.pop()

    def _create_candidate(self, document_expiry):
        company = Empresa(
            nombre="Empresa test",
            activo=True,
            base_latitud=-16.5,
            base_longitud=-68.1,
        )
        db.session.add(company)
        db.session.flush()
        package = PaqueteTuristico(
            empresa_id=company.id,
            nombre="Tour test",
            destino_latitud=-16.6,
            destino_longitud=-68.2,
            distancia_estimada_km=10,
            viatico_diario=0,
            dias=1,
            activo=True,
        )
        vehicle = Vehiculo(
            empresa_id=company.id,
            placa="TEST-001",
            tipo="Bus",
            capacidad=20,
            rendimiento_km_l=5,
            combustible="Gasolina",
            operativo=True,
        )
        driver = Chofer(
            empresa_id=company.id,
            nombre="Chofer test",
            licencia_categoria="C",
            licencia_vigencia=datetime(2031, 1, 1).date(),
            activo=True,
        )
        db.session.add_all([package, vehicle, driver])
        db.session.flush()
        db.session.add_all(
            [
                DocumentacionVehiculo(
                    empresa_id=company.id,
                    vehiculo_id=vehicle.id,
                    tipo="SOAT",
                    vence=document_expiry,
                ),
                DocumentacionVehiculo(
                    empresa_id=company.id,
                    vehiculo_id=vehicle.id,
                    tipo="ITV",
                    vence=document_expiry,
                ),
            ]
        )
        service_request = Solicitud(
            empresa_id=company.id,
            paquete_id=package.id,
            pasajeros=10,
            personas_derecho_viatico=1,
            hotel_nombre="Hotel test",
            hotel_latitud=-16.55,
            hotel_longitud=-68.15,
            salida=datetime(2030, 1, 2, 8, tzinfo=UTC),
            retorno=datetime(2030, 1, 2, 12, tzinfo=UTC),
        )
        db.session.add(service_request)
        db.session.commit()
        from flask import g

        g.empresa_id = company.id
        return service_request

    @patch("app.services.asignacion.calculate_tramos")
    def test_valid_documents_produce_top_three_contract(self, route):
        route.return_value = (
            {"distance_km": 5.0, "duration_min": 15.0, "geometry": None},
            {"distance_km": 10.0, "duration_min": 30.0, "geometry": {"type": "LineString"}},
        )
        service_request = self._create_candidate(datetime(2030, 1, 3).date())

        alternatives = generar_alternativas(service_request.id)

        self.assertEqual(len(alternatives), 1)
        self.assertEqual(alternatives[0]["vehiculo_id"], 1)
        self.assertEqual(alternatives[0]["chofer_id"], 1)
        self.assertIn("justificacion_ranking", alternatives[0])
        self.assertEqual(alternatives[0]["fuente_distancia"], "osrm")
        self.assertEqual(alternatives[0]["geometry"]["type"], "FeatureCollection")
        self.assertEqual(
            [feature["properties"]["tramo"] for feature in alternatives[0]["geometry"]["features"]],
            ["A", "B"],
        )

    @patch("app.services.asignacion.calculate_tramos")
    def test_vehicle_with_document_expiring_before_return_is_not_eligible(self, route):
        route.return_value = (
            {"distance_km": 0.0, "duration_min": 0.0, "geometry": None},
            {"distance_km": 10.0, "duration_min": 60.0, "geometry": None},
        )
        service_request = self._create_candidate(datetime(2030, 1, 1).date())

        alternatives = generar_alternativas(service_request.id)

        self.assertEqual(alternatives, [])

    @patch("app.services.asignacion.calculate_tramos")
    def test_vehicle_with_overlapping_service_is_not_eligible(self, route):
        route.return_value = (
            {"distance_km": 0.0, "duration_min": 0.0, "geometry": None},
            {"distance_km": 10.0, "duration_min": 60.0, "geometry": None},
        )
        service_request = self._create_candidate(datetime(2030, 1, 3).date())
        company_id = service_request.empresa_id
        other_driver = Chofer(
            empresa_id=company_id,
            nombre="Otro chofer",
            licencia_categoria="C",
            licencia_vigencia=datetime(2031, 1, 1).date(),
            activo=True,
        )
        db.session.add(other_driver)
        db.session.flush()
        overlapping_request = Solicitud(
            empresa_id=company_id,
            paquete_id=service_request.paquete_id,
            pasajeros=5,
            personas_derecho_viatico=0,
            hotel_nombre="Hotel existente",
            hotel_latitud=-16.55,
            hotel_longitud=-68.15,
            salida=datetime(2030, 1, 2, 10, tzinfo=UTC),
            retorno=datetime(2030, 1, 2, 13, tzinfo=UTC),
        )
        db.session.add(overlapping_request)
        db.session.flush()
        db.session.add(
            Servicio(
                empresa_id=company_id,
                solicitud_id=overlapping_request.id,
                vehiculo_id=1,
                chofer_id=other_driver.id,
                duracion_estimada_min=60,
            )
        )
        db.session.commit()

        alternatives = generar_alternativas(service_request.id)

        self.assertEqual(alternatives, [])

    def test_driver_workload_uses_associated_service_for_daily_limit(self):
        candidate = Solicitud(
            salida=datetime(2030, 1, 2, 8, tzinfo=UTC),
            retorno=datetime(2030, 1, 2, 10, tzinfo=UTC),
        )
        previous = Solicitud(
            id=55,
            salida=datetime(2030, 1, 1, 10, tzinfo=UTC),
            retorno=datetime(2030, 1, 2, 0, tzinfo=UTC),
        )
        previous_service = Servicio(
            solicitud_id=previous.id,
            estado="Confirmado",
            duracion_estimada_min=60,
        )

        available, recent_count = _driver_is_available(
            candidate,
            [previous_service],
            {previous.id: previous},
            proposed_duration_min=60,
        )

        self.assertTrue(available)
        self.assertEqual(recent_count, 0)

    def test_driver_ranking_counts_workload_only_from_last_seven_days(self):
        now = datetime.now(UTC)
        recent_request = Solicitud(
            id=70,
            salida=now - timedelta(days=6),
            retorno=now - timedelta(days=6) + timedelta(hours=2),
        )
        older_request = Solicitud(
            id=71,
            salida=now - timedelta(days=8),
            retorno=now - timedelta(days=8) + timedelta(hours=2),
        )
        services = [
            Servicio(solicitud_id=recent_request.id, estado="Confirmado"),
            Servicio(solicitud_id=older_request.id, estado="Confirmado"),
        ]

        assigned, recent_count = _workload_for_driver(
            services,
            {recent_request.id: recent_request, older_request.id: older_request},
        )

        self.assertEqual(len(assigned), 2)
        self.assertEqual(recent_count, 1)

    def test_driver_license_field_is_primary_and_other_documents_are_checked(self):
        license_record = DocumentacionChofer(
            tipo="Licencia categoría C",
            vence=datetime(2029, 1, 1).date(),
        )
        medical_record = DocumentacionChofer(
            tipo="Certificado médico",
            vence=datetime(2031, 1, 1).date(),
        )
        return_date = datetime(2030, 1, 1).date()

        self.assertTrue(
            _driver_documents_are_current([license_record, medical_record], return_date)
        )
        medical_record.vence = datetime(2029, 1, 1).date()
        self.assertFalse(
            _driver_documents_are_current([license_record, medical_record], return_date)
        )


class ServiceStateTests(unittest.TestCase):
    def setUp(self):
        self.app = create_app("testing")
        self.context = self.app.app_context()
        self.context.push()
        from flask import g

        g.empresa_id = 1

    def tearDown(self):
        self.context.pop()

    def test_cancellation_requires_reason_and_is_audited(self):
        service = Mock(id=7, estado="Confirmado")
        with patch("app.services.estado.db.session.add") as add:
            with self.assertRaisesRegex(ValueError, "requiere un motivo"):
                cambiar_estado(service, "Cancelado")

            cambiar_estado(
                service,
                "Cancelado",
                usuario_id=3,
                motivo="Cliente canceló el viaje",
            )

        self.assertEqual(service.estado, "Cancelado")
        history = add.call_args.args[0]
        self.assertEqual(history.estado_anterior, "Confirmado")
        self.assertEqual(history.estado_nuevo, "Cancelado")
        self.assertEqual(history.motivo, "Cliente canceló el viaje")

    def test_liquidated_service_cannot_be_changed_even_with_force(self):
        service = Mock(id=8, estado="Liquidado")

        with self.assertRaisesRegex(ValueError, "inmutable"):
            cambiar_estado(
                service,
                "Cancelado",
                motivo="Intento de cambio",
                force=True,
            )


class DriverOwnershipTests(unittest.TestCase):
    def setUp(self):
        self.app = create_app("testing")
        self.app.config["JWT_SECRET_KEY"] = "tests-only-jwt-secret-key-with-32-bytes"
        self.context = self.app.app_context()
        self.context.push()
        db.create_all()

        company = Empresa(nombre="Empresa chofer test", activo=True)
        role = Rol(nombre="Chofer")
        package = PaqueteTuristico(
            empresa_id=1,
            nombre="Tour test",
            destino_latitud=-16.6,
            destino_longitud=-68.2,
            distancia_estimada_km=10,
        )
        db.session.add(company)
        db.session.flush()
        package.empresa_id = company.id
        db.session.add_all([role, package])
        db.session.flush()
        vehicle = Vehiculo(
            empresa_id=company.id,
            placa="OWN-001",
            tipo="Bus",
            capacidad=20,
            rendimiento_km_l=5,
        )
        db.session.add(vehicle)
        db.session.flush()

        users = []
        requests = []
        drivers = []
        for index in (1, 2):
            user = Usuario(
                empresa_id=company.id,
                nombre=f"Chofer {index}",
                email=f"chofer{index}@test.local",
                password_hash="not-used-by-this-test",
            )
            db.session.add(user)
            db.session.flush()
            db.session.add(UsuarioRol(usuario_id=user.id, rol_id=role.id))
            driver = Chofer(
                empresa_id=company.id,
                usuario_id=user.id,
                nombre=user.nombre,
                licencia_categoria="C",
                licencia_vigencia=datetime(2035, 1, 1).date(),
            )
            service_request = Solicitud(
                empresa_id=company.id,
                paquete_id=package.id,
                pasajeros=1,
                hotel_nombre="Hotel test",
                hotel_latitud=-16.5,
                hotel_longitud=-68.1,
                salida=datetime(2030, 1, index, 8, tzinfo=UTC),
                retorno=datetime(2030, 1, index, 10, tzinfo=UTC),
            )
            db.session.add_all([driver, service_request])
            users.append(user)
            drivers.append(driver)
            requests.append(service_request)
        db.session.flush()

        self.services = []
        for index in range(2):
            service = Servicio(
                empresa_id=company.id,
                solicitud_id=requests[index].id,
                vehiculo_id=vehicle.id,
                chofer_id=drivers[index].id,
                estado="Confirmado",
            )
            db.session.add(service)
            self.services.append(service)
        db.session.commit()

        self.tokens = [issue_access_token(user.id, company.id, ["Chofer"]) for user in users]
        self.client = self.app.test_client()

    def tearDown(self):
        db.session.remove()
        db.drop_all()
        db.engine.dispose()
        self.context.pop()

    def test_driver_lists_and_changes_only_own_services(self):
        headers = {"Authorization": f"Bearer {self.tokens[0]}"}

        response = self.client.get("/api/chofer/servicios", headers=headers)
        self.assertEqual(response.status_code, 200)
        self.assertEqual([row["id"] for row in response.json], [self.services[0].id])

        response = self.client.post(
            f"/api/chofer/servicios/{self.services[1].id}/iniciar",
            headers=headers,
        )
        self.assertEqual(response.status_code, 404)

    def test_expense_requires_photo_over_threshold_and_sync_is_idempotent(self):
        headers = {"Authorization": f"Bearer {self.tokens[0]}"}
        key = str(uuid4())
        payload = {
            "tipo": "Combustible",
            "monto": "75.00",
            "idempotency_key": key,
        }
        endpoint = f"/api/chofer/servicios/{self.services[0].id}/gastos"
        rejected = self.client.post(endpoint, json=payload, headers=headers)
        self.assertEqual(rejected.status_code, 400)
        self.assertIn("Fotografía obligatoria", rejected.json["error"])

        payload["fotografia_base64"] = "data:image/png;base64,iVBORw0KGgo="
        payload["fotografia_content_type"] = "image/png"
        created = self.client.post(endpoint, json=payload, headers=headers)
        self.assertEqual(created.status_code, 201)
        duplicated = self.client.post(endpoint, json=payload, headers=headers)
        self.assertEqual(duplicated.status_code, 200)
        self.assertTrue(duplicated.json["duplicado"])


if __name__ == "__main__":
    unittest.main()
