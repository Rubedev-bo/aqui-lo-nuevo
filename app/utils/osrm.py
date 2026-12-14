import logging
import math
from typing import Any, TypedDict

import requests
from flask import current_app

logger = logging.getLogger(__name__)


class RouteLeg(TypedDict):
    distance_km: float
    duration_min: float
    geometry: dict[str, Any] | None
    fuente_distancia: str


class WaypointRoute(TypedDict):
    distance_km: float
    duration_min: float
    geometry: dict[str, Any]
    legs: list[dict[str, float]]


class OptimizedRoute(WaypointRoute):
    waypoint_order: list[int]


class RouteUnavailableError(RuntimeError):
    """Raised when OSRM returns no usable route."""


def _validate_coordinate(coordinate: tuple[float, float]) -> tuple[float, float]:
    if len(coordinate) != 2:
        raise ValueError("Cada coordenada debe contener longitud y latitud")
    longitude, latitude = map(float, coordinate)
    if not (-180 <= longitude <= 180 and -90 <= latitude <= 90):
        raise ValueError("Coordenadas fuera de rango")
    return longitude, latitude


def route_leg(
    origin_lng_lat: tuple[float, float],
    destination_lng_lat: tuple[float, float],
) -> RouteLeg:
    origin = _validate_coordinate(origin_lng_lat)
    destination = _validate_coordinate(destination_lng_lat)
    coordinates = f"{origin[0]},{origin[1]};{destination[0]},{destination[1]}"
    url = f"{current_app.config['OSRM_URL']}/route/v1/driving/{coordinates}"
    response = requests.get(
        url,
        params={"overview": "full", "geometries": "geojson"},
        timeout=5,
    )
    response.raise_for_status()
    payload = response.json()
    routes = payload.get("routes")
    if payload.get("code") != "Ok" or not routes:
        raise RouteUnavailableError("OSRM no encontró una ruta")
    route = routes[0]
    return {
        "distance_km": round(float(route["distance"]) / 1000.0, 2),
        "duration_min": round(float(route["duration"]) / 60.0, 1),
        "geometry": route.get("geometry"),
        "fuente_distancia": "osrm",
    }


def route_waypoints(
    points_lng_lat: list[tuple[float, float]],
) -> WaypointRoute:
    if not 2 <= len(points_lng_lat) <= 25:
        raise ValueError("La ruta debe tener entre 2 y 25 puntos")
    points = [_validate_coordinate(point) for point in points_lng_lat]
    coordinates = ";".join(f"{longitude},{latitude}" for longitude, latitude in points)
    url = f"{current_app.config['OSRM_URL']}/route/v1/driving/{coordinates}"
    response = requests.get(
        url,
        params={"overview": "full", "geometries": "geojson"},
        timeout=5,
    )
    response.raise_for_status()
    try:
        payload = response.json()
    except ValueError as exc:
        raise RouteUnavailableError("OSRM respondió con un JSON inválido") from exc
    if not isinstance(payload, dict):
        raise RouteUnavailableError("OSRM respondió con un formato inválido")
    routes = payload.get("routes")
    if (
        payload.get("code") != "Ok"
        or not isinstance(routes, list)
        or not routes
        or not isinstance(routes[0], dict)
    ):
        raise RouteUnavailableError("OSRM no encontró una ruta para esos puntos")

    route = routes[0]
    geometry = route.get("geometry")
    raw_legs = route.get("legs")
    if (
        not isinstance(geometry, dict)
        or geometry.get("type") != "LineString"
        or not isinstance(geometry.get("coordinates"), list)
        or not isinstance(raw_legs, list)
        or len(raw_legs) != len(points) - 1
    ):
        raise RouteUnavailableError("OSRM respondió con una ruta incompleta")

    legs: list[dict[str, float]] = []
    try:
        for leg in raw_legs:
            distance_m = float(leg["distance"])
            duration_s = float(leg["duration"])
            if not math.isfinite(distance_m) or not math.isfinite(duration_s):
                raise ValueError
            legs.append(
                {
                    "distance_km": round(distance_m / 1000.0, 2),
                    "duration_min": round(duration_s / 60.0, 1),
                }
            )
        distance_m = float(route["distance"])
        duration_s = float(route["duration"])
        if not math.isfinite(distance_m) or not math.isfinite(duration_s):
            raise ValueError
    except (KeyError, TypeError, ValueError) as exc:
        raise RouteUnavailableError("OSRM respondió con métricas de ruta inválidas") from exc

    return {
        "distance_km": round(distance_m / 1000.0, 2),
        "duration_min": round(duration_s / 60.0, 1),
        "geometry": geometry,
        "legs": legs,
    }


