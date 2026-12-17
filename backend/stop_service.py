"""
WaitWise AI – GTFS Stop Service
=================================
Provides stop search and lookup functions over the Delhi GTFS stops dataset.

Functions
---------
search_stops(query, limit=10)
    Case-insensitive partial-name search.

get_stop_by_id(stop_id)
    Exact lookup by GTFS stop_id.

get_stops_nearby(latitude, longitude, radius_km=2.0, limit=10)
    Proximity search ordered by Haversine distance.

Design decisions
----------------
* Stop data is loaded once and cached at module level.  Subsequent calls
  read from the in-memory cache; no repeated file I/O.
* The cache can be invalidated by calling reload_stops(), which is also
  useful in tests.
* All public functions accept an optional ``_stops_data`` parameter so
  tests can inject synthetic data without touching the filesystem.
* Distance is calculated with the Haversine formula using only the
  Python standard library (math module).  No external packages required.
* stop_id values are always returned as strings.
* No stop information is invented; every result comes directly from
  the GTFS source file.

GTFS file location
------------------
Resolved from this module's own path:
    <repo>/data/raw/Version1/stops.txt

Expected columns: stop_id, stop_code, stop_name, stop_lat, stop_lon
"""

import math
from pathlib import Path
from typing import Any, Dict, List, Optional

import pandas as pd


# --------------------------------------------------
# GTFS DATA PATH  (mirrors gtfs_explorer.DATA_DIR)
# --------------------------------------------------

_GTFS_DIR  = Path(__file__).resolve().parent.parent / "data" / "raw" / "Version1"
_STOPS_FILE = _GTFS_DIR / "stops.txt"


# --------------------------------------------------
# MODULE-LEVEL CACHE
# --------------------------------------------------

# Stored as a list of plain dicts after the first load.
# None means "not yet loaded"; [] means "loaded but empty".
_stops_cache: Optional[List[Dict[str, Any]]] = None


# --------------------------------------------------
# INTERNAL HELPERS
# --------------------------------------------------

def _load_stops_from_file(path: Path) -> List[Dict[str, Any]]:
    """
    Read stops.txt and return a list of stop dicts.

    Each dict contains:
        stop_id   : str
        stop_code : str  (may be empty)
        stop_name : str
        stop_lat  : float | None
        stop_lon  : float | None

    Raises FileNotFoundError if the file is absent.
    Raises ValueError if the file is unreadable or missing required columns.
    """
    if not path.exists():
        raise FileNotFoundError(
            f"GTFS stops file not found: {path}"
        )

    try:
        df = pd.read_csv(
            path,
            dtype=str,
            keep_default_na=False,
            encoding="utf-8-sig",
        )
    except Exception as exc:
        raise ValueError(f"Could not read stops file: {exc}") from exc

    required = {"stop_id", "stop_name"}
    missing  = required - set(df.columns)
    if missing:
        raise ValueError(
            f"stops.txt is missing required columns: {sorted(missing)}"
        )

    stops: List[Dict[str, Any]] = []
    for _, row in df.iterrows():
        lat = _parse_coord(row.get("stop_lat", ""))
        lon = _parse_coord(row.get("stop_lon", ""))
        stops.append({
            "stop_id":   str(row["stop_id"]).strip(),
            "stop_code": str(row.get("stop_code", "")).strip(),
            "stop_name": str(row["stop_name"]).strip(),
            "stop_lat":  lat,
            "stop_lon":  lon,
        })

    return stops


def _parse_coord(value: str) -> Optional[float]:
    """
    Parse a coordinate string to float; return None on failure.
    Silently handles empty strings, whitespace, and malformed values.
    """
    try:
        f = float(str(value).strip())
        # Sanity-check: plausible global coordinate range.
        if math.isfinite(f):
            return f
        return None
    except (ValueError, TypeError):
        return None


def _get_stops(
    _stops_data: Optional[List[Dict[str, Any]]] = None
) -> List[Dict[str, Any]]:
    """
    Return the stop list from cache, loading it on first access.
    Tests can pass synthetic data via ``_stops_data`` to bypass the cache.
    """
    global _stops_cache

    if _stops_data is not None:
        return _stops_data

    if _stops_cache is None:
        _stops_cache = _load_stops_from_file(_STOPS_FILE)

    return _stops_cache


