import io
import math
from zipfile import BadZipFile

import requests
from flask import Blueprint, current_app, g, jsonify, render_template, request
from openpyxl import load_workbook
from openpyxl.utils.exceptions import InvalidFileException
from sqlalchemy.exc import IntegrityError

from app.extensions import db
from app.models.costos import ParametroSistema, PrecioCombustible
from app.models.empresa import Empresa
from app.models.operacion import PaqueteTuristico
from app.models.seguridad import Rol, Usuario, UsuarioRol
from app.utils.decorators import roles_required
from app.utils.security import hash_password
from app.utils.web_auth import page_required

bp = Blueprint("admin", __name__)
pages_bp = Blueprint("admin_pages", __name__, template_folder="templates")
VALID_ROLES = {"Administrador", "Operador", "Chofer"}


def _validate_roles(role_names):
    if not isinstance(role_names, list) or not all(
        isinstance(role_name, str) for role_name in role_names
    ):
        return None, "roles debe ser una lista de nombres"
    normalized = list(dict.fromkeys(name.strip() for name in role_names))
    if not normalized or any(name not in VALID_ROLES for name in normalized):
        return None, f"Los roles permitidos son: {', '.join(sorted(VALID_ROLES))}"
    roles = Rol.query.filter(Rol.nombre.in_(normalized)).all()
    if {role.nombre for role in roles} != set(normalized):
        return None, "Uno o más roles no existen; créelos antes de asignarlos"
    return roles, None


@bp.get("/usuarios")
@roles_required("Administrador")
def usuarios():
    rows = Usuario.query.filter_by(empresa_id=g.empresa_id).order_by(Usuario.id).all()
    return jsonify(
        [
            {
                "id": user.id,
                "nombre": user.nombre,
                "email": user.email,
                "activo": user.activo,
                "roles": sorted(assignment.rol.nombre for assignment in user.asignaciones_rol),
            }
            for user in rows
        ]
    )


@bp.post("/usuarios")
@roles_required("Administrador")
def crear_usuario():
    data = request.get_json(silent=True) or {}
    required = ("nombre", "email", "password")
    if not all(isinstance(data.get(key), str) and data[key].strip() for key in required):
        return jsonify({"error": "nombre, email y password son requeridos"}), 400
    if len(data["password"]) < 12:
        return jsonify({"error": "La contraseña debe tener al menos 12 caracteres"}), 400
    roles, error = _validate_roles(data.get("roles", ["Operador"]))
    if error:
        return jsonify({"error": error}), 400
    email = data["email"].strip().lower()
    if Usuario.query.filter_by(empresa_id=g.empresa_id, email=email).first():
        return jsonify({"error": "El correo ya existe en esta empresa"}), 409
    user = Usuario(
        empresa_id=g.empresa_id,
        nombre=data["nombre"].strip(),
        email=email,
        password_hash=hash_password(data["password"]),
    )
    db.session.add(user)
    try:
        db.session.flush()
        db.session.add_all(UsuarioRol(usuario_id=user.id, rol_id=role.id) for role in roles)
        db.session.commit()
    except IntegrityError:
        db.session.rollback()
        return jsonify({"error": "No se pudo crear el usuario; verifica correo y roles"}), 409
    return jsonify({"id": user.id, "roles": [role.nombre for role in roles]}), 201


@bp.patch("/usuarios/<int:usuario_id>")
@roles_required("Administrador")
def actualizar_usuario(usuario_id):
    user = Usuario.query.filter_by(
        id=usuario_id,
        empresa_id=g.empresa_id,
    ).first_or_404()
    data = request.get_json(silent=True) or {}
    if "nombre" in data:
        if not isinstance(data["nombre"], str) or not data["nombre"].strip():
            return jsonify({"error": "nombre debe ser texto no vacío"}), 400
        user.nombre = data["nombre"].strip()
    if "activo" in data:
        if not isinstance(data["activo"], bool):
            return jsonify({"error": "activo debe ser booleano"}), 400
        user.activo = data["activo"]
    if "password" in data:
        if not isinstance(data["password"], str) or len(data["password"]) < 12:
            return jsonify({"error": "La contraseña debe tener al menos 12 caracteres"}), 400
        user.password_hash = hash_password(data["password"])
    db.session.commit()
    return jsonify({"id": user.id, "nombre": user.nombre, "activo": user.activo})