def optimize_waypoints(points_lng_lat: list[tuple[float, float]]) -> OptimizedRoute:
    if not 2 <= len(points_lng_lat) <= 25:
        raise ValueError("La ruta debe tener entre 2 y 25 puntos")
    points = [_validate_coordinate(point) for point in points_lng_lat]
    coordinates = ";".join(f"{longitude},{latitude}" for longitude, latitude in points)
    url = f"{current_app.config['OSRM_URL']}/trip/v1/driving/{coordinates}"
    response = requests.get(
        url,
        params={
            "roundtrip": "false",
            "source": "first",
            "destination": "last",
            "overview": "full",
            "geometries": "geojson",
        },
        timeout=5,
    )
    response.raise_for_status()
    try:
        payload = response.json()
    except ValueError as exc:
        raise RouteUnavailableError("OSRM respondió con un JSON inválido") from exc
    trips = payload.get("trips") if isinstance(payload, dict) else None
    waypoints = payload.get("waypoints") if isinstance(payload, dict) else None
    if (
        not isinstance(payload, dict)
        or payload.get("code") != "Ok"
        or not isinstance(trips, list)
        or not trips
        or not isinstance(waypoints, list)
        or len(waypoints) != len(points)
        or not isinstance(trips[0], dict)
    ):
        raise RouteUnavailableError("OSRM no encontró una secuencia válida para esos puntos")
    trip = trips[0]
    geometry = trip.get("geometry")
    raw_legs = trip.get("legs")
    if not isinstance(raw_legs, list):
        raise RouteUnavailableError("OSRM respondió con una secuencia de tramos inválida")
    try:
        waypoint_order = [int(item["waypoint_index"]) for item in waypoints]
        legs = [
            {
                "distance_km": round(float(leg["distance"]) / 1000, 2),
                "duration_min": round(float(leg["duration"]) / 60, 1),
            }
            for leg in raw_legs
        ]
        distance_m = float(trip["distance"])
        duration_s = float(trip["duration"])
    except (KeyError, TypeError, ValueError) as exc:
        raise RouteUnavailableError("OSRM respondió con métricas de ruta inválidas") from exc
    if (
        sorted(waypoint_order) != list(range(len(points)))
        or len(legs) != len(points) - 1
        or not isinstance(geometry, dict)
        or geometry.get("type") != "LineString"
        or not math.isfinite(distance_m)
        or not math.isfinite(duration_s)
        or any(
            not math.isfinite(leg["distance_km"]) or not math.isfinite(leg["duration_min"])
            for leg in legs
        )
    ):
        raise RouteUnavailableError("OSRM respondió con una secuencia incompleta")
    return {
        "distance_km": round(distance_m / 1000, 2),
        "duration_min": round(duration_s / 60, 1),
        "geometry": geometry,
        "legs": legs,
        "waypoint_order": waypoint_order,
    }


def calculate_tramos(
    base_coords: tuple[float, float],
    hotel_coords: tuple[float, float],
    destino_coords: tuple[float, float],
    distancia_estimada_b: float,
) -> tuple[RouteLeg, RouteLeg]:
    fallback_a: RouteLeg = {
        "distance_km": 0.0,
        "duration_min": 0.0,
        "geometry": None,
        "fuente_distancia": "fallback",
    }
    fallback_b: RouteLeg = {
        "distance_km": round(float(distancia_estimada_b or 0), 2),
        "duration_min": 0.0,
        "geometry": None,
        "fuente_distancia": "fallback",
    }
    try:
        tramo_a = route_leg(base_coords, hotel_coords)
        tramo_b = route_leg(hotel_coords, destino_coords)
    except (
        requests.RequestException,
        RouteUnavailableError,
        ValueError,
        KeyError,
        TypeError,
    ) as exc:
        logger.warning("OSRM no disponible; se usa distancia estimada del paquete: %s", exc)
        return fallback_a, fallback_b
    return tramo_a, tramo_b
