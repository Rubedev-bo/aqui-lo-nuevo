from flask import current_app


def pickup_location_status(latitude: float, longitude: float) -> str:
    """Return whether a point is in the approximate, non-official service area."""
    lat_min, lat_max, lng_min, lng_max = current_app.config["PICKUP_GEOFENCE_BOUNDS"]
    if not lat_min <= latitude <= lat_max or not lng_min <= longitude <= lng_max:
        return "outside"
    margin = current_app.config["PICKUP_GEOFENCE_WARNING_DEGREES"]
    distance_to_edge = min(
        latitude - lat_min,
        lat_max - latitude,
        longitude - lng_min,
        lng_max - longitude,
    )
    if distance_to_edge <= margin:
        return "near_boundary"
    return "inside"