@bp.put("/usuarios/<int:usuario_id>/roles")
@roles_required("Administrador")
def asignar_roles_usuario(usuario_id):
    user = Usuario.query.filter_by(
        id=usuario_id,
        empresa_id=g.empresa_id,
    ).first_or_404()
    roles, error = _validate_roles((request.get_json(silent=True) or {}).get("roles"))
    if error:
        return jsonify({"error": error}), 400
    UsuarioRol.query.filter_by(usuario_id=user.id).delete()
    db.session.add_all(UsuarioRol(usuario_id=user.id, rol_id=role.id) for role in roles)
    db.session.commit()
    return jsonify({"usuario_id": user.id, "roles": [role.nombre for role in roles]})


@bp.delete("/usuarios/<int:usuario_id>")
@roles_required("Administrador")
def desactivar_usuario(usuario_id):
    user = Usuario.query.filter_by(
        id=usuario_id,
        empresa_id=g.empresa_id,
    ).first_or_404()
    if user.id == g.usuario_id:
        return jsonify({"error": "No puedes desactivar tu propio usuario"}), 409
    user.activo = False
    db.session.commit()
    return jsonify({"id": user.id, "activo": False})


@bp.get("/roles")
@roles_required("Administrador")
def listar_roles():
    return jsonify(
        [{"id": role.id, "nombre": role.nombre} for role in Rol.query.order_by(Rol.nombre).all()]
    )


@bp.post("/roles")
@roles_required("Administrador")
def crear_rol():
    data = request.get_json(silent=True) or {}
    name = data.get("nombre")
    if not isinstance(name, str) or not name.strip():
        return jsonify({"error": "nombre es requerido"}), 400
    name = name.strip()
    if name not in VALID_ROLES:
        return jsonify(
            {"error": f"Los roles permitidos son: {', '.join(sorted(VALID_ROLES))}"}
        ), 400
    if Rol.query.filter_by(nombre=name).first():
        return jsonify({"error": "El rol ya existe"}), 409
    role = Rol(nombre=name)
    db.session.add(role)
    db.session.commit()
    return jsonify({"id": role.id, "nombre": role.nombre}), 201


@bp.delete("/roles/<int:rol_id>")
@roles_required("Administrador")
def eliminar_rol(rol_id):
    role = Rol.query.filter_by(id=rol_id).first_or_404()
    if role.nombre in VALID_ROLES:
        return jsonify({"error": "Los roles del sistema no se pueden eliminar"}), 409
    if UsuarioRol.query.filter_by(rol_id=role.id).first():
        return jsonify({"error": "No se puede eliminar un rol asignado a usuarios"}), 409
    db.session.delete(role)
    db.session.commit()
    return "", 204


@bp.get("/paquetes")
@roles_required("Administrador", "Operador")
def listar_paquetes():
    return jsonify(
        [
            {
                "id": package.id,
                "nombre": package.nombre,
                "distancia_estimada_km": float(package.distancia_estimada_km),
                "destino_latitud": float(package.destino_latitud),
                "destino_longitud": float(package.destino_longitud),
            }
            for package in PaqueteTuristico.query.filter_by(
                empresa_id=g.empresa_id,
                activo=True,
            ).all()
        ]
    )


@bp.post("/paquetes")
@roles_required("Administrador")
def crear_paquete():
    data = request.get_json(silent=True) or {}
    required = ("nombre", "destino_latitud", "destino_longitud")
    if not all(key in data for key in required):
        return jsonify({"error": "Datos de paquete incompletos"}), 400
    try:
        latitude = float(data["destino_latitud"])
        longitude = float(data["destino_longitud"])
        distance = float(data.get("distancia_estimada_km", 0))
        per_diem = float(data.get("viatico_diario", 0))
        days = int(data.get("dias", 1))
    except (TypeError, ValueError):
        return jsonify({"error": "Coordenadas y valores numéricos inválidos"}), 400
    if not -90 <= latitude <= 90 or not -180 <= longitude <= 180:
        return jsonify({"error": "Coordenadas fuera de rango"}), 400
    if distance < 0 or per_diem < 0 or days < 1:
        return jsonify(
            {"error": "Distancia y viático no pueden ser negativos; días debe ser positivo"}
        ), 400
    package = PaqueteTuristico(
        empresa_id=g.empresa_id,
        nombre=data["nombre"].strip(),
        destino_latitud=latitude,
        destino_longitud=longitude,
        distancia_estimada_km=distance,
        viatico_diario=per_diem,
        dias=days,
    )
    db.session.add(package)
    db.session.commit()
    return jsonify({"id": package.id}), 201


