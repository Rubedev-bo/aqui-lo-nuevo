import re
import unicodedata
from datetime import UTC, date, datetime, timedelta
from typing import Any, TypedDict

from flask import g
from sqlalchemy import or_

from app.models.costos import ParametroSistema
from app.models.empresa import Empresa
from app.models.flota import (
    Chofer,
    DocumentacionChofer,
    DocumentacionVehiculo,
    Vehiculo,
)
from app.models.operacion import PaqueteTuristico, Servicio, Solicitud
from app.services.costos import calcular_costo_para_solicitud
from app.utils.osrm import calculate_tramos


class Alternative(TypedDict):
    vehiculo_id: int
    chofer_id: int
    costo_estimado: float
    costo_desglosado: dict[str, float]
    distancia_a_km: float
    distancia_b_km: float
    duracion_estimada_min: float
    geometry: dict[str, Any] | None
    fuente_distancia: str
    justificacion_ranking: str


VEHICLE_DOCUMENTS = {
    "SOAT": {"SOAT", "SEGURO OBLIGATORIO"},
    "INSPECCION_TECNICA": {"INSPECCION TECNICA", "INSPECCION TECNICA VEHICULAR", "ITV"},
}
VEHICLE_CATEGORY_LIMITS = {"A": 7, "B": 20, "C": 1000}
NON_ACTIVE_STATES = {"CANCELADO", "ANULADO"}


def _normalize(value: str) -> str:
    decomposed = unicodedata.normalize("NFKD", value or "")
    ascii_text = "".join(char for char in decomposed if not unicodedata.combining(char))
    return re.sub(r"[^A-Z0-9]+", " ", ascii_text.upper()).strip()


def _vehicle_documents_are_current(
    documents: list[DocumentacionVehiculo],
    return_date: date,
) -> bool:
    latest_by_type: dict[str, date] = {}
    for document in documents:
        normalized_type = _normalize(document.tipo)
        latest_by_type[normalized_type] = max(
            latest_by_type.get(normalized_type, document.vence),
            document.vence,
        )
    for aliases in VEHICLE_DOCUMENTS.values():
        latest_expiry = max(
            (latest_by_type[alias] for alias in aliases if alias in latest_by_type),
            default=None,
        )
        if latest_expiry is None or latest_expiry < return_date:
            return False
    return True


def _driver_documents_are_current(
    documents: list[DocumentacionChofer],
    return_date: date,
) -> bool:
    return all(
        document.vence >= return_date
        for document in documents
        if not _normalize(document.tipo).startswith("LICENCIA")
    )


def _category_is_compatible(vehiculo: Vehiculo, chofer: Chofer) -> bool:
    category = _normalize(chofer.licencia_categoria)
    vehicle_type = _normalize(vehiculo.tipo)
    if category == vehicle_type:
        return True
    category_code = category.removeprefix("CATEGORIA ").strip()
    capacity_limit = VEHICLE_CATEGORY_LIMITS.get(category_code)
    if capacity_limit is not None:
        return vehiculo.capacidad <= capacity_limit
    return False


def _request_window(solicitud: Solicitud) -> tuple[datetime, datetime]:
    start = solicitud.salida
    end = solicitud.retorno
    if start.tzinfo is None:
        start = start.replace(tzinfo=UTC)
    if end.tzinfo is None:
        end = end.replace(tzinfo=UTC)
    return start, end + timedelta(minutes=30)


def _driver_window(solicitud: Solicitud) -> tuple[datetime, datetime]:
    start = solicitud.salida
    end = solicitud.retorno
    if start.tzinfo is None:
        start = start.replace(tzinfo=UTC)
    if end.tzinfo is None:
        end = end.replace(tzinfo=UTC)
    return start, end


def _windows_overlap(
    first_start: datetime,
    first_end: datetime,
    second_start: datetime,
    second_end: datetime,
) -> bool:
    return first_start < second_end and first_end > second_start


def _workload_for_driver(
    services: list[Servicio],
    requests_by_id: dict[int, Solicitud],
) -> tuple[list[tuple[Solicitud, Servicio]], int]:
    assigned: list[tuple[Solicitud, Servicio]] = []
    active_service_count = 0
    for service in services:
        if _normalize(service.estado) in NON_ACTIVE_STATES:
            continue
        previous = requests_by_id.get(service.solicitud_id)
        if previous is None:
            continue
        assigned.append((previous, service))
        previous_start, _ = _driver_window(previous)
        now = datetime.now(UTC)
        if now - timedelta(days=7) <= previous_start <= now:
            active_service_count += 1
    return assigned, active_service_count


def _vehicle_is_available(
    vehiculo: Vehiculo,
    solicitud: Solicitud,
    services: list[Servicio],
    requests_by_id: dict[int, Solicitud],
) -> bool:
    candidate_start, candidate_end = _request_window(solicitud)
    for service in services:
        if _normalize(service.estado) in NON_ACTIVE_STATES:
            continue
        previous = requests_by_id.get(service.solicitud_id)
        if previous is None:
            continue
        previous_start, previous_end = _request_window(previous)
        if _windows_overlap(candidate_start, candidate_end, previous_start, previous_end):
            return False
    return True


