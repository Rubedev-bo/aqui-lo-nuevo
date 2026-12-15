import io
import logging
import math
from datetime import UTC, date, datetime, time
from zipfile import BadZipFile

import requests
from flask import Blueprint, current_app, g, jsonify, render_template, request
from flask_jwt_extended import get_jwt_identity
from marshmallow import ValidationError
from openpyxl import load_workbook
from openpyxl.utils.exceptions import InvalidFileException

from app.extensions import db
from app.models.empresa import Empresa
from app.models.operacion import (
    AlternativaSugerida,
    HistorialAsignacion,
    HistorialEstadoServicio,
    PaqueteTuristico,
    ParadaSolicitud,
    Servicio,
    Solicitud,
)
from app.schemas.servicio import AsignacionSchema, CambioEstadoSchema
from app.schemas.solicitud import SolicitudSchema
from app.services.asignacion import generar_alternativas
from app.services.estado import cambiar_estado
from app.services.liquidacion import cerrar_liquidacion, conciliar_liquidacion
from app.utils.decorators import roles_required
from app.utils.geofence import pickup_location_status
from app.utils.osrm import RouteUnavailableError, optimize_waypoints, route_waypoints
from app.utils.web_auth import page_required

bp = Blueprint("operaciones", __name__)
pages_bp = Blueprint("operaciones_pages", __name__, template_folder="templates")
logger = logging.getLogger(__name__)


@pages_bp.get("/operaciones/rutas")
@page_required("Administrador", "Operador")
def rutas_page():
    return render_template("operaciones/rutas.html", active_page="routes")


@pages_bp.get("/operaciones/solicitudes")
@page_required("Administrador", "Operador")
def solicitudes_page():
    return render_template("operaciones/solicitudes.html", active_page="requests")


@pages_bp.get("/operaciones/liquidaciones")
@page_required("Administrador", "Operador")
def liquidaciones_page():
    return render_template("operaciones/liquidaciones.html", active_page="liquidations")


def _route_points(data):
    if not isinstance(data, dict) or data.get("mode") not in {"tramos", "paradas"}:
        raise ValueError("Selecciona un modo de ruta válido")
    raw_points = data.get("points")
    if not isinstance(raw_points, list) or not 2 <= len(raw_points) <= 25:
        raise ValueError("La ruta debe tener entre 2 y 25 puntos")
    if data["mode"] == "tramos" and len(raw_points) != 3:
        raise ValueError("El modo Tramos A/B necesita exactamente 3 puntos")

    points = []
    for index, point in enumerate(raw_points, start=1):
        if not isinstance(point, dict):
            raise ValueError(f"El punto {index} no es válido")
        latitude = point.get("lat")
        longitude = point.get("lng")
        if (
            isinstance(latitude, bool)
            or isinstance(longitude, bool)
            or not isinstance(latitude, (int, float))
            or not isinstance(longitude, (int, float))
        ):
            raise ValueError(f"Las coordenadas del punto {index} no son válidas")
        try:
            latitude = float(latitude)
            longitude = float(longitude)
        except (OverflowError, ValueError) as exc:
            raise ValueError(f"Las coordenadas del punto {index} no son válidas") from exc
        if (
            not math.isfinite(latitude)
            or not math.isfinite(longitude)
            or not -90 <= latitude <= 90
            or not -180 <= longitude <= 180
        ):
            raise ValueError(f"Las coordenadas del punto {index} no son válidas")
        label = point.get("label", f"Punto {index}")
        if not isinstance(label, str) or not label.strip() or len(label) > 80:
            raise ValueError(f"La etiqueta del punto {index} debe tener hasta 80 caracteres")
        points.append({"lat": latitude, "lng": longitude, "label": label.strip()})
    return data["mode"], points


@bp.post("/rutas/calcular")
@roles_required("Administrador", "Operador")
def calcular_ruta():
    try:
        mode, points = _route_points(request.get_json(silent=True))
    except ValueError as exc:
        return jsonify({"error": str(exc)}), 400
    try:
        route = route_waypoints([(point["lng"], point["lat"]) for point in points])
    except (requests.RequestException, RouteUnavailableError) as exc:
        logger.warning(
            "No se pudo calcular ruta OSRM para empresa %s (%s)",
            g.empresa_id,
            type(exc).__name__,
        )
        return (
            jsonify({"error": "No se pudo calcular la ruta con OSRM. Inténtalo nuevamente."}),
            502,
        )
    return jsonify({"mode": mode, "points": points, **route})


