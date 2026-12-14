import csv
import io
import math
from datetime import timedelta
from urllib.parse import quote

from flask import Blueprint, g, jsonify, render_template, request, send_file
from openpyxl import Workbook

from app.extensions import db
from app.models.costos import GastoAdicional, GastoRuta
from app.models.flota import Chofer, Vehiculo
from app.models.operacion import HistorialAsignacion, Servicio, Solicitud
from app.utils.decorators import roles_required
from app.utils.web_auth import page_required

bp = Blueprint("reportes", __name__)
pages_bp = Blueprint("reportes_pages", __name__, template_folder="templates")


@pages_bp.get("/reportes")
@page_required("Administrador", "Operador")
def reportes_page():
    return render_template("reportes/index.html", active_page="reports")


@bp.get("/costos")
@roles_required("Administrador", "Operador")
def costos():
    servicios = Servicio.query.filter_by(empresa_id=g.empresa_id).all()
    total_estimado = sum((float(s.costo_estimado or 0) for s in servicios), 0.0)
    gastos_en_ruta = sum(
        (float(x.monto) for x in GastoRuta.query.filter_by(empresa_id=g.empresa_id).all()), 0.0
    )
    gastos_adicionales = sum(
        (
            float(x.monto)
            for x in GastoAdicional.query.filter_by(empresa_id=g.empresa_id).all()
        ),
        0.0,
    )
    gastos = gastos_en_ruta + gastos_adicionales
    return jsonify(
        {
            "costo_estimado": round(total_estimado, 2),
            "gastos_reales": round(gastos, 2),
            "desviacion": round(gastos - total_estimado, 2),
        }
    )


@bp.get("/utilizacion")
@roles_required("Administrador", "Operador")
def utilization():
    servicios = Servicio.query.filter_by(empresa_id=g.empresa_id).all()
    por_vehiculo: dict[str, int] = {}
    for servicio in servicios:
        key = str(servicio.vehiculo_id)
        por_vehiculo[key] = por_vehiculo.get(key, 0) + 1
    return jsonify({"servicios_por_vehiculo": por_vehiculo})


@bp.get("/desviaciones")
@roles_required("Administrador", "Operador")
def desviaciones():
    rows = []
    for servicio in Servicio.query.filter_by(empresa_id=g.empresa_id).all():
        gastos_en_ruta = sum(
            (float(x.monto) for x in GastoRuta.query.filter_by(servicio_id=servicio.id).all()), 0.0
        )
        gastos_adicionales = sum(
            (
                float(x.monto)
                for x in GastoAdicional.query.filter_by(servicio_id=servicio.id).all()
            ),
            0.0,
        )
        gastos = gastos_en_ruta + gastos_adicionales
        estimado = float(servicio.costo_estimado or 0)
        rows.append(
            {
                "servicio_id": servicio.id,
                "estimado": round(estimado, 2),
                "gastos": round(gastos, 2),
                "desviacion": round(gastos - estimado, 2),
            }
        )
    return jsonify(rows)


@bp.get("/historial")
@roles_required("Administrador", "Operador")
def historial():
    query = Servicio.query.filter_by(empresa_id=g.empresa_id)
    vehicle_id = request.args.get("vehiculo_id", type=int)
    driver_id = request.args.get("chofer_id", type=int)
    if vehicle_id is not None:
        query = query.filter_by(vehiculo_id=vehicle_id)
    if driver_id is not None:
        query = query.filter_by(chofer_id=driver_id)
    rows = []
    for service in query.order_by(Servicio.created_at.desc()).limit(500):
        request_row = Solicitud.query.filter_by(
            id=service.solicitud_id,
            empresa_id=g.empresa_id,
        ).first()
        vehicle = Vehiculo.query.filter_by(
            id=service.vehiculo_id,
            empresa_id=g.empresa_id,
        ).first()
        driver = Chofer.query.filter_by(
            id=service.chofer_id,
            empresa_id=g.empresa_id,
        ).first()
        rows.append(
            {
                "servicio_id": service.id,
                "estado": service.estado,
                "cliente": request_row.cliente_nombre if request_row else None,
                "vehiculo_id": service.vehiculo_id,
                "vehiculo_placa": vehicle.placa if vehicle else None,
                "chofer_id": service.chofer_id,
                "chofer_nombre": driver.nombre if driver else None,
                "salida": request_row.salida.isoformat() if request_row else None,
                "distancia_estimada_km": round(
                    float(service.distancia_a_km or 0) + float(service.distancia_b_km or 0),
                    2,
                ),
                "distancia_real_km": float(service.distancia_real_km)
                if service.distancia_real_km is not None
                else None,
            }
        )
    assignments = HistorialAsignacion.query.filter_by(
        empresa_id=g.empresa_id,
    ).order_by(HistorialAsignacion.created_at.desc()).limit(500).all()
    return jsonify({"servicios": rows, "sustituciones": [
        {
            "servicio_id": row.servicio_id,
            "vehiculo_anterior_id": row.vehiculo_anterior_id,
            "chofer_anterior_id": row.chofer_anterior_id,
            "vehiculo_nuevo_id": row.vehiculo_nuevo_id,
            "chofer_nuevo_id": row.chofer_nuevo_id,
            "motivo": row.motivo_sustitucion,
            "fecha": row.created_at.isoformat() if row.created_at else None,
        }
        for row in assignments
    ]})


