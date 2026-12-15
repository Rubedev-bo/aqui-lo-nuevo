import unittest
from datetime import timedelta
from io import BytesIO
from unittest.mock import patch

import requests
from flask_jwt_extended import create_access_token
from openpyxl import Workbook

from app import create_app
from app.extensions import db
from app.models.empresa import Empresa
from app.models.operacion import PaqueteTuristico, ParadaSolicitud, Solicitud
from app.models.seguridad import Rol, Usuario, UsuarioRol
from app.utils.security import hash_password


class WebFrontendTests(unittest.TestCase):
    def setUp(self):
        self.app = create_app("testing")
        self.app.config["SECRET_KEY"] = "test-flask-secret-longer-than-thirty-two-characters"
        self.app.config["JWT_SECRET_KEY"] = "test-jwt-secret-longer-than-thirty-two-characters"
        self.context = self.app.app_context()
        self.context.push()
        db.create_all()

        company = Empresa(nombre="Empresa UI", base_latitud=-16.5, base_longitud=-68.1)
        role = Rol(nombre="Administrador")
        db.session.add_all([company, role, Rol(nombre="Operador"), Rol(nombre="Chofer")])
        db.session.flush()
        user = Usuario(
            empresa_id=company.id,
            nombre="Admin UI",
            email="admin@example.test",
            password_hash=hash_password("una-clave-segura-123"),
        )
        db.session.add(user)
        db.session.flush()
        db.session.add(UsuarioRol(usuario_id=user.id, rol_id=role.id))
        db.session.commit()
        self.company_id = company.id
        self.client = self.app.test_client()

    def test_root_redirects_to_login_and_temporary_menu_is_removed(self):
        response = self.client.get("/")
        removed_menu = self.client.get("/prueba")

        self.assertEqual(response.status_code, 302)
        self.assertEqual(response.headers["Location"], "/login")
        self.assertEqual(removed_menu.status_code, 404)

    def test_expired_cookie_does_not_block_public_routes_or_loop_login(self):
        expired = create_access_token(
            identity="1",
            expires_delta=timedelta(seconds=-10),
            additional_claims={"empresa_id": self.company_id, "roles": ["Administrador"]},
        )
        self.client.set_cookie("access_token_cookie", expired)

        home = self.client.get("/", follow_redirects=False)
        favicon = self.client.get("/favicon.ico")
        login = self.client.get("/login", follow_redirects=False)

        self.assertEqual(home.status_code, 302)
        self.assertEqual(home.headers["Location"], "/login")
        self.assertEqual(favicon.status_code, 404)
        self.assertEqual(login.status_code, 200)
        self.assertTrue(
            any(
                cookie.startswith("access_token_cookie=;")
                for cookie in login.headers.getlist("Set-Cookie")
            )
        )

    def tearDown(self):
        db.session.remove()
        db.drop_all()
        db.engine.dispose()
        self.context.pop()

    def test_login_page_uses_local_assets_and_posts_http_only_jwt_cookies(self):
        page = self.client.get("/login")

        self.assertEqual(page.status_code, 200)
        self.assertIn(b"/static/vendor/bootstrap/css/bootstrap.min.css", page.data)
        self.assertNotIn(b"cdn.jsdelivr.net", page.data)
        self.assertNotIn(b"animaciones_propias.css", page.data)
        self.assertIn("Content-Security-Policy", page.headers)
        self.assertIn("connect-src 'self'", page.headers["Content-Security-Policy"])

        response = self.client.post(
            "/login",
            data={
                "empresa_id": str(self.company_id),
                "email": "admin@example.test",
                "password": "una-clave-segura-123",
            },
        )

        self.assertEqual(response.status_code, 302)
        self.assertEqual(response.headers["Location"], "/admin")
        cookies = response.headers.getlist("Set-Cookie")
        access_cookie = next(
            cookie for cookie in cookies if cookie.startswith("access_token_cookie=")
        )
        self.assertIn("HttpOnly", access_cookie)
        self.assertTrue(any(cookie.startswith("csrf_access_token=") for cookie in cookies))

    @patch("app.blueprints.admin.routes.requests.get")
    def test_reverse_geocode_requires_admin_authentication(self, get):
        response = self.client.get("/api/admin/geo/reverse?lat=-16.5&lon=-68.1")

        self.assertEqual(response.status_code, 401)
        get.assert_not_called()

    @patch("app.blueprints.admin.routes.requests.get")
    def test_reverse_geocode_uses_authenticated_proxy_and_limits_address_length(self, get):
        response_body = "A" * 300
        get.return_value.raise_for_status.return_value = None
        get.return_value.json.return_value = {"display_name": response_body}
        self.client.post(
            "/login",
            data={
                "empresa_id": str(self.company_id),
                "email": "admin@example.test",
                "password": "una-clave-segura-123",
            },
        )

        response = self.client.get("/api/admin/geo/reverse?lat=-16.5&lon=-68.1")

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json["direccion"], "A" * 250)
        args, kwargs = get.call_args
        self.assertEqual(args[0], "https://nominatim.openstreetmap.org/reverse")
        self.assertEqual(kwargs["params"]["lat"], -16.5)
        self.assertEqual(kwargs["params"]["lon"], -68.1)
        self.assertEqual(kwargs["timeout"], 5)
        self.assertEqual(kwargs["headers"]["User-Agent"], "RutaFacil/1.0")
        self.assertEqual(kwargs["headers"]["Accept-Language"], "es")
        self.assertIn("connect-src 'self'", response.headers["Content-Security-Policy"])

        invalid = self.client.get("/api/admin/geo/reverse?lat=NaN&lon=-68.1")
        self.assertEqual(invalid.status_code, 400)
        get.assert_called_once()

    @patch("app.blueprints.admin.routes.requests.get", side_effect=requests.Timeout)
    def test_reverse_geocode_reports_upstream_timeout_safely(self, get):
        self.client.post(
            "/login",
            data={
                "empresa_id": str(self.company_id),
                "email": "admin@example.test",
                "password": "una-clave-segura-123",
            },
        )

        response = self.client.get("/api/admin/geo/reverse?lat=-16.5&lon=-68.1")

        self.assertEqual(response.status_code, 504)
        self.assertEqual(
            response.json["error"],
            "El servicio de direcciones tardó demasiado",
        )
        get.assert_called_once()

    def test_authenticated_pages_render_and_logout_requires_csrf(self):
        login = self.client.post(
            "/login",
            data={
                "empresa_id": str(self.company_id),
                "email": "admin@example.test",
                "password": "una-clave-segura-123",
            },
        )
        self.assertEqual(login.status_code, 302)

        dashboard = self.client.get("/admin")
        vehicles = self.client.get("/flota/vehiculos")
        settings = self.client.get("/admin/configuracion")
        requests_page = self.client.get("/operaciones/solicitudes")
        reports_page = self.client.get("/reportes")
        self.assertEqual(dashboard.status_code, 200)
        self.assertIn(b"Buen d\xc3\xada, Admin", dashboard.data)
        self.assertEqual(vehicles.status_code, 200)
        self.assertIn(b"Veh", vehicles.data)
        self.assertIn(b'name="marca"', vehicles.data)
        self.assertEqual(settings.status_code, 200)
        self.assertIn(b'id="agency-map"', settings.data)
        self.assertIn(b'name="nombre_base_agencia"', settings.data)
        self.assertEqual(requests_page.status_code, 200)
        self.assertIn(b"Top 3 alternativas", requests_page.data)
        self.assertEqual(reports_page.status_code, 200)
        self.assertIn(b"Historial de asignaciones", reports_page.data)

        missing_csrf = self.client.post("/logout", follow_redirects=False)
        self.assertEqual(missing_csrf.status_code, 302)

        csrf = self.client.get_cookie("csrf_access_token")
        logout = self.client.post(
            "/logout",
            data={"csrf_token": csrf.value},
            follow_redirects=False,
        )
        self.assertEqual(logout.status_code, 302)
        self.assertEqual(logout.headers["Location"], "/login")

    def test_route_planner_is_role_protected_and_calculates_multi_stop_route(self):
        login = self.client.post(
            "/login",
            data={
                "empresa_id": str(self.company_id),
                "email": "admin@example.test",
                "password": "una-clave-segura-123",
            },
        )
        self.assertEqual(login.status_code, 302)
        page = self.client.get("/operaciones/rutas")
        self.assertEqual(page.status_code, 200)
        self.assertIn(b"Paradas m\xc3\xbaltiples (N puntos)", page.data)
        self.assertIn(b"vendor/leaflet/leaflet.js", page.data)

        route_result = {
            "distance_km": 6.0,
            "duration_min": 15.0,
            "geometry": {"type": "LineString", "coordinates": []},
            "legs": [
                {"distance_km": 2.0, "duration_min": 5.0},
                {"distance_km": 4.0, "duration_min": 10.0},
            ],
        }
        points = [
            {"lat": -16.5, "lng": -68.1, "label": "Parada 1"},
            {"lat": -16.6, "lng": -68.2, "label": "Parada 2"},
            {"lat": -16.7, "lng": -68.3, "label": "Parada 3"},
        ]
        csrf = self.client.get_cookie("csrf_access_token").value
        with patch(
            "app.blueprints.operaciones.routes.route_waypoints",
            return_value=route_result,
        ) as calculate:
            response = self.client.post(
                "/api/operaciones/rutas/calcular",
                json={"mode": "paradas", "points": points},
                headers={"X-CSRF-TOKEN": csrf},
            )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json["distance_km"], 6.0)
        self.assertEqual(len(response.json["legs"]), 2)
        calculate.assert_called_once_with([(-68.1, -16.5), (-68.2, -16.6), (-68.3, -16.7)])

    def test_route_planner_rejects_invalid_mode_point_count(self):
        login = self.client.post(
            "/login",
            data={
                "empresa_id": str(self.company_id),
                "email": "admin@example.test",
                "password": "una-clave-segura-123",
            },
        )
        self.assertEqual(login.status_code, 302)
        csrf = self.client.get_cookie("csrf_access_token").value

        response = self.client.post(
            "/api/operaciones/rutas/calcular",
            json={
                "mode": "tramos",
                "points": [
                    {"lat": -16.5, "lng": -68.1, "label": "Base"},
                    {"lat": -16.6, "lng": -68.2, "label": "Hotel"},
                ],
            },
            headers={"X-CSRF-TOKEN": csrf},
        )

        self.assertEqual(response.status_code, 400)
        self.assertIn("exactamente 3", response.json["error"])

    def test_solicitud_requires_explicit_confirmation_near_approximate_geofence(self):
        package = PaqueteTuristico(
            empresa_id=self.company_id,
            nombre="Tour de prueba",
            destino_latitud=-16.6,
            destino_longitud=-68.2,
            distancia_estimada_km=12,
        )
        db.session.add(package)
        db.session.commit()
        login = self.client.post(
            "/login",
            data={
                "empresa_id": str(self.company_id),
                "email": "admin@example.test",
                "password": "una-clave-segura-123",
            },
        )
        self.assertEqual(login.status_code, 302)
        csrf = self.client.get_cookie("csrf_access_token").value
        payload = {
            "cliente_nombre": "Cliente de prueba",
            "cliente_telefono": "70000000",
            "hotel_hospedaje_nombre": "Hotel límite",
            "hotel_direccion_texto": "La Paz",
            "hotel_latitud": -16.64,
            "hotel_longitud": -68.1193,
            "paquete_id": package.id,
            "fecha_hora_salida": "2030-01-01T08:00:00Z",
            "fecha_hora_retorno": "2030-01-01T10:00:00Z",
            "cantidad_pasajeros": 2,
            "personas_derecho_viatico": 0,
            "paradas": [
                {
                    "nombre": "Parada adicional",
                    "direccion": "Centro",
                    "latitud": -16.5,
                    "longitud": -68.1,
                }
            ],
        }

        rejected = self.client.post(
            "/api/operaciones/solicitudes",
            json=payload,
            headers={"X-CSRF-TOKEN": csrf},
        )
        self.assertEqual(rejected.status_code, 409)
        self.assertTrue(rejected.json["confirmacion_requerida"])
        self.assertEqual(Solicitud.query.count(), 0)

        payload["confirmar_limite"] = True
        created = self.client.post(
            "/api/operaciones/solicitudes",
            json=payload,
            headers={"X-CSRF-TOKEN": csrf},
        )
        self.assertEqual(created.status_code, 201)
        self.assertEqual(ParadaSolicitud.query.count(), 1)

        payload["hotel_latitud"] = -16.8
        outside = self.client.post(
            "/api/operaciones/solicitudes",
            json=payload,
            headers={"X-CSRF-TOKEN": csrf},
        )
        self.assertEqual(outside.status_code, 422)

    def test_excel_package_import_and_report_export(self):
        login = self.client.post(
            "/login",
            data={
                "empresa_id": str(self.company_id),
                "email": "admin@example.test",
                "password": "una-clave-segura-123",
            },
        )
        self.assertEqual(login.status_code, 302)
        csrf = self.client.get_cookie("csrf_access_token").value
        workbook = Workbook()
        sheet = workbook.active
        sheet.append(
            [
                "nombre",
                "destino_latitud",
                "destino_longitud",
                "distancia_estimada_km",
                "viatico_diario",
                "dias",
            ]
        )
        sheet.append(["Valle test", -16.6, -68.2, 25, 30, 1])
        content = BytesIO()
        workbook.save(content)
        content.seek(0)

        imported = self.client.post(
            "/api/admin/paquetes/importar",
            data={"archivo": (content, "paquetes.xlsx")},
            headers={"X-CSRF-TOKEN": csrf},
            content_type="multipart/form-data",
        )
        self.assertEqual(imported.status_code, 201)
        self.assertEqual(imported.json["importados"], 1)

        exported = self.client.get("/api/reportes/export.xlsx")
        self.assertEqual(exported.status_code, 200)
        self.assertEqual(
            exported.mimetype,
            "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        )
    def test_api_login_recovers_from_an_expired_browser_cookie(self):
        expired = create_access_token(
            identity="1",
            expires_delta=timedelta(seconds=-10),
            additional_claims={"empresa_id": self.company_id, "roles": ["Administrador"]},
        )
        self.client.set_cookie("access_token_cookie", expired)

        response = self.client.post(
            "/api/auth/login",
            json={
                "empresa_id": self.company_id,
                "email": "admin@example.test",
                "password": "una-clave-segura-123",
            },
        )

        self.assertEqual(response.status_code, 200)
        self.assertIn("access_token", response.json)


if __name__ == "__main__":
    unittest.main()
