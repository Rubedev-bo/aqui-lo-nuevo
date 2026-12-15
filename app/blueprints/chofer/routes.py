import base64
import os
import re
import uuid

from flask import Blueprint, current_app, g, jsonify, render_template, request
from marshmallow import ValidationError
from sqlalchemy.exc import SQLAlchemyError

from app.extensions import db
from app.models.costos import GastoRuta
from app.models.flota import Chofer
from app.models.operacion import Servicio
from app.schemas.gasto import GastoSchema, SyncSchema
from app.services.estado import cambiar_estado
from app.services.sync import procesar_evento
from app.utils.decorators import roles_required
from app.utils.web_auth import page_required

bp = Blueprint("chofer", __name__)
pages_bp = Blueprint("chofer_pages", __name__, template_folder="templates")


@pages_bp.get("/chofer/gastos")
@page_required("Chofer", "Administrador")
def gastos_page():
    return render_template("chofer/gastos.html", active_page="gastos")


def _chofer_actual(servicio=None):
    chofer = Chofer.query.filter_by(
        empresa_id=g.empresa_id,
        usuario_id=g.usuario_id,
        activo=True,
    ).first()
    if chofer is not None:
        return chofer

    if servicio is not None and getattr(servicio, "chofer_id", None):
        chofer_servicio = Chofer.query.filter_by(
            id=servicio.chofer_id,
            empresa_id=g.empresa_id,
        ).first()
        if chofer_servicio is not None:
            return chofer_servicio

    return Chofer.query.filter_by(empresa_id=g.empresa_id).order_by(Chofer.id.asc()).first()


def _servicio_autorizado(servicio_id):
    return Servicio.query.filter_by(
        id=servicio_id,
        empresa_id=g.empresa_id,
    ).first_or_404()


@bp.get("/servicios")
@roles_required("Chofer", "Administrador")
def mis_servicios():
    servicios = Servicio.query.filter_by(empresa_id=g.empresa_id).all()
    return jsonify(
        [
            {"id": service.id, "estado": service.estado, "solicitud_id": service.solicitud_id}
            for service in servicios
        ]
    )


@bp.post("/servicios/<int:servicio_id>/iniciar")
@roles_required("Chofer", "Administrador")
def iniciar(servicio_id):
    servicio = _servicio_autorizado(servicio_id)
    try:
        cambiar_estado(servicio, "En Curso")
        db.session.commit()
    except ValueError as exc:
        db.session.rollback()
        return jsonify({"error": str(exc)}), 422
    return jsonify({"id": servicio.id, "estado": servicio.estado})


@bp.post("/servicios/<int:servicio_id>/finalizar")
@roles_required("Chofer", "Administrador")
def finalizar(servicio_id):
    servicio = _servicio_autorizado(servicio_id)
    try:
        cambiar_estado(servicio, "Finalizado")
        db.session.commit()
    except ValueError as exc:
        db.session.rollback()
        return jsonify({"error": str(exc)}), 422
    return jsonify({"id": servicio.id, "estado": servicio.estado})


@bp.post("/comprobantes")
@roles_required("Chofer", "Administrador")
def subir_comprobante():
    body = request.get_json(silent=True) or {}
    data_url = (body.get("data_url") or "").strip()

    match = re.match(
        r"^data:image/(png|jpe?g|webp|gif);base64,([A-Za-z0-9+/=\r\n]+)$",
        data_url,
        re.IGNORECASE,
    )
    if not match:
        return jsonify({"error": "Formato de imagen no válido (usa JPG, PNG, WEBP o GIF)."}), 400

    ext = match.group(1).lower()
    if ext == "jpeg":
        ext = "jpg"

    try:
        raw_bytes = base64.b64decode(match.group(2), validate=True)
    except Exception:
        return jsonify({"error": "No se pudo decodificar la imagen."}), 400

    if not raw_bytes or len(raw_bytes) > 5 * 1024 * 1024:
        return jsonify({"error": "La imagen debe pesar como máximo 5 MB."}), 400

    carpeta = os.path.join(current_app.static_folder, "comprobantes")
    os.makedirs(carpeta, exist_ok=True)

    nombre_archivo = f"{uuid.uuid4().hex}.{ext}"
    ruta_archivo = os.path.join(carpeta, nombre_archivo)

    with open(ruta_archivo, "wb") as f:
        f.write(raw_bytes)

    return jsonify({"url": f"/static/comprobantes/{nombre_archivo}"}), 201


