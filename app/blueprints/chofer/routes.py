import base64
import binascii
import math
import re

from flask import Blueprint, g, jsonify, request
from marshmallow import ValidationError

from app.extensions import db
from app.models.costos import GastoRuta
from app.models.empresa import Empresa
from app.models.flota import Chofer
from app.models.operacion import PaqueteTuristico, ParadaSolicitud, Servicio, Solicitud
from app.models.sync import EventoSync
from app.schemas.gasto import GastoSchema, SyncSchema
from app.services.estado import cambiar_estado
from app.services.sync import procesar_evento
from app.utils.decorators import roles_required

bp = Blueprint("chofer", __name__)


def _chofer_actual():
    return Chofer.query.filter_by(
        empresa_id=g.empresa_id,
        usuario_id=g.usuario_id,
        activo=True,
    ).first()


def _servicio_del_chofer(servicio_id):
    chofer = _chofer_actual()
    if chofer is None:
        return None
    return Servicio.query.filter_by(
        id=servicio_id,
        empresa_id=g.empresa_id,
        chofer_id=chofer.id,
    ).first_or_404()


def _persist_gasto(servicio, data, idempotency_key):
    existing = GastoRuta.query.filter_by(
        empresa_id=g.empresa_id,
        idempotency_key=idempotency_key,
    ).first()
    if existing:
        return existing, True
    if servicio.estado == "Liquidado":
        raise ValueError("No se pueden registrar gastos de un servicio liquidado")
    content = None
    content_type = data.get("fotografia_content_type")
    encoded = data.get("fotografia_base64")
    if encoded:
        if not isinstance(encoded, str) or len(encoded) > 7_000_000:
            raise ValueError("La fotografía supera el tamaño máximo de 5 MB")
        match = re.fullmatch(
            r"data:(image/(?:jpeg|png|webp));base64,([A-Za-z0-9+/]+={0,2})",
            encoded,
        )
        if match:
            content_type, encoded = match.groups()
        if content_type not in {"image/jpeg", "image/png", "image/webp"}:
            raise ValueError("La fotografía debe ser JPG, PNG o WebP")
        try:
            content = base64.b64decode(encoded, validate=True)
        except (binascii.Error, ValueError) as exc:
            raise ValueError("La fotografía no contiene datos base64 válidos") from exc
        if not content or len(content) > 5 * 1024 * 1024:
            raise ValueError("La fotografía debe pesar hasta 5 MB")
        signatures = {
            "image/jpeg": content.startswith(b"\xff\xd8\xff"),
            "image/png": content.startswith(b"\x89PNG\r\n\x1a\n"),
            "image/webp": (
                len(content) >= 12
                and content[:4] == b"RIFF"
                and content[8:12] == b"WEBP"
            ),
        }
        if not signatures[content_type]:
            raise ValueError("El contenido de la fotografía no coincide con su formato")
    amount = float(data["monto"])
    if not math.isfinite(amount) or amount < 0:
        raise ValueError("El monto debe ser finito y no negativo")
    if amount > 50 and content is None and not data.get("fotografia_url"):
        raise ValueError("Fotografía obligatoria para gastos mayores a Bs 50.00")
    expense = GastoRuta(
        empresa_id=g.empresa_id,
        servicio_id=servicio.id,
        tipo=data["tipo"].strip(),
        monto=amount,
        fotografia_url=data.get("fotografia_url"),
        fotografia_content_type=content_type if content else None,
        fotografia_contenido=content,
        idempotency_key=idempotency_key,
        sincronizado=True,
    )
    db.session.add(expense)
    db.session.flush()
    return expense, False


@bp.get("/servicios")
@roles_required("Chofer")
def mis_servicios():
    chofer = _chofer_actual()
    if chofer is None:
        return jsonify([])
    return jsonify(
        [
            {
                "id": service.id,
                "estado": service.estado,
                "solicitud_id": service.solicitud_id,
                "hoja_ruta_url": f"/api/chofer/servicios/{service.id}/hoja-ruta",
            }
            for service in Servicio.query.filter_by(
                empresa_id=g.empresa_id,
                chofer_id=chofer.id,
            ).all()
        ]
    )


