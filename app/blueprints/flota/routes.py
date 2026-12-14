from datetime import date, timedelta

from flask import Blueprint, g, jsonify, render_template, request
from sqlalchemy.exc import IntegrityError

from app.extensions import db
from app.models.flota import (
    Chofer,
    DocumentacionChofer,
    DocumentacionVehiculo,
    Vehiculo,
)
from app.models.seguridad import Usuario
from app.utils.decorators import roles_required
from app.utils.web_auth import page_required

bp = Blueprint("flota", __name__)
pages_bp = Blueprint("flota_pages", __name__, template_folder="templates")
VEHICLE_FIELDS = {
    "placa",
    "marca",
    "tipo",
    "capacidad",
    "rendimiento_km_l",
    "combustible",
    "operativo",
    "base_latitud",
    "base_longitud",
}


def _parse_date(value, field_name):
    try:
        return date.fromisoformat(value)
    except (TypeError, ValueError) as exc:
        raise ValueError(f"{field_name} debe tener formato YYYY-MM-DD") from exc


def _vehicle_payload(vehicle):
    return {
        "id": vehicle.id,
        "placa": vehicle.placa,
        "marca": vehicle.marca,
        "tipo": vehicle.tipo,
        "capacidad": vehicle.capacidad,
        "rendimiento_km_l": float(vehicle.rendimiento_km_l),
        "combustible": vehicle.combustible,
        "operativo": vehicle.operativo,
        "base_latitud": float(vehicle.base_latitud) if vehicle.base_latitud is not None else None,
        "base_longitud": float(vehicle.base_longitud)
        if vehicle.base_longitud is not None
        else None,
    }


def _driver_payload(driver):
    return {
        "id": driver.id,
        "nombre": driver.nombre,
        "licencia_categoria": driver.licencia_categoria,
        "licencia_vigencia": driver.licencia_vigencia.isoformat(),
        "activo": driver.activo,
    }


@bp.get("/vehiculos")
@roles_required("Administrador", "Operador")
def listar_vehiculos():
    rows = Vehiculo.query.filter_by(empresa_id=g.empresa_id).order_by(Vehiculo.placa).all()
    return jsonify([_vehicle_payload(vehicle) for vehicle in rows])


@bp.post("/vehiculos")
@roles_required("Administrador")
def crear_vehiculo():
    data = request.get_json(silent=True) or {}
    if not all(
        isinstance(data.get(key), str) and data[key].strip()
        for key in ("placa", "marca", "tipo")
    ) or not all(
        isinstance(data.get(key), (int, float)) and not isinstance(data[key], bool)
        for key in ("capacidad", "rendimiento_km_l")
    ):
        return jsonify(
            {"error": "placa, marca, tipo, capacidad y rendimiento_km_l son requeridos"}
        ), 400
    if not data["marca"].strip() or len(data["marca"].strip()) > 50:
        return jsonify({"error": "marca es requerida y debe tener hasta 50 caracteres"}), 400
    try:
        capacity = int(data["capacidad"])
        consumption = float(data["rendimiento_km_l"])
        latitude = float(data["base_latitud"]) if data.get("base_latitud") is not None else None
        longitude = float(data["base_longitud"]) if data.get("base_longitud") is not None else None
    except (TypeError, ValueError):
        return jsonify({"error": "Capacidad, rendimiento o coordenadas inválidas"}), 400
    if capacity < 1 or consumption <= 0:
        return jsonify({"error": "Capacidad y rendimiento deben ser mayores a cero"}), 400
    brand = data.get("marca", "")
    if not isinstance(brand, str) or len(brand.strip()) > 50:
        return jsonify({"error": "marca debe tener hasta 50 caracteres"}), 400
    if (latitude is None) != (longitude is None):
        return jsonify({"error": "Debe proporcionar ambas coordenadas base"}), 400
    if (
        latitude is not None
        and longitude is not None
        and (not -90 <= latitude <= 90 or not -180 <= longitude <= 180)
    ):
        return jsonify({"error": "Coordenadas base fuera de rango"}), 400
    vehicle = Vehiculo(
        empresa_id=g.empresa_id,
        placa=data["placa"].strip().upper(),
        marca=brand.strip() or None,
        tipo=data["tipo"].strip(),
        capacidad=capacity,
        rendimiento_km_l=consumption,
        combustible=data.get("combustible", "Gasolina"),
        operativo=data.get("operativo", True),
        base_latitud=latitude,
        base_longitud=longitude,
    )
    if vehicle.combustible not in {"Gasolina", "Diesel"}:
        return jsonify({"error": "combustible debe ser Gasolina o Diesel"}), 400
    if not isinstance(vehicle.operativo, bool):
        return jsonify({"error": "operativo debe ser booleano"}), 400
    db.session.add(vehicle)
    try:
        db.session.commit()
    except IntegrityError:
        db.session.rollback()
        return jsonify({"error": "La placa ya está registrada en esta empresa"}), 409
    return jsonify(_vehicle_payload(vehicle)), 201