def _driver_is_available(
    solicitud: Solicitud,
    services: list[Servicio],
    requests_by_id: dict[int, Solicitud],
    proposed_duration_min: float,
) -> tuple[bool, int]:
    assigned, recent_count = _workload_for_driver(
        services,
        requests_by_id,
    )
    candidate_start, candidate_end = _driver_window(solicitud)
    for existing, _ in assigned:
        existing_start, existing_end = _driver_window(existing)
        if _windows_overlap(candidate_start, candidate_end, existing_start, existing_end):
            return False, recent_count
        if existing_end <= candidate_start:
            rest_hours = (candidate_start - existing_end).total_seconds() / 3600
        elif candidate_end <= existing_start:
            rest_hours = (existing_start - candidate_end).total_seconds() / 3600
        else:
            return False, recent_count
        if rest_hours < 8:
            return False, recent_count

    candidate_days = max(
        1,
        (solicitud.retorno.date() - solicitud.salida.date()).days + 1,
    )
    candidate_day_load = proposed_duration_min / candidate_days
    for day_index in range(candidate_days):
        duty_date = solicitud.salida.date() + timedelta(days=day_index)
        daily_minutes = candidate_day_load
        for existing, service in assigned:
            if not existing.salida.date() <= duty_date <= existing.retorno.date():
                continue
            existing_days = max(
                1,
                (existing.retorno.date() - existing.salida.date()).days + 1,
            )
            existing_duration = float(service.duracion_estimada_min or 0)
            if existing_duration <= 0:
                return False, recent_count
            daily_minutes += existing_duration / existing_days
        if daily_minutes > 600:
            return False, recent_count
    return True, recent_count


def _tenant_parameter(empresa_id: int, clave: str, default: float) -> float:
    parameter = ParametroSistema.query.filter_by(
        empresa_id=empresa_id,
        clave=clave,
    ).first()
    return float(parameter.valor) if parameter else default