def _haversine_km(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    """
    Return the great-circle distance in kilometres between two points
    specified in decimal degrees.

    Uses the Haversine formula.  Accuracy is sufficient for stop-proximity
    queries (error < 0.5% at the distances involved).
    """
    r = 6_371.0  # Earth mean radius in km

    phi1 = math.radians(lat1)
    phi2 = math.radians(lat2)
    d_phi = math.radians(lat2 - lat1)
    d_lam = math.radians(lon2 - lon1)

    a = (math.sin(d_phi / 2) ** 2
         + math.cos(phi1) * math.cos(phi2) * math.sin(d_lam / 2) ** 2)
    return r * 2 * math.atan2(math.sqrt(a), math.sqrt(1 - a))


# --------------------------------------------------
# PUBLIC API
# --------------------------------------------------

def reload_stops() -> None:
    """
    Force a reload of stop data from disk on the next function call.
    Useful when the GTFS file has been updated, or in tests.
    """
    global _stops_cache
    _stops_cache = None


def search_stops(
    query: str,
    limit: int = 10,
    *,
    _stops_data: Optional[List[Dict[str, Any]]] = None,
) -> Dict[str, Any]:
    """
    Search GTFS stops by name using case-insensitive partial matching.

    Parameters
    ----------
    query : str
        Substring to search for in stop names.  Whitespace is stripped.
        Must not be blank.
    limit : int, default 10
        Maximum number of results to return.  Clamped to [1, 200].
    _stops_data : list, optional
        Inject synthetic stop data (for tests).  When provided the
        module-level cache and filesystem are bypassed entirely.

    Returns
    -------
    dict::

        On success:
        {
            "success": True,
            "query":   str,
            "results": [
                {
                    "stop_id":   str,
                    "stop_code": str,
                    "stop_name": str,
                    "stop_lat":  float | None,
                    "stop_lon":  float | None,
                },
                ...
            ],
            "total":   int,       # number of matches returned
            "data_note": str
        }

        On error:
        {
            "success":      False,
            "error_type":   "validation" | "data_unavailable",
            "error_detail": str
        }
    """
    query = str(query).strip() if query is not None else ""
    if not query:
        return {
            "success":      False,
            "error_type":   "validation",
            "error_detail": "query must not be blank.",
        }

    try:
        limit = max(1, min(int(limit), 200))
    except (TypeError, ValueError):
        limit = 10

    try:
        stops = _get_stops(_stops_data)
    except (FileNotFoundError, ValueError) as exc:
        return {
            "success":      False,
            "error_type":   "data_unavailable",
            "error_detail": str(exc),
        }

    query_lower = query.lower()
    results: List[Dict[str, Any]] = []

    for stop in stops:
        if query_lower in stop["stop_name"].lower():
            results.append({
                "stop_id":   stop["stop_id"],
                "stop_code": stop["stop_code"],
                "stop_name": stop["stop_name"],
                "stop_lat":  stop["stop_lat"],
                "stop_lon":  stop["stop_lon"],
            })
            if len(results) == limit:
                break

    return {
        "success":   True,
        "query":     query,
        "results":   results,
        "total":     len(results),
        "data_note": (
            "Results are from the static GTFS schedule. "
            "Stop names and locations reflect the dataset version in use."
        ),
    }


def get_stop_by_id(
    stop_id: str,
    *,
    _stops_data: Optional[List[Dict[str, Any]]] = None,
) -> Dict[str, Any]:
    """
    Retrieve one stop by its exact GTFS stop_id.

    Parameters
    ----------
    stop_id : str
        The GTFS stop_id to look up.  Must not be blank.
    _stops_data : list, optional
        Inject synthetic stop data (for tests).

    Returns
    -------
    dict::

        On success:
        {
            "success": True,
            "stop": {
                "stop_id":   str,
                "stop_code": str,
                "stop_name": str,
                "stop_lat":  float | None,
                "stop_lon":  float | None,
            }
        }

        When not found:
        {
            "success":      False,
            "error_type":   "not_found",
            "error_detail": str
        }

        On error:
        {
            "success":      False,
            "error_type":   "validation" | "data_unavailable",
            "error_detail": str
        }
    """
    stop_id = str(stop_id).strip() if stop_id is not None else ""
    if not stop_id:
        return {
            "success":      False,
            "error_type":   "validation",
            "error_detail": "stop_id must not be blank.",
        }

    try:
        stops = _get_stops(_stops_data)
    except (FileNotFoundError, ValueError) as exc:
        return {
            "success":      False,
            "error_type":   "data_unavailable",
            "error_detail": str(exc),
        }

    for stop in stops:
        if stop["stop_id"] == stop_id:
            return {
                "success": True,
                "stop": {
                    "stop_id":   stop["stop_id"],
                    "stop_code": stop["stop_code"],
                    "stop_name": stop["stop_name"],
                    "stop_lat":  stop["stop_lat"],
                    "stop_lon":  stop["stop_lon"],
                },
            }

    return {
        "success":      False,
        "error_type":   "not_found",
        "error_detail": f"No stop found with stop_id '{stop_id}'.",
    }


def get_stops_nearby(
    latitude: float,
    longitude: float,
    radius_km: float = 2.0,
    limit: int = 10,
    *,
    _stops_data: Optional[List[Dict[str, Any]]] = None,
) -> Dict[str, Any]:
    """
    Find stops within *radius_km* kilometres of a given coordinate,
    ordered by ascending distance.

    Parameters
    ----------
    latitude : float
        WGS-84 latitude of the reference point (−90 to +90).
    longitude : float
        WGS-84 longitude of the reference point (−180 to +180).
    radius_km : float, default 2.0
        Search radius in kilometres.  Clamped to (0, 50].
    limit : int, default 10
        Maximum results to return.  Clamped to [1, 200].
    _stops_data : list, optional
        Inject synthetic stop data (for tests).

    Returns
    -------
    dict::

        On success:
        {
            "success":   True,
            "latitude":  float,
            "longitude": float,
            "radius_km": float,
            "results": [
                {
                    "stop_id":      str,
                    "stop_code":    str,
                    "stop_name":    str,
                    "stop_lat":     float | None,
                    "stop_lon":     float | None,
                    "distance_km":  float,
                },
                ...
            ],
            "total":     int,
            "data_note": str
        }

        On error:
        {
            "success":      False,
            "error_type":   "validation" | "data_unavailable",
            "error_detail": str
        }

    Notes
    -----
    Stops with missing or unparseable coordinates are silently excluded.
    """
    # --- Validate coordinates ---
    try:
        latitude  = float(latitude)
        longitude = float(longitude)
    except (TypeError, ValueError):
        return {
            "success":      False,
            "error_type":   "validation",
            "error_detail": "latitude and longitude must be numeric.",
        }

    if not math.isfinite(latitude) or not (-90.0 <= latitude <= 90.0):
        return {
            "success":      False,
            "error_type":   "validation",
            "error_detail": (
                f"latitude must be between -90 and 90, got {latitude}."
            ),
        }

    if not math.isfinite(longitude) or not (-180.0 <= longitude <= 180.0):
        return {
            "success":      False,
            "error_type":   "validation",
            "error_detail": (
                f"longitude must be between -180 and 180, got {longitude}."
            ),
        }

    # --- Clamp radius and limit ---
    try:
        radius_km = float(radius_km)
        if not math.isfinite(radius_km) or radius_km <= 0:
            radius_km = 2.0
        else:
            radius_km = min(radius_km, 50.0)
    except (TypeError, ValueError):
        radius_km = 2.0

    try:
        limit = max(1, min(int(limit), 200))
    except (TypeError, ValueError):
        limit = 10

    # --- Load stop data ---
    try:
        stops = _get_stops(_stops_data)
    except (FileNotFoundError, ValueError) as exc:
        return {
            "success":      False,
            "error_type":   "data_unavailable",
            "error_detail": str(exc),
        }

    # --- Compute distances, filter, sort ---
    candidates: List[Dict[str, Any]] = []

    for stop in stops:
        slat = stop["stop_lat"]
        slon = stop["stop_lon"]
        if slat is None or slon is None:
            continue  # skip stops with missing coordinates

        dist = _haversine_km(latitude, longitude, slat, slon)
        if dist <= radius_km:
            candidates.append({
                "stop_id":     stop["stop_id"],
                "stop_code":   stop["stop_code"],
                "stop_name":   stop["stop_name"],
                "stop_lat":    slat,
                "stop_lon":    slon,
                "distance_km": round(dist, 4),
            })

    candidates.sort(key=lambda s: s["distance_km"])
    results = candidates[:limit]

    return {
        "success":   True,
        "latitude":  latitude,
        "longitude": longitude,
        "radius_km": radius_km,
        "results":   results,
        "total":     len(results),
        "data_note": (
            "Results are from the static GTFS schedule. "
            "Distances are straight-line (Haversine) approximations."
        ),
    }