@bp.patch("/vehiculos/<int:vehiculo_id>")
@roles_required("Administrador")
def actualizar_vehiculo(vehiculo_id):
    vehicle = Vehiculo.query.filter_by(
        id=vehiculo_id,
        empresa_id=g.empresa_id,
    ).first_or_404()
    data = request.get_json(silent=True) or {}
    unknown = set(data) - VEHICLE_FIELDS
    if unknown:
        return jsonify({"error": f"Campos no reconocidos: {', '.join(sorted(unknown))}"}), 400
    if "placa" in data:
        if not isinstance(data["placa"], str) or not data["placa"].strip():
            return jsonify({"error": "placa debe ser texto no vacío"}), 400
        vehicle.placa = data["placa"].strip().upper()
    if "tipo" in data:
        if not isinstance(data["tipo"], str) or not data["tipo"].strip():
            return jsonify({"error": "tipo debe ser texto no vacío"}), 400
        vehicle.tipo = data["tipo"].strip()
    if "marca" in data:
        if (
            not isinstance(data["marca"], str)
            or not data["marca"].strip()
            or len(data["marca"].strip()) > 50
        ):
            return jsonify({"error": "marca es requerida y debe tener hasta 50 caracteres"}), 400
        vehicle.marca = data["marca"].strip()
    for key in ("capacidad", "rendimiento_km_l"):
        if key in data:
            try:
                value = int(data[key]) if key == "capacidad" else float(data[key])
            except (TypeError, ValueError):
                return jsonify({"error": f"{key} inválido"}), 400
            if value <= 0:
                return jsonify({"error": f"{key} debe ser mayor a cero"}), 400
            setattr(vehicle, key, value)
    if "combustible" in data:
        if data["combustible"] not in {"Gasolina", "Diesel"}:
            return jsonify({"error": "combustible debe ser Gasolina o Diesel"}), 400
        vehicle.combustible = data["combustible"]
    if "operativo" in data:
        if not isinstance(data["operativo"], bool):
            return jsonify({"error": "operativo debe ser booleano"}), 400
        vehicle.operativo = data["operativo"]
    for key, low, high in (
        ("base_latitud", -90, 90),
        ("base_longitud", -180, 180),
    ):
        if key in data:
            try:
                coordinate_value = float(data[key]) if data[key] is not None else None
            except (TypeError, ValueError):
                return jsonify({"error": f"{key} inválido"}), 400
            if coordinate_value is not None and not low <= coordinate_value <= high:
                return jsonify({"error": f"{key} fuera de rango"}), 400
            setattr(vehicle, key, coordinate_value)
    if (vehicle.base_latitud is None) != (vehicle.base_longitud is None):
        return jsonify({"error": "Debe proporcionar ambas coordenadas base"}), 400
    try:
        db.session.commit()
    except IntegrityError:
        db.session.rollback()
        return jsonify({"error": "La placa ya está registrada en esta empresa"}), 409
    return jsonify(_vehicle_payload(vehicle))


@bp.delete("/vehiculos/<int:vehiculo_id>")
@roles_required("Administrador")
def desactivar_vehiculo(vehiculo_id):
    vehicle = Vehiculo.query.filter_by(
        id=vehiculo_id,
        empresa_id=g.empresa_id,
    ).first_or_404()
    vehicle.operativo = False
    db.session.commit()
    return jsonify({"id": vehicle.id, "operativo": False})


@bp.get("/choferes")
@roles_required("Administrador", "Operador")
def listar_choferes():
    rows = Chofer.query.filter_by(empresa_id=g.empresa_id).order_by(Chofer.nombre).all()
    return jsonify([_driver_payload(driver) for driver in rows])


@bp.post("/choferes")
@roles_required("Administrador")
def crear_chofer():
    data = request.get_json(silent=True) or {}
    if not all(
        isinstance(data.get(key), str) and data[key].strip()
        for key in (
            "nombre",
            "licencia_categoria",
            "licencia_vigencia",
        )
    ):
        return jsonify(
            {"error": "nombre, licencia_categoria y licencia_vigencia son requeridos"}
        ), 400
    try:
        licence_expiry = _parse_date(data["licencia_vigencia"], "licencia_vigencia")
    except ValueError as exc:
        return jsonify({"error": str(exc)}), 400
    usuario_id = data.get("usuario_id")
    if (
        usuario_id is not None
        and Usuario.query.filter_by(
            id=usuario_id,
            empresa_id=g.empresa_id,
        ).first()
        is None
    ):
        return jsonify({"error": "usuario_id no pertenece a la empresa activa"}), 400
    driver = Chofer(
        empresa_id=g.empresa_id,
        nombre=data["nombre"].strip(),
        licencia_categoria=data["licencia_categoria"].strip(),
        licencia_vigencia=licence_expiry,
        usuario_id=usuario_id,
        activo=data.get("activo", True),
    )
    if not isinstance(driver.activo, bool):
        return jsonify({"error": "activo debe ser booleano"}), 400
    db.session.add(driver)
    db.session.commit()
    return jsonify(_driver_payload(driver)), 201