@bp.post("/paquetes/importar")
@roles_required("Administrador")
def importar_paquetes():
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
        "nombre",
        "destino_latitud",
        "destino_longitud",
        "distancia_estimada_km",
        "viatico_diario",
        "dias",
    }
    if not required_headers.issubset(headers):
        workbook.close()
        missing_headers = ", ".join(sorted(required_headers - set(headers)))
        return jsonify(
            {"error": f"Faltan columnas requeridas: {missing_headers}"}
        ), 400
    index = {name: headers.index(name) for name in required_headers}
    packages = []
    errors = []
    for row_number, values in enumerate(
        sheet.iter_rows(min_row=2, values_only=True),
        start=2,
    ):
        if not any(value is not None for value in values):
            continue
        try:
            row = {name: values[position] for name, position in index.items()}
            name = str(row["nombre"]).strip()
            latitude = float(row["destino_latitud"])
            longitude = float(row["destino_longitud"])
            distance = float(row["distancia_estimada_km"])
            per_diem = float(row["viatico_diario"])
            days = int(row["dias"])
            if (
                not name
                or len(name) > 150
                or not -90 <= latitude <= 90
                or not -180 <= longitude <= 180
                or not all(
                    math.isfinite(number) and number >= 0
                    for number in (distance, per_diem)
                )
                or days < 1
            ):
                raise ValueError("Nombre, coordenadas, distancia, viático o días fuera de rango")
            packages.append(
                PaqueteTuristico(
                    empresa_id=g.empresa_id,
                    nombre=name,
                    destino_latitud=latitude,
                    destino_longitud=longitude,
                    distancia_estimada_km=distance,
                    viatico_diario=per_diem,
                    dias=days,
                )
            )
        except (TypeError, ValueError, IndexError) as exc:
            errors.append({"fila": row_number, "error": str(exc)})
            if len(errors) >= 50:
                break
    workbook.close()
    if errors:
        return jsonify({"error": "El archivo contiene filas inválidas", "filas": errors}), 422
    if not packages:
        return jsonify({"error": "El archivo no contiene paquetes para importar"}), 400
    db.session.add_all(packages)
    try:
        db.session.commit()
    except IntegrityError:
        db.session.rollback()
        return jsonify(
            {"error": "No se pudo importar el catálogo; verifica duplicados e integridad"}
        ), 409
    return jsonify({"importados": len(packages)}), 201


@bp.patch("/paquetes/<int:paquete_id>")
@roles_required("Administrador")
def actualizar_paquete(paquete_id):
    package = PaqueteTuristico.query.filter_by(
        id=paquete_id,
        empresa_id=g.empresa_id,
    ).first_or_404()
    data = request.get_json(silent=True) or {}
    for key, low, high in (
        ("destino_latitud", -90, 90),
        ("destino_longitud", -180, 180),
        ("distancia_estimada_km", 0, None),
        ("viatico_diario", 0, None),
        ("dias", 1, None),
    ):
        if key in data:
            try:
                value = int(data[key]) if key == "dias" else float(data[key])
            except (TypeError, ValueError):
                return jsonify({"error": f"{key} debe ser numérico"}), 400
            if value < low or (high is not None and value > high):
                return jsonify({"error": f"{key} fuera de rango"}), 400
            setattr(package, key, value)
    if "nombre" in data:
        if not isinstance(data["nombre"], str) or not data["nombre"].strip():
            return jsonify({"error": "nombre debe ser texto no vacío"}), 400
        package.nombre = data["nombre"].strip()
    if "activo" in data:
        if not isinstance(data["activo"], bool):
            return jsonify({"error": "activo debe ser booleano"}), 400
        package.activo = data["activo"]
    db.session.commit()
    return jsonify({"id": package.id, "nombre": package.nombre, "activo": package.activo})