@bp.post("/solicitudes")
@roles_required("Administrador", "Operador")
def crear_solicitud():
    try:
        data = SolicitudSchema().load(request.get_json(silent=True) or {})
    except ValidationError as exc:
        return jsonify({"error": exc.messages}), 400
    paquete = PaqueteTuristico.query.filter_by(
        id=data["paquete_id"], empresa_id=g.empresa_id
    ).first()
    if not paquete:
        return jsonify({"error": "Paquete no encontrado"}), 404
    if data["retorno"] <= data["salida"]:
        return jsonify({"error": "El retorno debe ser posterior a la salida"}), 400
    locations = [(data["hotel_latitud"], data["hotel_longitud"])]
    locations.extend((stop["latitud"], stop["longitud"]) for stop in data["paradas"])
    statuses = [pickup_location_status(lat, lng) for lat, lng in locations]
    if "outside" in statuses:
        return jsonify(
            {
                "error": (
                    "El punto de recojo está fuera del área aproximada de La Paz/El Alto. "
                    "Revisa las coordenadas o actualiza los límites configurados."
                )
            }
        ), 422
    if "near_boundary" in statuses and not data["confirmar_limite"]:
        return jsonify(
            {
                "error": (
                    "El punto está cerca del límite aproximado no oficial. "
                    "Confirma expresamente que deseas continuar."
                ),
                "confirmacion_requerida": True,
            }
        ), 409
    stops = data.pop("paradas")
    data.pop("confirmar_limite")
    solicitud = Solicitud(empresa_id=g.empresa_id, **data)
    db.session.add(solicitud)
    db.session.flush()
    db.session.add_all(
        ParadaSolicitud(
            empresa_id=g.empresa_id,
            solicitud_id=solicitud.id,
            orden=index,
            nombre=stop["nombre"].strip(),
            direccion=stop.get("direccion"),
            latitud=stop["latitud"],
            longitud=stop["longitud"],
        )
        for index, stop in enumerate(stops, start=1)
    )
    db.session.commit()
    return jsonify({"id": solicitud.id}), 201