def generar_alternativas(
    solicitud_id: int,
    excluir_servicio_id: int | None = None,
) -> list[Alternative]:
    empresa_id = getattr(g, "empresa_id", None)
    if empresa_id is None:
        raise RuntimeError("Se requiere un contexto de empresa para asignar")
    solicitud = Solicitud.query.filter_by(
        id=solicitud_id,
        empresa_id=empresa_id,
    ).first()
    if solicitud is None:
        raise ValueError("Solicitud no encontrada en la empresa activa")
    if solicitud.retorno <= solicitud.salida:
        raise ValueError("El retorno debe ser posterior a la salida")

    paquete = PaqueteTuristico.query.filter_by(
        id=solicitud.paquete_id,
        empresa_id=empresa_id,
        activo=True,
    ).first()
    if paquete is None:
        raise ValueError("El paquete turístico no está disponible")
    company = Empresa.query.filter_by(id=empresa_id, activo=True).first()
    if company is None:
        raise ValueError("La empresa activa no está disponible")
    if company.base_longitud is None or company.base_latitud is None:
        raise ValueError("Configure las coordenadas de la base de la empresa")

    base_coords = (float(company.base_longitud), float(company.base_latitud))
    hotel_coords = (float(solicitud.hotel_longitud), float(solicitud.hotel_latitud))
    destination_coords = (
        float(paquete.destino_longitud),
        float(paquete.destino_latitud),
    )
    tramo_a, tramo_b = calculate_tramos(
        base_coords,
        hotel_coords,
        destination_coords,
        float(paquete.distancia_estimada_km),
    )
    proposed_duration = tramo_a["duration_min"] + tramo_b["duration_min"]
    if proposed_duration <= 0:
        average_speed_kmh = _tenant_parameter(
            empresa_id,
            "velocidad_promedio_kmh",
            40,
        )
        if average_speed_kmh <= 0:
            raise ValueError("velocidad_promedio_kmh debe ser mayor a cero")
        proposed_duration = (
            (tramo_a["distance_km"] + tramo_b["distance_km"]) / float(average_speed_kmh) * 60
        )
    if proposed_duration <= 0:
        raise ValueError(
            "No se puede validar conducción diaria: configure una distancia estimada positiva"
        )

    vehicles = (
        Vehiculo.query.filter_by(
            empresa_id=empresa_id,
            operativo=True,
        )
        .filter(Vehiculo.capacidad >= solicitud.pasajeros)
        .all()
    )
    drivers = Chofer.query.filter_by(
        empresa_id=empresa_id,
        activo=True,
    ).all()

    vehicle_ids = [vehicle.id for vehicle in vehicles]
    driver_ids = [driver.id for driver in drivers]
    service_filters = []
    if vehicle_ids:
        service_filters.append(Servicio.vehiculo_id.in_(vehicle_ids))
    if driver_ids:
        service_filters.append(Servicio.chofer_id.in_(driver_ids))
    if service_filters:
        service_query = Servicio.query.filter(
            Servicio.empresa_id == empresa_id,
            or_(*service_filters),
        )
        if excluir_servicio_id is not None:
            service_query = service_query.filter(Servicio.id != excluir_servicio_id)
        services = service_query.all()
    else:
        services = []
    request_ids = {service.solicitud_id for service in services}
    requests_by_id = (
        {
            row.id: row
            for row in Solicitud.query.filter(
                Solicitud.empresa_id == empresa_id,
                Solicitud.id.in_(request_ids),
            ).all()
        }
        if request_ids
        else {}
    )
    services_by_vehicle: dict[int, list[Servicio]] = {}
    services_by_driver: dict[int, list[Servicio]] = {}
    for service in services:
        services_by_vehicle.setdefault(service.vehiculo_id, []).append(service)
        services_by_driver.setdefault(service.chofer_id, []).append(service)

    vehicle_document_rows = (
        DocumentacionVehiculo.query.filter(
            DocumentacionVehiculo.empresa_id == empresa_id,
            DocumentacionVehiculo.vehiculo_id.in_(vehicle_ids),
        ).all()
        if vehicle_ids
        else []
    )
    vehicle_documents: dict[int, list[DocumentacionVehiculo]] = {}
    for document in vehicle_document_rows:
        vehicle_documents.setdefault(document.vehiculo_id, []).append(document)
    driver_document_rows = (
        DocumentacionChofer.query.filter(
            DocumentacionChofer.empresa_id == empresa_id,
            DocumentacionChofer.chofer_id.in_(driver_ids),
        ).all()
        if driver_ids
        else []
    )
    driver_documents: dict[int, list[DocumentacionChofer]] = {}
    for document in driver_document_rows:
        driver_documents.setdefault(document.chofer_id, []).append(document)

    eligible: list[tuple[Alternative, int]] = []
    return_date = solicitud.retorno.date()
    days = max(1, paquete.dias)

    for vehicle in vehicles:
        if not _vehicle_documents_are_current(
            vehicle_documents.get(vehicle.id, []),
            return_date,
        ):
            continue
        if not _vehicle_is_available(
            vehicle,
            solicitud,
            services_by_vehicle.get(vehicle.id, []),
            requests_by_id,
        ):
            continue
        for driver in drivers:
            if driver.licencia_vigencia < return_date:
                continue
            if not _category_is_compatible(vehicle, driver):
                continue
            if not _driver_documents_are_current(
                driver_documents.get(driver.id, []),
                return_date,
            ):
                continue
            available, recent_count = _driver_is_available(
                solicitud,
                services_by_driver.get(driver.id, []),
                requests_by_id,
                proposed_duration,
            )
            if not available:
                continue

            people_with_per_diem = solicitud.personas_derecho_viatico
            costs = calcular_costo_para_solicitud(
                vehiculo_id=vehicle.id,
                chofer_id=driver.id,
                distancia_a_km=tramo_a["distance_km"],
                distancia_b_km=tramo_b["distance_km"],
                dias=days,
                viatico_diario=float(paquete.viatico_diario or 0),
                personas_con_derecho=people_with_per_diem,
            )
            item: Alternative = {
                "vehiculo_id": vehicle.id,
                "chofer_id": driver.id,
                "costo_estimado": costs["costo_estimado"],
                "costo_desglosado": {
                    "combustible": costs["costo_combustible"],
                    "viaticos": costs["costo_viaticos"],
                    "peajes": costs["peajes"],
                    "penalizacion_km_vacio": costs["penalizacion_km_vacio"],
                },
                "distancia_a_km": tramo_a["distance_km"],
                "distancia_b_km": tramo_b["distance_km"],
                "duracion_estimada_min": round(proposed_duration, 1),
                "geometry": {
                    "type": "FeatureCollection",
                    "features": [
                        {
                            "type": "Feature",
                            "properties": {"tramo": "A"},
                            "geometry": tramo_a["geometry"],
                        },
                        {
                            "type": "Feature",
                            "properties": {"tramo": "B"},
                            "geometry": tramo_b["geometry"],
                        },
                    ],
                },
                "fuente_distancia": (
                    "fallback"
                    if "fallback"
                    in {
                        tramo_a.get("fuente_distancia", "osrm"),
                        tramo_b.get("fuente_distancia", "osrm"),
                    }
                    else "osrm"
                ),
                "justificacion_ranking": "",
            }
            eligible.append((item, recent_count))

    eligible.sort(key=lambda pair: (pair[0]["costo_estimado"], pair[1]))
    alternatives: list[Alternative] = []
    for rank, (item, workload) in enumerate(eligible[:3], start=1):
        item["justificacion_ranking"] = (
            f"Alternativa #{rank}: costo total Bs {item['costo_estimado']:.2f}; "
            f"carga reciente del chofer {workload} servicio(s). "
            f"Distancia calculada con "
            f"{'OSRM' if item['fuente_distancia'] == 'osrm' else 'estimación del paquete'}."
        )
        alternatives.append(item)
    return alternatives