@bp.get("/parametros")
@roles_required("Administrador")
def listar_parametros():
    return jsonify(
        [
            {"id": row.id, "clave": row.clave, "valor": float(row.valor)}
            for row in ParametroSistema.query.filter_by(empresa_id=g.empresa_id)
            .order_by(ParametroSistema.clave)
            .all()
        ]
    )


@bp.put("/parametros/<string:clave>")
@roles_required("Administrador")
def actualizar_parametro(clave):
    data = request.get_json(silent=True) or {}
    try:
        value = float(data["valor"])
    except (KeyError, TypeError, ValueError):
        return jsonify({"error": "valor numérico requerido"}), 400
    if value < 0:
        return jsonify({"error": "valor no puede ser negativo"}), 400
    parameter = ParametroSistema.query.filter_by(
        empresa_id=g.empresa_id,
        clave=clave,
    ).first()
    if parameter is None:
        parameter = ParametroSistema(empresa_id=g.empresa_id, clave=clave, valor=value)
        db.session.add(parameter)
    else:
        parameter.valor = value
    db.session.commit()
    return jsonify({"id": parameter.id, "clave": parameter.clave, "valor": float(parameter.valor)})


@bp.delete("/parametros/<string:clave>")
@roles_required("Administrador")
def eliminar_parametro(clave):
    parameter = ParametroSistema.query.filter_by(
        empresa_id=g.empresa_id,
        clave=clave,
    ).first_or_404()
    db.session.delete(parameter)
    db.session.commit()
    return "", 204


@bp.get("/geo/reverse")
@roles_required("Administrador")
def geocodificar_direccion_inversa():
    try:
        latitude = float(request.args.get("lat", ""))
        longitude = float(request.args.get("lon", ""))
    except ValueError:
        return jsonify({"error": "lat y lon deben ser coordenadas numéricas"}), 400
    if (
        not math.isfinite(latitude)
        or not math.isfinite(longitude)
        or not -90 <= latitude <= 90
        or not -180 <= longitude <= 180
    ):
        return jsonify({"error": "Coordenadas fuera de rango"}), 400

    try:
        response = requests.get(
            "https://nominatim.openstreetmap.org/reverse",
            params={
                "format": "jsonv2",
                "lat": latitude,
                "lon": longitude,
                "addressdetails": "1",
            },
            headers={
                "Accept": "application/json",
                "Accept-Language": "es",
                "User-Agent": current_app.config["NOMINATIM_USER_AGENT"],
            },
            timeout=5,
        )
        response.raise_for_status()
        payload = response.json()
    except requests.Timeout:
        current_app.logger.warning("Nominatim agotó el tiempo para geocodificación inversa")
        return jsonify({"error": "El servicio de direcciones tardó demasiado"}), 504
    except (requests.RequestException, ValueError):
        current_app.logger.warning(
            "Nominatim no pudo resolver la geocodificación inversa", exc_info=True
        )
        return jsonify({"error": "No se pudo consultar el servicio de direcciones"}), 502

    if not isinstance(payload, dict):
        current_app.logger.warning("Nominatim devolvió una respuesta inesperada")
        return jsonify({"error": "Respuesta inválida del servicio de direcciones"}), 502
    provider_error = payload.get("error")
    if isinstance(provider_error, str) and provider_error.lower() == "unable to geocode":
        return jsonify({"direccion": ""})

    address = payload.get("display_name")
    if not isinstance(address, str):
        current_app.logger.warning("Nominatim respondió sin una dirección")
        return jsonify({"error": "Respuesta inválida del servicio de direcciones"}), 502
    return jsonify({"direccion": address.strip()[:250]})