@bp.get("/servicios/<int:servicio_id>/hoja-ruta")
@roles_required("Chofer")
def hoja_ruta(servicio_id):
    service = _servicio_del_chofer(servicio_id)
    if service is None:
        return jsonify({"error": "No hay un chofer activo vinculado a este usuario"}), 403
    solicitud = Solicitud.query.filter_by(
        id=service.solicitud_id,
        empresa_id=g.empresa_id,
    ).first_or_404()
    package = PaqueteTuristico.query.filter_by(
        id=solicitud.paquete_id,
        empresa_id=g.empresa_id,
    ).first_or_404()
    company = Empresa.query.filter_by(id=g.empresa_id).first_or_404()
    stops = ParadaSolicitud.query.filter_by(
        empresa_id=g.empresa_id,
        solicitud_id=solicitud.id,
    ).order_by(ParadaSolicitud.orden).all()
    return jsonify(
        {
            "id": service.id,
            "estado": service.estado,
            "salida": solicitud.salida.isoformat(),
            "retorno": solicitud.retorno.isoformat(),
            "cliente": solicitud.cliente_nombre,
            "telefono": solicitud.cliente_telefono,
            "pasajeros": solicitud.pasajeros,
            "base": {
                "nombre": company.nombre_base_agencia or company.nombre,
                "direccion": company.direccion_base_agencia,
                "latitud": float(company.base_latitud)
                if company.base_latitud is not None
                else None,
                "longitud": float(company.base_longitud)
                if company.base_longitud is not None
                else None,
            },
            "recogida": {
                "nombre": solicitud.hotel_nombre,
                "direccion": solicitud.hotel_direccion_texto,
                "latitud": float(solicitud.hotel_latitud),
                "longitud": float(solicitud.hotel_longitud),
            },
            "paradas": [
                {
                    "nombre": stop.nombre,
                    "direccion": stop.direccion,
                    "latitud": float(stop.latitud),
                    "longitud": float(stop.longitud),
                }
                for stop in stops
            ],
            "destino": {
                "nombre": package.nombre,
                "latitud": float(package.destino_latitud),
                "longitud": float(package.destino_longitud),
            },
            "distancia_a_km": float(service.distancia_a_km or 0),
            "distancia_b_km": float(service.distancia_b_km or 0),
            "duracion_estimada_min": float(service.duracion_estimada_min or 0),
            "ruta_geometry": service.ruta_geometry,
        }
    )


@bp.post("/servicios/<int:servicio_id>/iniciar")
@roles_required("Chofer")
def iniciar(servicio_id):
    servicio = _servicio_del_chofer(servicio_id)
    if servicio is None:
        return jsonify({"error": "No hay un chofer activo vinculado a este usuario"}), 403
    try:
        cambiar_estado(servicio, "En Curso")
        db.session.commit()
    except ValueError as exc:
        db.session.rollback()
        return jsonify({"error": str(exc)}), 422
    return jsonify({"id": servicio.id, "estado": servicio.estado})


@bp.post("/servicios/<int:servicio_id>/finalizar")
@roles_required("Chofer")
def finalizar(servicio_id):
    servicio = _servicio_del_chofer(servicio_id)
    if servicio is None:
        return jsonify({"error": "No hay un chofer activo vinculado a este usuario"}), 403
    data = request.get_json(silent=True) or {}
    for key in ("distancia_real_km", "combustible_real_litros"):
        if key in data:
            try:
                value = float(data[key])
            except (TypeError, ValueError):
                return jsonify({"error": f"{key} debe ser numérico"}), 400
            if value < 0:
                return jsonify({"error": f"{key} no puede ser negativo"}), 400
            setattr(servicio, key, value)
    try:
        cambiar_estado(servicio, "Finalizado")
        db.session.commit()
    except ValueError as exc:
        db.session.rollback()
        return jsonify({"error": str(exc)}), 422
    deviation_percent = None
    estimated = float(servicio.distancia_a_km or 0) + float(servicio.distancia_b_km or 0)
    if servicio.distancia_real_km is not None and estimated > 0:
        deviation_percent = round(
            abs(float(servicio.distancia_real_km) - estimated) / estimated * 100,
            1,
        )
    return jsonify(
        {
            "id": servicio.id,
            "estado": servicio.estado,
            "desviacion_porcentaje": deviation_percent,
            "alerta_desviacion": deviation_percent is not None and deviation_percent > 10,
        }
    )