@bp.patch("/choferes/<int:chofer_id>")
@roles_required("Administrador")
def actualizar_chofer(chofer_id):
    driver = Chofer.query.filter_by(
        id=chofer_id,
        empresa_id=g.empresa_id,
    ).first_or_404()
    data = request.get_json(silent=True) or {}
    if "nombre" in data:
        if not isinstance(data["nombre"], str) or not data["nombre"].strip():
            return jsonify({"error": "nombre debe ser texto no vacío"}), 400
        driver.nombre = data["nombre"].strip()
    if "licencia_categoria" in data:
        if (
            not isinstance(data["licencia_categoria"], str)
            or not data["licencia_categoria"].strip()
        ):
            return jsonify({"error": "licencia_categoria debe ser texto no vacío"}), 400
        driver.licencia_categoria = data["licencia_categoria"].strip()
    if "licencia_vigencia" in data:
        try:
            driver.licencia_vigencia = _parse_date(data["licencia_vigencia"], "licencia_vigencia")
        except ValueError as exc:
            return jsonify({"error": str(exc)}), 400
    if "activo" in data:
        if not isinstance(data["activo"], bool):
            return jsonify({"error": "activo debe ser booleano"}), 400
        driver.activo = data["activo"]
    db.session.commit()
    return jsonify(_driver_payload(driver))


@bp.delete("/choferes/<int:chofer_id>")
@roles_required("Administrador")
def desactivar_chofer(chofer_id):
    driver = Chofer.query.filter_by(
        id=chofer_id,
        empresa_id=g.empresa_id,
    ).first_or_404()
    driver.activo = False
    db.session.commit()
    return jsonify({"id": driver.id, "activo": False})


@bp.post("/vehiculos/<int:vehiculo_id>/documentacion")
@roles_required("Administrador")
def crear_documentacion_vehiculo(vehiculo_id):
    vehicle = Vehiculo.query.filter_by(
        id=vehiculo_id,
        empresa_id=g.empresa_id,
    ).first_or_404()
    data = request.get_json(silent=True) or {}
    if not isinstance(data.get("tipo"), str) or not data["tipo"].strip():
        return jsonify({"error": "tipo es requerido"}), 400
    try:
        expiry = _parse_date(data.get("vence"), "vence")
    except ValueError as exc:
        return jsonify({"error": str(exc)}), 400
    document = DocumentacionVehiculo(
        empresa_id=g.empresa_id,
        vehiculo_id=vehicle.id,
        tipo=data["tipo"].strip(),
        vence=expiry,
    )
    db.session.add(document)
    db.session.commit()
    return jsonify({"id": document.id}), 201


@bp.get("/vehiculos/<int:vehiculo_id>/documentacion")
@roles_required("Administrador", "Operador")
def listar_documentacion_vehiculo(vehiculo_id):
    vehicle = Vehiculo.query.filter_by(
        id=vehiculo_id,
        empresa_id=g.empresa_id,
    ).first_or_404()
    rows = (
        DocumentacionVehiculo.query.filter_by(
            empresa_id=g.empresa_id,
            vehiculo_id=vehicle.id,
        )
        .order_by(DocumentacionVehiculo.vence)
        .all()
    )
    return jsonify(
        [{"id": row.id, "tipo": row.tipo, "vence": row.vence.isoformat()} for row in rows]
    )


@bp.patch("/documentacion/vehiculos/<int:documento_id>")
@roles_required("Administrador")
def actualizar_documentacion_vehiculo(documento_id):
    document = DocumentacionVehiculo.query.filter_by(
        id=documento_id,
        empresa_id=g.empresa_id,
    ).first_or_404()
    data = request.get_json(silent=True) or {}
    if "tipo" in data:
        if not isinstance(data["tipo"], str) or not data["tipo"].strip():
            return jsonify({"error": "tipo debe ser texto no vacío"}), 400
        document.tipo = data["tipo"].strip()
    if "vence" in data:
        try:
            document.vence = _parse_date(data["vence"], "vence")
        except ValueError as exc:
            return jsonify({"error": str(exc)}), 400
    db.session.commit()
    return jsonify({"id": document.id, "tipo": document.tipo, "vence": document.vence.isoformat()})