@bp.post("/solicitudes/importar")
@roles_required("Administrador", "Operador")
def importar_solicitudes():
    upload = request.files.get("archivo")
    if upload is None or not upload.filename or not upload.filename.lower().endswith(".xlsx"):
        return jsonify({"error": "Adjunta un archivo .xlsx en el campo archivo"}), 400
    content = upload.stream.read(current_app.config["MAX_CONTENT_LENGTH"] + 1)
    if len(content) > current_app.config["MAX_CONTENT_LENGTH"]:
        return jsonify({"error": "El archivo supera el límite de 5 MB"}), 413
    try:
        workbook = load_workbook(io.BytesIO(content), read_only=True, data_only=True)
    except (InvalidFileException, BadZipFile, ValueError, OSError) as exc:
        return jsonify({"error": f"No se pudo leer el Excel: {exc}"}), 400
    sheet = workbook.active
    headers = [
        str(value).strip().lower() if value is not None else ""
        for value in next(sheet.iter_rows(min_row=1, max_row=1, values_only=True), ())
    ]
    required_headers = {
        "cliente_nombre",
        "cliente_telefono",
        "hotel_hospedaje_nombre",
        "hotel_direccion_texto",
        "hotel_latitud",
        "hotel_longitud",
        "paquete_id",
        "fecha_hora_salida",
        "fecha_hora_retorno",
        "cantidad_pasajeros",
    }
    if not required_headers.issubset(headers):
        workbook.close()
        missing_headers = ", ".join(sorted(required_headers - set(headers)))
        return jsonify(
            {"error": f"Faltan columnas requeridas: {missing_headers}"}
        ), 400
    positions = {header: headers.index(header) for header in headers}
    confirm_boundary = request.form.get("confirmar_limite", "").lower() == "true"
    requests_to_add = []
    errors = []
    for row_number, values in enumerate(sheet.iter_rows(min_row=2, values_only=True), start=2):
        if not any(value is not None for value in values):
            continue
        try:
            row = {header: values[position] for header, position in positions.items()}
            package_id = int(row["paquete_id"])
            package = PaqueteTuristico.query.filter_by(
                id=package_id,
                empresa_id=g.empresa_id,
                activo=True,
            ).first()
            if package is None:
                raise ValueError(f"paquete_id {package_id} no pertenece a la empresa activa")
            latitude = float(row["hotel_latitud"])
            longitude = float(row["hotel_longitud"])
            if (
                not math.isfinite(latitude)
                or not math.isfinite(longitude)
                or not -90 <= latitude <= 90
                or not -180 <= longitude <= 180
            ):
                raise ValueError("Coordenadas del hotel fuera de rango")
            geo_status = pickup_location_status(latitude, longitude)
            if geo_status == "outside":
                raise ValueError("El hotel está fuera del área aproximada de La Paz/El Alto")
            if geo_status == "near_boundary" and not confirm_boundary:
                raise ValueError(
                    "Hotel cerca del límite; envía confirmar_limite=true para confirmar"
                )
            departure = _parse_excel_datetime(row["fecha_hora_salida"])
            returned = _parse_excel_datetime(row["fecha_hora_retorno"])
            if returned <= departure:
                raise ValueError("El retorno debe ser posterior a la salida")
            name = str(row["cliente_nombre"]).strip()
            phone = str(row["cliente_telefono"]).strip()
            hotel = str(row["hotel_hospedaje_nombre"]).strip()
            address = str(row["hotel_direccion_texto"]).strip()
            passengers = int(row["cantidad_pasajeros"])
            per_diem_people = int(row.get("personas_derecho_viatico") or 0)
            if not name or len(name) > 150 or not phone or len(phone) > 30:
                raise ValueError("Nombre y teléfono del cliente son obligatorios")
            if not hotel or len(hotel) > 150 or len(address) > 250:
                raise ValueError("Hotel o dirección inválidos")
            if passengers < 1 or per_diem_people < 0:
                raise ValueError("Cantidad de pasajeros o personas con viático inválida")
            requests_to_add.append(
                Solicitud(
                    empresa_id=g.empresa_id,
                    cliente_nombre=name,
                    cliente_telefono=phone,
                    hotel_nombre=hotel,
                    hotel_direccion_texto=address,
                    hotel_latitud=latitude,
                    hotel_longitud=longitude,
                    paquete_id=package_id,
                    salida=departure,
                    retorno=returned,
                    pasajeros=passengers,
                    personas_derecho_viatico=per_diem_people,
                )
            )
        except (TypeError, ValueError, IndexError, KeyError) as exc:
            errors.append({"fila": row_number, "error": str(exc)})
            if len(errors) >= 50:
                break
    workbook.close()
    if errors:
        return jsonify({"error": "El archivo contiene filas inválidas", "filas": errors}), 422
    if not requests_to_add:
        return jsonify({"error": "El archivo no contiene solicitudes para importar"}), 400
    db.session.add_all(requests_to_add)
    db.session.commit()
    return jsonify({"importadas": len(requests_to_add)}), 201


def _parse_excel_datetime(value):
    if isinstance(value, datetime):
        parsed = value
    elif isinstance(value, date):
        parsed = datetime.combine(value, time.min)
    elif isinstance(value, str):
        parsed = datetime.fromisoformat(value.strip().replace("Z", "+00:00"))
    else:
        raise ValueError("Las fechas deben ser fecha-hora de Excel o ISO 8601")
    return parsed.replace(tzinfo=UTC) if parsed.tzinfo is None else parsed