@bp.put("/empresa/base")
@roles_required("Administrador")
def actualizar_base_empresa():
    data = request.get_json(silent=True) or {}
    try:
        latitude = float(data["latitud"])
        longitude = float(data["longitud"])
    except (KeyError, TypeError, ValueError):
        return jsonify({"error": "latitud y longitud numéricas son requeridas"}), 400
    if not -90 <= latitude <= 90 or not -180 <= longitude <= 180:
        return jsonify({"error": "Coordenadas fuera de rango"}), 400
    company = Empresa.query.filter_by(id=g.empresa_id).first_or_404()
    company.base_latitud = latitude
    company.base_longitud = longitude
    if "nombre_base_agencia" in data:
        if (
            not isinstance(data["nombre_base_agencia"], str)
            or len(data["nombre_base_agencia"].strip()) > 100
        ):
            return jsonify({"error": "nombre_base_agencia debe tener hasta 100 caracteres"}), 400
        company.nombre_base_agencia = data["nombre_base_agencia"].strip() or None
    if "direccion_base_agencia" in data:
        if not isinstance(data["direccion_base_agencia"], str):
            return jsonify({"error": "direccion_base_agencia debe ser texto"}), 400
        company.direccion_base_agencia = data["direccion_base_agencia"].strip()
    db.session.commit()
    return jsonify(
        {
            "empresa_id": company.id,
            "nombre_base_agencia": company.nombre_base_agencia,
            "direccion_base_agencia": company.direccion_base_agencia,
            "latitud": float(company.base_latitud),
            "longitud": float(company.base_longitud),
        }
    )


@bp.get("/empresa/base")
@roles_required("Administrador")
def obtener_base_empresa():
    company = Empresa.query.filter_by(id=g.empresa_id).first_or_404()
    return jsonify(
        {
            "empresa_id": company.id,
            "nombre_base_agencia": company.nombre_base_agencia,
            "direccion_base_agencia": company.direccion_base_agencia,
            "latitud": float(company.base_latitud) if company.base_latitud is not None else None,
            "longitud": float(company.base_longitud) if company.base_longitud is not None else None,
            "zona_recojo": {
                "limites_aproximados_no_oficiales": True,
                "lat_min": current_app.config["PICKUP_GEOFENCE_BOUNDS"][0],
                "lat_max": current_app.config["PICKUP_GEOFENCE_BOUNDS"][1],
                "lng_min": current_app.config["PICKUP_GEOFENCE_BOUNDS"][2],
                "lng_max": current_app.config["PICKUP_GEOFENCE_BOUNDS"][3],
            },
        }
    )


@bp.get("/combustibles")
@roles_required("Administrador", "Operador")
def listar_precios_combustible():
    rows = (
        PrecioCombustible.query.filter_by(
            empresa_id=g.empresa_id,
        )
        .order_by(PrecioCombustible.vigente_desde.desc())
        .all()
    )
    return jsonify(
        [
            {
                "id": row.id,
                "combustible": row.combustible,
                "precio": float(row.precio),
                "vigente_desde": row.vigente_desde.isoformat(),
            }
            for row in rows
        ]
    )


@bp.post("/combustibles")
@roles_required("Administrador")
def crear_precio_combustible():
    data = request.get_json(silent=True) or {}
    if data.get("combustible") not in {"Gasolina", "Diesel"}:
        return jsonify({"error": "combustible debe ser Gasolina o Diesel"}), 400
    try:
        price = float(data["precio"])
        from datetime import date

        valid_from = date.fromisoformat(data["vigente_desde"])
    except (KeyError, TypeError, ValueError):
        return jsonify({"error": "precio y vigente_desde (YYYY-MM-DD) válidos son requeridos"}), 400
    if price <= 0:
        return jsonify({"error": "precio debe ser mayor a cero"}), 400
    row = PrecioCombustible(
        empresa_id=g.empresa_id,
        combustible=data["combustible"],
        precio=price,
        vigente_desde=valid_from,
    )
    db.session.add(row)
    db.session.commit()
    return jsonify({"id": row.id}), 201


@pages_bp.get("/admin")
@page_required("Administrador")
def dashboard():
    return render_template("admin/dashboard.html", active_page="dashboard")


@pages_bp.get("/admin/usuarios")
@page_required("Administrador")
def usuarios_page():
    return render_template("admin/users.html", active_page="users")


@pages_bp.get("/admin/configuracion")
@page_required("Administrador")
def configuracion_page():
    return render_template("admin/settings.html", active_page="settings")