@bp.delete("/documentacion/vehiculos/<int:documento_id>")
@roles_required("Administrador")
def eliminar_documentacion_vehiculo(documento_id):
    document = DocumentacionVehiculo.query.filter_by(
        id=documento_id,
        empresa_id=g.empresa_id,
    ).first_or_404()
    db.session.delete(document)
    db.session.commit()
    return "", 204


@bp.post("/choferes/<int:chofer_id>/documentacion")
@roles_required("Administrador")
def crear_documentacion_chofer(chofer_id):
    driver = Chofer.query.filter_by(
        id=chofer_id,
        empresa_id=g.empresa_id,
    ).first_or_404()
    data = request.get_json(silent=True) or {}
    if not isinstance(data.get("tipo"), str) or not data["tipo"].strip():
        return jsonify({"error": "tipo es requerido"}), 400
    try:
        expiry = _parse_date(data.get("vence"), "vence")
    except ValueError as exc:
        return jsonify({"error": str(exc)}), 400
    document = DocumentacionChofer(
        empresa_id=g.empresa_id,
        chofer_id=driver.id,
        tipo=data["tipo"].strip(),
        vence=expiry,
    )
    db.session.add(document)
    db.session.commit()
    return jsonify({"id": document.id}), 201


@bp.get("/choferes/<int:chofer_id>/documentacion")
@roles_required("Administrador", "Operador")
def listar_documentacion_chofer(chofer_id):
    driver = Chofer.query.filter_by(
        id=chofer_id,
        empresa_id=g.empresa_id,
    ).first_or_404()
    rows = (
        DocumentacionChofer.query.filter_by(
            empresa_id=g.empresa_id,
            chofer_id=driver.id,
        )
        .order_by(DocumentacionChofer.vence)
        .all()
    )
    return jsonify(
        [{"id": row.id, "tipo": row.tipo, "vence": row.vence.isoformat()} for row in rows]
    )


@bp.patch("/documentacion/choferes/<int:documento_id>")
@roles_required("Administrador")
def actualizar_documentacion_chofer(documento_id):
    document = DocumentacionChofer.query.filter_by(
        id=documento_id,
        empresa_id=g.empresa_id,
    ).first_or_404()
    data = request.get_json(silent=True) or {}
    if "tipo" in data:
        if not isinstance(data["tipo"], str) or not data["tipo"].strip():
            return jsonify({"error": "tipo debe ser texto no vacío"}), 400
        document.tipo = data["tipo"].strip()
    if "vence" in data:
        try:
            document.vence = _parse_date(data["vence"], "vence")
        except ValueError as exc:
            return jsonify({"error": str(exc)}), 400
    db.session.commit()
    return jsonify({"id": document.id, "tipo": document.tipo, "vence": document.vence.isoformat()})


@bp.delete("/documentacion/choferes/<int:documento_id>")
@roles_required("Administrador")
def eliminar_documentacion_chofer(documento_id):
    document = DocumentacionChofer.query.filter_by(
        id=documento_id,
        empresa_id=g.empresa_id,
    ).first_or_404()
    db.session.delete(document)
    db.session.commit()
    return "", 204


@bp.get("/documentacion/alertas")
@roles_required("Administrador", "Operador")
def alertas_documentacion():
    today = date.today()
    warning_date = today + timedelta(days=30)
    vehicle_docs = (
        DocumentacionVehiculo.query.filter_by(
            empresa_id=g.empresa_id,
        )
        .filter(DocumentacionVehiculo.vence <= warning_date)
        .all()
    )
    driver_docs = (
        DocumentacionChofer.query.filter_by(
            empresa_id=g.empresa_id,
        )
        .filter(DocumentacionChofer.vence <= warning_date)
        .all()
    )
    return jsonify(
        {
            "vehiculos": [
                {
                    "id": doc.id,
                    "vehiculo_id": doc.vehiculo_id,
                    "tipo": doc.tipo,
                    "vence": doc.vence.isoformat(),
                    "estado": "Vencido" if doc.vence < today else "Por vencer",
                }
                for doc in vehicle_docs
            ],
            "choferes": [
                {
                    "id": doc.id,
                    "chofer_id": doc.chofer_id,
                    "tipo": doc.tipo,
                    "vence": doc.vence.isoformat(),
                    "estado": "Vencido" if doc.vence < today else "Por vencer",
                }
                for doc in driver_docs
            ],
        }
    )


@pages_bp.get("/flota/vehiculos")
@page_required("Administrador", "Operador")
def vehiculos_page():
    return render_template("flota/vehicles.html", active_page="vehicles")


@pages_bp.get("/flota/choferes")
@page_required("Administrador", "Operador")
def choferes_page():
    return render_template("flota/drivers.html", active_page="drivers")


@pages_bp.get("/flota/documentos")
@page_required("Administrador", "Operador")
def documentos_page():
    return render_template("flota/documents.html", active_page="documents")