@bp.get("/solicitudes")
@roles_required("Administrador", "Operador")
def listar_solicitudes():
    return jsonify(
        [
            {
                "id": s.id,
                "cliente_nombre": s.cliente_nombre,
                "cliente_telefono": s.cliente_telefono,
                "hotel_nombre": s.hotel_nombre,
                "hotel_direccion_texto": s.hotel_direccion_texto,
                "hotel_latitud": float(s.hotel_latitud),
                "hotel_longitud": float(s.hotel_longitud),
                "paquete_id": s.paquete_id,
                "pasajeros": s.pasajeros,
                "estado": s.estado,
                "salida": s.salida.isoformat(),
                "retorno": s.retorno.isoformat(),
                "paradas": [
                    {
                        "nombre": stop.nombre,
                        "direccion": stop.direccion,
                        "latitud": float(stop.latitud),
                        "longitud": float(stop.longitud),
                    }
                    for stop in ParadaSolicitud.query.filter_by(
                        empresa_id=g.empresa_id,
                        solicitud_id=s.id,
                    ).order_by(ParadaSolicitud.orden)
                ],
            }
            for s in Solicitud.query.filter_by(empresa_id=g.empresa_id).all()
        ]
    )


@bp.post("/solicitudes/<int:solicitud_id>/alternativas")
@roles_required("Administrador", "Operador")
def alternativas(solicitud_id):
    solicitud = Solicitud.query.filter_by(id=solicitud_id, empresa_id=g.empresa_id).first_or_404()
    try:
        ranking = generar_alternativas(solicitud.id)
    except ValueError as exc:
        return jsonify({"error": str(exc)}), 422
    AlternativaSugerida.query.filter_by(
        empresa_id=g.empresa_id,
        solicitud_id=solicitud.id,
    ).delete()
    for index, item in enumerate(ranking, start=1):
        db.session.add(
            AlternativaSugerida(
                empresa_id=g.empresa_id,
                solicitud_id=solicitud.id,
                vehiculo_id=item["vehiculo_id"],
                chofer_id=item["chofer_id"],
                costo_estimado=item["costo_estimado"],
                ranking=index,
            )
        )
    db.session.commit()
    return jsonify(ranking)


@bp.post("/solicitudes/<int:solicitud_id>/asignar")
@roles_required("Administrador", "Operador")
def asignar(solicitud_id):
    try:
        data = AsignacionSchema().load(request.get_json(silent=True) or {})
    except ValidationError as exc:
        return jsonify({"error": exc.messages}), 400
    solicitud = Solicitud.query.filter_by(id=solicitud_id, empresa_id=g.empresa_id).first_or_404()
    servicio = Servicio.query.filter_by(
        empresa_id=g.empresa_id,
        solicitud_id=solicitud.id,
    ).first()
    if servicio:
        return jsonify({"error": "La solicitud ya fue asignada"}), 409
    try:
        ranking = generar_alternativas(solicitud.id)
    except ValueError as exc:
        return jsonify({"error": str(exc)}), 422
    elegido = next(
        (
            r
            for r in ranking
            if r["vehiculo_id"] == data["vehiculo_id"] and r["chofer_id"] == data["chofer_id"]
        ),
        None,
    )
    if not elegido:
        return jsonify(
            {"error": "La combinación no está dentro de las alternativas elegibles"}
        ), 422
    servicio = Servicio(
        empresa_id=g.empresa_id,
        solicitud_id=solicitud.id,
        vehiculo_id=data["vehiculo_id"],
        chofer_id=data["chofer_id"],
        distancia_a_km=elegido["distancia_a_km"],
        distancia_b_km=elegido["distancia_b_km"],
        costo_estimado=elegido["costo_estimado"],
        duracion_estimada_min=elegido["duracion_estimada_min"],
        ruta_geometry=elegido["geometry"],
        sugerencia_original={
            "alternativas": ranking,
            "seleccion": {
                "vehiculo_id": elegido["vehiculo_id"],
                "chofer_id": elegido["chofer_id"],
            },
        },
    )
    db.session.add(servicio)
    db.session.commit()
    return jsonify({"id": servicio.id, "estado": servicio.estado}), 201