@bp.get("/conflictos")
@roles_required("Administrador", "Operador")
def conflictos():
    rows = Servicio.query.filter(
        Servicio.empresa_id == g.empresa_id,
        Servicio.estado.notin_(("Cancelado", "Liquidado")),
    ).all()
    conflicts = []
    request_ids = {row.solicitud_id for row in rows}
    requests_by_id = {
        row.id: row
        for row in Solicitud.query.filter(
            Solicitud.empresa_id == g.empresa_id,
            Solicitud.id.in_(request_ids),
        ).all()
    } if request_ids else {}
    for index, first in enumerate(rows):
        first_request = requests_by_id.get(first.solicitud_id)
        if first_request is None:
            continue
        first_end = first_request.retorno + timedelta(minutes=30)
        for second in rows[index + 1:]:
            if first.vehiculo_id != second.vehiculo_id and first.chofer_id != second.chofer_id:
                continue
            second_request = requests_by_id.get(second.solicitud_id)
            if second_request is None:
                continue
            overlaps = (
                first_request.salida < second_request.retorno + timedelta(minutes=30)
                and first_end > second_request.salida
            )
            if overlaps:
                conflicts.append(
                    {
                        "servicios": [first.id, second.id],
                        "vehiculo_id": (
                            first.vehiculo_id
                            if first.vehiculo_id == second.vehiculo_id
                            else None
                        ),
                        "chofer_id": (
                            first.chofer_id if first.chofer_id == second.chofer_id else None
                        ),
                        "motivo": "Solapamiento de horarios",
                    }
                )
    return jsonify(conflicts)


@bp.put("/servicios/<int:servicio_id>/eficiencia")
@roles_required("Administrador", "Operador")
def registrar_eficiencia(servicio_id):
    service = Servicio.query.filter_by(
        id=servicio_id,
        empresa_id=g.empresa_id,
    ).first_or_404()
    if service.estado == "Liquidado":
        return jsonify({"error": "Un servicio liquidado es inmutable"}), 409
    data = request.get_json(silent=True) or {}
    try:
        distance = float(data["distancia_real_km"])
        fuel = float(data["combustible_real_litros"])
    except (KeyError, TypeError, ValueError):
        return jsonify({"error": "distancia_real_km y combustible_real_litros son requeridos"}), 400
    if not math.isfinite(distance) or not math.isfinite(fuel) or distance < 0 or fuel < 0:
        return jsonify({"error": "Los valores reales deben ser finitos y no negativos"}), 400
    estimated_distance = float(service.distancia_a_km or 0) + float(service.distancia_b_km or 0)
    vehicle = Vehiculo.query.filter_by(
        id=service.vehiculo_id,
        empresa_id=g.empresa_id,
    ).first_or_404()
    estimated_fuel = estimated_distance / float(vehicle.rendimiento_km_l)
    deviation = (
        round(abs(distance - estimated_distance) / estimated_distance * 100, 1)
        if estimated_distance > 0
        else None
    )
    service.distancia_real_km = distance
    service.combustible_real_litros = fuel
    db.session.commit()
    return jsonify(
        {
            "servicio_id": service.id,
            "distancia_estimada_km": round(estimated_distance, 2),
            "distancia_real_km": distance,
            "combustible_estimado_litros": round(estimated_fuel, 2),
            "combustible_real_litros": fuel,
            "desviacion_porcentaje": deviation,
            "alerta_desviacion": deviation is not None and deviation > 10,
        }
    )


