"""EC-E-09: reject/quarantine KB rows whose coordinates fall outside
Rajasthan's bounding box (+50 km buffer, since Agra-edge legs exist as
transit references)."""

import math

# Rajasthan's rough extent (WGS84 degrees).
_RAJASTHAN_BBOX = (23.0, 69.0, 30.5, 78.5)  # (min_lat, min_lon, max_lat, max_lon)
_BUFFER_KM = 50.0
_KM_PER_DEG_LAT = 111.0


def within_rajasthan_bbox(lat: float, lon: float) -> bool:
    """True if (lat, lon) is inside the Rajasthan bbox, expanded by a 50 km
    buffer on every side (roughly converted to degrees; longitude buffer
    widens with latitude, so we use the same conservative per-degree
    approximation on both axes)."""
    min_lat, min_lon, max_lat, max_lon = _RAJASTHAN_BBOX
    buffer_deg = _BUFFER_KM / _KM_PER_DEG_LAT
    return (
        min_lat - buffer_deg <= lat <= max_lat + buffer_deg
        and min_lon - buffer_deg <= lon <= max_lon + buffer_deg
    )


def validate_geofence(data: dict) -> bool:
    """Returns True if `data`'s geo_lat/geo_lon (if present) pass the
    Rajasthan geofence. Rows with no coordinates at all are not this
    guard's concern (not every KB row is geocoded) and pass through."""
    lat, lon = data.get("geo_lat"), data.get("geo_lon")
    if lat is None or lon is None:
        return True
    if not (isinstance(lat, int | float) and isinstance(lon, int | float)):
        return False
    if math.isnan(lat) or math.isnan(lon):
        return False
    return within_rajasthan_bbox(lat, lon)