@bp.post("/servicios/<int:servicio_id>/sustituir")
@roles_required("Administrador", "Operador")
def sustituir_asignacion(servicio_id):
    data = request.get_json(silent=True) or {}
    reason = data.get("motivo_sustitucion")
    if not isinstance(reason, str) or not reason.strip():
        return jsonify({"error": "motivo_sustitucion es obligatorio"}), 400
    try:
        vehicle_id = int(data["vehiculo_id"])
        driver_id = int(data["chofer_id"])
    except (KeyError, TypeError, ValueError):
        return jsonify({"error": "vehiculo_id y chofer_id son requeridos"}), 400
    servicio = Servicio.query.filter_by(
        id=servicio_id,
        empresa_id=g.empresa_id,
    ).with_for_update().first_or_404()
    if servicio.estado not in {"Borrador", "Confirmado"}:
        return jsonify(
            {"error": "Solo se puede sustituir una asignación antes de iniciar el servicio"}
        ), 409
    try:
        ranking = generar_alternativas(
            servicio.solicitud_id,
            excluir_servicio_id=servicio.id,
        )
    except ValueError as exc:
        return jsonify({"error": str(exc)}), 422
    selected = next(
        (
            alternative
            for alternative in ranking
            if alternative["vehiculo_id"] == vehicle_id
            and alternative["chofer_id"] == driver_id
        ),
        None,
    )
    if selected is None:
        return jsonify({"error": "La combinación no es elegible actualmente"}), 422
    if vehicle_id == servicio.vehiculo_id and driver_id == servicio.chofer_id:
        return (
            jsonify({"error": "La combinación seleccionada coincide con la asignación actual"}),
            409,
        )
    original = servicio.sugerencia_original
    old_vehicle_id, old_driver_id = servicio.vehiculo_id, servicio.chofer_id
    servicio.vehiculo_id = vehicle_id
    servicio.chofer_id = driver_id
    servicio.distancia_a_km = selected["distancia_a_km"]
    servicio.distancia_b_km = selected["distancia_b_km"]
    servicio.duracion_estimada_min = selected["duracion_estimada_min"]
    servicio.costo_estimado = selected["costo_estimado"]
    servicio.ruta_geometry = selected["geometry"]
    db.session.add(
        HistorialAsignacion(
            empresa_id=g.empresa_id,
            servicio_id=servicio.id,
            vehiculo_anterior_id=old_vehicle_id,
            chofer_anterior_id=old_driver_id,
            vehiculo_nuevo_id=vehicle_id,
            chofer_nuevo_id=driver_id,
            motivo_sustitucion=reason.strip(),
            sugerencia_original=original,
            usuario_id=int(get_jwt_identity()),
        )
    )
    db.session.add(
        HistorialEstadoServicio(
            empresa_id=g.empresa_id,
            servicio_id=servicio.id,
            estado_anterior=servicio.estado,
            estado_nuevo=servicio.estado,
            motivo=f"Sustitución de asignación: {reason.strip()}",
            usuario_id=int(get_jwt_identity()),
        )
    )
    db.session.commit()
    return jsonify({"id": servicio.id, "vehiculo_id": vehicle_id, "chofer_id": driver_id})