@bp.post("/servicios/<int:servicio_id>/gastos-adicionales")
@roles_required("Administrador", "Operador")
def registrar_gasto_adicional(servicio_id):
    service = Servicio.query.filter_by(
        id=servicio_id,
        empresa_id=g.empresa_id,
    ).first_or_404()
    if service.estado == "Liquidado":
        return jsonify({"error": "Un servicio liquidado es inmutable"}), 409
    data = request.get_json(silent=True) or {}
    tipo, description = data.get("tipo"), data.get("descripcion")
    if not isinstance(tipo, str) or not tipo.strip() or len(tipo) > 80:
        return jsonify({"error": "tipo es requerido y debe tener hasta 80 caracteres"}), 400
    if not isinstance(description, str) or not description.strip() or len(description) > 250:
        return jsonify({"error": "descripcion es requerida y debe tener hasta 250 caracteres"}), 400
    try:
        amount = float(data["monto"])
    except (KeyError, TypeError, ValueError):
        return jsonify({"error": "monto numérico requerido"}), 400
    contracted = data.get("subcontratado", False)
    if not math.isfinite(amount) or amount <= 0 or not isinstance(contracted, bool):
        return jsonify({"error": "monto debe ser positivo y subcontratado booleano"}), 400
    expense = GastoAdicional(
        empresa_id=g.empresa_id,
        servicio_id=service.id,
        tipo=tipo.strip(),
        descripcion=description.strip(),
        monto=amount,
        subcontratado=contracted,
        usuario_id=g.usuario_id,
    )
    db.session.add(expense)
    db.session.commit()
    return jsonify({"id": expense.id}), 201


@bp.get("/servicios/<int:servicio_id>/whatsapp")
@roles_required("Administrador", "Operador")
def itinerario_whatsapp(servicio_id):
    service = Servicio.query.filter_by(
        id=servicio_id,
        empresa_id=g.empresa_id,
    ).first_or_404()
    request_row = Solicitud.query.filter_by(
        id=service.solicitud_id,
        empresa_id=g.empresa_id,
    ).first_or_404()
    stops = " → ".join([request_row.hotel_nombre, "Destino del paquete"])
    message = (
        f"RutaFácil · Servicio #{service.id}\n"
        f"Cliente: {request_row.cliente_nombre or 'No registrado'}\n"
        f"Recojo: {request_row.hotel_nombre} "
        f"({request_row.hotel_direccion_texto or 'sin dirección'})\n"
        f"Salida: {request_row.salida.isoformat()}\n"
        f"Ruta: {stops}\n"
        f"Pasajeros: {request_row.pasajeros}"
    )
    return jsonify(
        {
            "mensaje": message,
            "url_whatsapp": f"https://wa.me/?text={quote(message)}",
        }
    )


def _export_rows():
    rows = []
    for service in Servicio.query.filter_by(empresa_id=g.empresa_id).order_by(Servicio.id):
        request_row = Solicitud.query.filter_by(
            id=service.solicitud_id,
            empresa_id=g.empresa_id,
        ).first()
        rows.append(
            [
                service.id,
                request_row.cliente_nombre if request_row else "",
                service.estado,
                service.vehiculo_id,
                service.chofer_id,
                request_row.salida.isoformat() if request_row else "",
                round(float(service.distancia_a_km or 0) + float(service.distancia_b_km or 0), 2),
                float(service.distancia_real_km) if service.distancia_real_km is not None else "",
                float(service.costo_estimado or 0),
            ]
        )
    return rows


@bp.get("/export.csv")
@roles_required("Administrador", "Operador")
def exportar_csv():
    stream = io.StringIO(newline="")
    writer = csv.writer(stream)
    writer.writerow(
        ["servicio_id", "cliente", "estado", "vehiculo_id", "chofer_id", "salida",
         "distancia_estimada_km", "distancia_real_km", "costo_estimado_bs"]
    )
    writer.writerows(_export_rows())
    response = send_file(
        io.BytesIO(stream.getvalue().encode("utf-8-sig")),
        mimetype="text/csv",
        as_attachment=True,
        download_name="rutafacil-servicios.csv",
    )
    return response


@bp.get("/export.xlsx")
@roles_required("Administrador", "Operador")
def exportar_excel():
    workbook = Workbook()
    sheet = workbook.active
    sheet.title = "Servicios"
    sheet.append(
        ["servicio_id", "cliente", "estado", "vehiculo_id", "chofer_id", "salida",
         "distancia_estimada_km", "distancia_real_km", "costo_estimado_bs"]
    )
    for row in _export_rows():
        sheet.append(row)
    output = io.BytesIO()
    workbook.save(output)
    output.seek(0)
    return send_file(
        output,
        mimetype="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        as_attachment=True,
        download_name="rutafacil-servicios.xlsx",
    )