@bp.post("/servicios/<int:servicio_id>/gastos")
@roles_required("Chofer")
def gasto(servicio_id):
    try:
        data = GastoSchema().load(request.get_json(silent=True) or {})
    except ValidationError as exc:
        return jsonify({"error": exc.messages}), 400
    servicio = _servicio_del_chofer(servicio_id)
    if servicio is None:
        return jsonify({"error": "No hay un chofer activo vinculado a este usuario"}), 403
    try:
        expense, duplicated = _persist_gasto(servicio, data, data["idempotency_key"])
    except ValueError as exc:
        return jsonify({"error": str(exc)}), 400
    db.session.commit()
    return jsonify({"id": expense.id, "duplicado": duplicated}), 200 if duplicated else 201


@bp.post("/sync")
@roles_required("Chofer")
def sync():
    try:
        data = SyncSchema().load(request.get_json(silent=True) or {})
    except ValidationError as exc:
        return jsonify({"error": exc.messages}), 400
    existing_event = EventoSync.query.filter_by(
        empresa_id=g.empresa_id,
        idempotency_key=data["idempotency_key"],
    ).first()
    if existing_event:
        return jsonify(
            {
                "id": existing_event.id,
                "procesado": existing_event.procesado,
                "duplicado": True,
            }
        )
    if data["tipo"] == "gasto":
        payload = dict(data["payload"])
        payload.setdefault("idempotency_key", data["idempotency_key"])
        payload.pop("servicio_id", None)
        try:
            expense_data = GastoSchema().load(payload)
        except ValidationError as exc:
            return jsonify({"error": exc.messages}), 400
        try:
            service = _servicio_del_chofer(int(payload["servicio_id"]))
        except (KeyError, TypeError, ValueError):
            return jsonify({"error": "servicio_id requerido"}), 400
        if service is None:
            return jsonify({"error": "No hay un chofer activo vinculado a este usuario"}), 403
        try:
            _persist_gasto(service, expense_data, data["idempotency_key"])
        except ValueError as exc:
            return jsonify({"error": str(exc)}), 400
    elif data["tipo"] == "finalizar":
        payload = data["payload"]
        try:
            service_id = int(payload["servicio_id"])
            distance = float(payload["distancia_real_km"])
            fuel = (
                float(payload["combustible_real_litros"])
                if payload.get("combustible_real_litros") is not None
                else None
            )
        except (KeyError, TypeError, ValueError):
            return jsonify({"error": "Datos reales de finalización inválidos"}), 400
        if not math.isfinite(distance) or distance < 0 or (
            fuel is not None and (not math.isfinite(fuel) or fuel < 0)
        ):
            return jsonify({"error": "Kilómetros y combustible reales deben ser válidos"}), 400
        service = _servicio_del_chofer(service_id)
        if service is None:
            return jsonify({"error": "Servicio no asignado al chofer autenticado"}), 403
        service.distancia_real_km = distance
        service.combustible_real_litros = fuel
        try:
            cambiar_estado(service, "Finalizado", usuario_id=g.usuario_id)
        except ValueError as exc:
            db.session.rollback()
            return jsonify({"error": str(exc)}), 422
    else:
        return jsonify({"error": "Tipo de sincronización no soportado"}), 400
    evento, duplicado = procesar_evento(
        g.empresa_id, data["idempotency_key"], data["tipo"], data["payload"]
    )
    db.session.commit()
    return jsonify({"id": evento.id, "procesado": evento.procesado, "duplicado": duplicado})