@bp.post("/servicios/<int:servicio_id>/optimizar-ruta")
@roles_required("Administrador", "Operador")
def optimizar_ruta_servicio(servicio_id):
    servicio = Servicio.query.filter_by(
        id=servicio_id,
        empresa_id=g.empresa_id,
    ).first_or_404()
    solicitud = Solicitud.query.filter_by(
        id=servicio.solicitud_id,
        empresa_id=g.empresa_id,
    ).first_or_404()
    company = Empresa.query.filter_by(id=g.empresa_id).first_or_404()
    package = PaqueteTuristico.query.filter_by(
        id=solicitud.paquete_id,
        empresa_id=g.empresa_id,
    ).first_or_404()
    if company.base_latitud is None or company.base_longitud is None:
        return jsonify({"error": "Configura primero las coordenadas de la base"}), 422
    stops = ParadaSolicitud.query.filter_by(
        empresa_id=g.empresa_id,
        solicitud_id=solicitud.id,
    ).order_by(ParadaSolicitud.orden).all()
    point_rows = [
        {
            "label": "Base de agencia",
            "latitud": float(company.base_latitud),
            "longitud": float(company.base_longitud),
        },
        {
            "label": solicitud.hotel_nombre,
            "latitud": float(solicitud.hotel_latitud),
            "longitud": float(solicitud.hotel_longitud),
        },
    ]
    point_rows.extend(
        {
            "label": stop.nombre,
            "latitud": float(stop.latitud),
            "longitud": float(stop.longitud),
        }
        for stop in stops
    )
    point_rows.append(
        {
            "label": package.nombre,
            "latitud": float(package.destino_latitud),
            "longitud": float(package.destino_longitud),
        }
    )
    try:
        route = optimize_waypoints(
            [(point["longitud"], point["latitud"]) for point in point_rows]
        )
    except (requests.RequestException, RouteUnavailableError, ValueError) as exc:
        logger.warning(
            "No se pudo optimizar ruta servicio %s empresa %s (%s)",
            servicio.id,
            g.empresa_id,
            type(exc).__name__,
        )
        servicio.distancia_a_km = 0
        servicio.distancia_b_km = float(package.distancia_estimada_km or 0)
        servicio.duracion_estimada_min = 0
        servicio.ruta_geometry = None
        db.session.commit()
        return jsonify(
            {
                "fuente_distancia": "fallback",
                "distancia_total_km": servicio.distancia_b_km,
                "distancia_a_km": 0.0,
                "distancia_b_km": servicio.distancia_b_km,
                "duracion_min": 0.0,
                "geometry": None,
                "paradas_ordenadas": point_rows,
                "advertencia": "OSRM no respondió; se usó la distancia estimada del catálogo.",
            }
        )
    ordered_points = [
        point_rows[index]
        for index in sorted(
            range(len(point_rows)),
            key=lambda index: route["waypoint_order"][index],
        )
    ]
    service_legs = route["legs"]
    servicio.distancia_a_km = service_legs[0]["distance_km"]
    servicio.distancia_b_km = round(
        sum(leg["distance_km"] for leg in service_legs[1:]), 2
    )
    servicio.duracion_estimada_min = route["duration_min"]
    servicio.ruta_geometry = route["geometry"]
    db.session.commit()
    return jsonify(
        {
            "fuente_distancia": "osrm",
            "distancia_total_km": route["distance_km"],
            "distancia_a_km": servicio.distancia_a_km,
            "distancia_b_km": servicio.distancia_b_km,
            "duracion_min": route["duration_min"],
            "geometry": route["geometry"],
            "paradas_ordenadas": ordered_points,
        }
    )


@bp.post("/servicios/<int:servicio_id>/estado")
@roles_required("Administrador", "Operador")
def estado(servicio_id):
    try:
        data = CambioEstadoSchema().load(request.get_json(silent=True) or {})
    except ValidationError as exc:
        return jsonify({"error": exc.messages}), 400
    servicio = Servicio.query.filter_by(id=servicio_id, empresa_id=g.empresa_id).first_or_404()
    try:
        cambiar_estado(
            servicio,
            data["estado"],
            usuario_id=int(get_jwt_identity()),
            motivo=data["motivo"],
            force=data["cancelacion_retroceso"],
        )
        db.session.commit()
    except ValueError as exc:
        db.session.rollback()
        return jsonify({"error": str(exc)}), 422
    return jsonify({"id": servicio.id, "estado": servicio.estado})


@bp.post("/servicios/<int:servicio_id>/liquidacion")
@roles_required("Administrador", "Operador")
def liquidacion(servicio_id):
    servicio = Servicio.query.filter_by(id=servicio_id, empresa_id=g.empresa_id).first_or_404()
    try:
        liquidacion = conciliar_liquidacion(servicio, g.empresa_id)
        db.session.commit()
    except ValueError as exc:
        db.session.rollback()
        return jsonify({"error": str(exc)}), 422
    return jsonify(
        {
            "id": liquidacion.id,
            "monto_total": float(liquidacion.monto_total),
            "cerrado": liquidacion.cerrado,
        }
    )


@bp.post("/liquidaciones/<int:liquidacion_id>/cerrar")
@roles_required("Administrador")
def cerrar(liquidacion_id):
    from app.models.costos import Liquidacion

    liquidacion = Liquidacion.query.filter_by(
        id=liquidacion_id, empresa_id=g.empresa_id
    ).first_or_404()
    cerrar_liquidacion(liquidacion)
    db.session.commit()
    return jsonify({"id": liquidacion.id, "cerrado": liquidacion.cerrado})