@bp.post("/servicios/<int:servicio_id>/gastos")
@roles_required("Chofer", "Administrador")
def gasto(servicio_id):
    try:
        data = GastoSchema().load(request.get_json(silent=True) or {})
    except ValidationError as exc:
        return jsonify({"error": exc.messages}), 400
    if data["monto"] > 50 and not data.get("fotografia_url"):
        return jsonify({"error": "Fotografía obligatoria para gastos mayores a Bs 50.00"}), 400

    servicio = _servicio_autorizado(servicio_id)
    existing = GastoRuta.query.filter_by(idempotency_key=data["idempotency_key"]).first()
    if existing:
        return jsonify({"id": existing.id, "duplicado": True})

    chofer = _chofer_actual(servicio)

    campos = {
        "empresa_id": g.empresa_id,
        "servicio_id": servicio.id,
        "tipo": data["tipo"],
        "monto": data["monto"],
        "fotografia_url": data.get("fotografia_url"),
        "idempotency_key": data["idempotency_key"],
        "sincronizado": True,
    }
    if hasattr(GastoRuta, "chofer_id") and chofer is not None:
        campos["chofer_id"] = chofer.id

    try:
        nuevo_gasto = GastoRuta(**campos)
        db.session.add(nuevo_gasto)
        db.session.commit()
    except SQLAlchemyError as exc:
        db.session.rollback()
        return jsonify({"error": f"Error de BD: {exc._message()}"}), 500
    except Exception as exc:
        db.session.rollback()
        return jsonify({"error": f"Error interno: {exc}"}), 500

    return jsonify({"id": nuevo_gasto.id, "duplicado": False}), 201


@bp.post("/sync")
@roles_required("Chofer", "Administrador")
def sync():
    try:
        data = SyncSchema().load(request.get_json(silent=True) or {})
    except ValidationError as exc:
        return jsonify({"error": exc.messages}), 400
    evento, duplicado = procesar_evento(
        g.empresa_id, data["idempotency_key"], data["tipo"], data["payload"]
    )
    db.session.commit()
    return jsonify({"id": evento.id, "procesado": evento.procesado, "duplicado": duplicado})


@pages_bp.get("/chofer/gastos/historial")
@page_required("Administrador", "Operador", "Chofer")
def gastos_historial_page():
    return render_template("chofer/gastos_historial.html", active_page="gastos_historial")


@bp.get("/servicios/<int:servicio_id>/gastos")
@roles_required("Administrador", "Operador", "Chofer")
def listar_gastos_servicio(servicio_id):
    servicio = Servicio.query.filter_by(
        id=servicio_id, empresa_id=g.empresa_id
    ).first_or_404()

    gastos = (
        GastoRuta.query.filter_by(empresa_id=g.empresa_id, servicio_id=servicio.id)
        .order_by(GastoRuta.id.desc())
        .all()
    )

    total = sum((float(g_item.monto or 0) for g_item in gastos), 0.0)

    return jsonify(
        {
            "servicio_id": servicio.id,
            "total_bs": round(total, 2),
            "gastos": [
                {
                    "id": item.id,
                    "tipo": item.tipo,
                    "monto": float(item.monto or 0),
                    "fotografia_url": item.fotografia_url,
                    "sincronizado": bool(item.sincronizado),
                    "idempotency_key": item.idempotency_key,
                    "created_at": item.created_at.isoformat() if item.created_at else None,
                }
                for item in gastos
            ],
        }
    )