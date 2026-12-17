"""
WaitWise AI – Weather Service
==============================
Retrieves current weather conditions for Delhi from the Open-Meteo API
(https://open-meteo.com) and classifies environmental risk for commuters.

Key design decisions
--------------------
* Uses only Python's standard-library ``urllib`` — no additional packages.
* Open-Meteo is free and requires no API key.
* Risk classification is an *environmental indicator only*.  It does NOT
  predict bus delays, departure times, or journey reliability.
* No synthetic/fake data is generated when the API is unavailable.

Usage
-----
    from weather_service import get_current_weather

    result = get_current_weather()
    print(result["risk_level"])          # "low" / "moderate" / "high"
    print(result["weather"]["temperature_c"])
"""

import json
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional


# --------------------------------------------------
# DELHI COORDINATES
# --------------------------------------------------

DELHI_LATITUDE  = 28.6139
DELHI_LONGITUDE = 77.2090
DELHI_TIMEZONE  = "Asia/Kolkata"


# --------------------------------------------------
# OPEN-METEO API CONFIGURATION
# --------------------------------------------------

_BASE_URL = "https://api.open-meteo.com/v1/forecast"

# Hourly variables requested from the API.
# Open-Meteo does not expose visibility at the "current" level, so we
# request it as hourly and read the most-recent completed hour.
_HOURLY_VARS = [
    "visibility",
    "temperature_2m",
    "relative_humidity_2m",
    "dew_point_2m",
    "wind_speed_10m",
    "precipitation",
    "weather_code",
]

# Request timeout in seconds.
_TIMEOUT_SECONDS = 10


# --------------------------------------------------
# RISK CLASSIFICATION THRESHOLDS
# --------------------------------------------------
# All thresholds are documented per dimension.
# A result is HIGH if *any* HIGH-level condition is met.
# A result is MODERATE if *any* MODERATE-level condition is met (and no
# HIGH condition triggered).
# Otherwise the risk level is LOW.

# Visibility thresholds (metres).
# WMO defines fog as visibility < 1 000 m; dense fog < 200 m.
# Delhi winters frequently produce visibility < 500 m in December–January.
_VIS_HIGH_M     = 500      # < 500 m  → HIGH   (dense/thick fog)
_VIS_MODERATE_M = 1_500    # < 1 500 m → MODERATE (shallow fog / mist)

# Wind speed thresholds (km/h).
# > 40 km/h causes dust / disruption on open bus stops.
_WIND_HIGH_KMPH     = 40
_WIND_MODERATE_KMPH = 20

# Precipitation thresholds (mm in the current hour).
# > 5 mm/h is classified as heavy rain by the Indian Meteorological Dept.
_PRECIP_HIGH_MM     = 5.0
_PRECIP_MODERATE_MM = 1.0

# WMO weather-code groups that map directly to High risk regardless of
# other values.  Codes ≥ 95 are thunderstorm categories.
# Codes 45, 48 are fog / depositing rime fog.
_HIGH_RISK_WMO_CODES = {45, 48, 51, 53, 55, 56, 57, 61, 63, 65,
                         66, 67, 71, 73, 75, 77, 80, 81, 82,
                         85, 86, 95, 96, 99}
_MODERATE_RISK_WMO_CODES = {1, 2, 3}  # partly/mostly cloudy; overcast

# Human-readable descriptions for WMO weather codes.
# Source: https://open-meteo.com/en/docs (WMO Weather interpretation codes)
_WMO_DESCRIPTIONS: Dict[int, str] = {
    0:  "Clear sky",
    1:  "Mainly clear",
    2:  "Partly cloudy",
    3:  "Overcast",
    45: "Foggy",
    48: "Depositing rime fog",
    51: "Light drizzle",
    53: "Moderate drizzle",
    55: "Dense drizzle",
    56: "Light freezing drizzle",
    57: "Heavy freezing drizzle",
    61: "Slight rain",
    63: "Moderate rain",
    65: "Heavy rain",
    66: "Light freezing rain",
    67: "Heavy freezing rain",
    71: "Slight snowfall",
    73: "Moderate snowfall",
    75: "Heavy snowfall",
    77: "Snow grains",
    80: "Slight rain showers",
    81: "Moderate rain showers",
    82: "Violent rain showers",
    85: "Slight snow showers",
    86: "Heavy snow showers",
    95: "Thunderstorm",
    96: "Thunderstorm with slight hail",
    99: "Thunderstorm with heavy hail",
}


# --------------------------------------------------
# INTERNAL HELPERS
# --------------------------------------------------

def _build_api_url() -> str:
    """Construct the Open-Meteo forecast URL for Delhi."""
    params = {
        "latitude":  DELHI_LATITUDE,
        "longitude": DELHI_LONGITUDE,
        "hourly":    ",".join(_HOURLY_VARS),
        "timezone":  DELHI_TIMEZONE,
        "forecast_days": 1,
    }
    return f"{_BASE_URL}?{urllib.parse.urlencode(params)}"


def _fetch_raw(url: str) -> Dict[str, Any]:
    """
    Fetch *url* with a fixed timeout and return the parsed JSON body.

    Raises
    ------
    ConnectionError
        When the host is unreachable or the network is down.
    TimeoutError
        When the server does not respond within ``_TIMEOUT_SECONDS``.
    ValueError
        When the HTTP response is not valid JSON, or the status code
        indicates an API error.
    """
    try:
        with urllib.request.urlopen(url, timeout=_TIMEOUT_SECONDS) as resp:
            raw_bytes = resp.read()
    except urllib.error.URLError as exc:
        reason = str(exc.reason) if hasattr(exc, "reason") else str(exc)
        if "timed out" in reason.lower() or "timeout" in reason.lower():
            raise TimeoutError(
                f"Open-Meteo API did not respond within {_TIMEOUT_SECONDS}s."
            ) from exc
        raise ConnectionError(
            f"Cannot reach Open-Meteo API: {reason}"
        ) from exc
    except TimeoutError:
        raise TimeoutError(
            f"Open-Meteo API did not respond within {_TIMEOUT_SECONDS}s."
        )

    try:
        data = json.loads(raw_bytes.decode("utf-8"))
    except (json.JSONDecodeError, UnicodeDecodeError) as exc:
        raise ValueError(
            f"Open-Meteo returned non-JSON content: {exc}"
        ) from exc

    if not isinstance(data, dict):
        raise ValueError(
            f"Unexpected API response type: {type(data).__name__}"
        )

    # Open-Meteo returns {"reason": "..."} with HTTP 400 on bad parameters.
    if "reason" in data and "hourly" not in data:
        raise ValueError(
            f"Open-Meteo API error: {data.get('reason', 'unknown')}"
        )

    return data


def _extract_latest_hour(data: Dict[str, Any]) -> Dict[str, Optional[float]]:
    """
    Extract the most-recent completed-hour values from the hourly block.

    Open-Meteo returns a full day of hourly data.  We pick the entry
    whose timestamp is closest to (and not after) the current local time.

    Returns a dict mapping each variable name to its value (or None if
    missing / unavailable).
    """
    hourly = data.get("hourly", {})
    times: List[str] = hourly.get("time", [])

    if not times:
        # Return all None if the hourly block is absent.
        return {var: None for var in _HOURLY_VARS}

    now_str = datetime.now().strftime("%Y-%m-%dT%H:00")

    # Find the latest time entry that is <= now.
    target_index: int = 0
    for i, t in enumerate(times):
        if t <= now_str:
            target_index = i

    result: Dict[str, Optional[float]] = {}
    for var in _HOURLY_VARS:
        values = hourly.get(var, [])
        if not values or target_index >= len(values):
            result[var] = None
            continue
        raw = values[target_index]
        result[var] = None if raw is None else float(raw)

    return result


def _classify_risk(
    values: Dict[str, Optional[float]]
) -> tuple[str, List[str]]:
    """
    Classify environmental risk as "low", "moderate", or "high".

    Parameters
    ----------
    values : dict
        Mapping of weather variable names to their current values (floats
        or None when unavailable).

    Returns
    -------
    risk_level : str
        "low" | "moderate" | "high"
    reasons : list[str]
        Human-readable explanations for each condition that contributed to
        the risk level.  Empty list when risk is "low".
    """
    high_reasons: List[str] = []
    moderate_reasons: List[str] = []

    vis = values.get("visibility")
    wind = values.get("wind_speed_10m")
    precip = values.get("precipitation")
    wcode_raw = values.get("weather_code")
    wcode = int(wcode_raw) if wcode_raw is not None else None

    # --- Visibility ---
    if vis is not None:
        if vis < _VIS_HIGH_M:
            high_reasons.append(
                f"Very low visibility ({vis:.0f} m < {_VIS_HIGH_M} m) — "
                "dense fog or smog likely."
            )
        elif vis < _VIS_MODERATE_M:
            moderate_reasons.append(
                f"Reduced visibility ({vis:.0f} m < {_VIS_MODERATE_M} m) — "
                "mist or shallow fog present."
            )

    # --- WMO weather code ---
    if wcode is not None:
        if wcode in _HIGH_RISK_WMO_CODES:
            desc = _WMO_DESCRIPTIONS.get(wcode, f"WMO code {wcode}")
            high_reasons.append(
                f"Adverse weather condition: {desc} (WMO code {wcode})."
            )
        elif wcode in _MODERATE_RISK_WMO_CODES:
            desc = _WMO_DESCRIPTIONS.get(wcode, f"WMO code {wcode}")
            moderate_reasons.append(
                f"Weather condition: {desc} (WMO code {wcode})."
            )

    # --- Precipitation ---
    if precip is not None:
        if precip >= _PRECIP_HIGH_MM:
            high_reasons.append(
                f"Heavy precipitation ({precip:.1f} mm/h ≥ {_PRECIP_HIGH_MM} mm/h)."
            )
        elif precip >= _PRECIP_MODERATE_MM:
            moderate_reasons.append(
                f"Light-to-moderate precipitation ({precip:.1f} mm/h)."
            )

    # --- Wind speed ---
    if wind is not None:
        if wind >= _WIND_HIGH_KMPH:
            high_reasons.append(
                f"Strong winds ({wind:.1f} km/h ≥ {_WIND_HIGH_KMPH} km/h)."
            )
        elif wind >= _WIND_MODERATE_KMPH:
            moderate_reasons.append(
                f"Moderate winds ({wind:.1f} km/h ≥ {_WIND_MODERATE_KMPH} km/h)."
            )

    if high_reasons:
        return "high", high_reasons
    if moderate_reasons:
        return "moderate", moderate_reasons
    return "low", []


def _unavailable_fields(values: Dict[str, Optional[float]]) -> List[str]:
    """Return a list of variable names whose values are None."""
    return [k for k, v in values.items() if v is None]


# --------------------------------------------------
# PUBLIC API
# --------------------------------------------------

def get_current_weather() -> Dict[str, Any]:
    """
    Retrieve current weather conditions for Delhi and classify risk.

    Calls the Open-Meteo hourly forecast API and reads the latest
    completed-hour entry for Delhi (28.6139°N, 77.2090°E).

    Returns
    -------
    dict with the following structure::

        {
            "success": True,
            "observation_time": "2026-12-17T09:00:00+05:30",
            "fetch_time_utc": "2026-12-17T03:30:00Z",
            "data_source": "Open-Meteo (https://open-meteo.com)",
            "location": {
                "latitude": 28.6139,
                "longitude": 77.2090,
                "timezone": "Asia/Kolkata"
            },
            "weather": {
                "temperature_c":        23.5,     # °C, 2 m above ground
                "relative_humidity_pct": 72.0,    # %
                "dew_point_c":          18.1,     # °C
                "visibility_m":         4000.0,   # metres
                "wind_speed_kmph":      12.5,     # km/h, 10 m above ground
                "precipitation_mm":     0.0,      # mm in the current hour
                "weather_code":         2,        # WMO code (int)
                "weather_description":  "Partly cloudy"
            },
            "units": {
                "temperature_c":        "°C",
                "relative_humidity_pct":"%",
                "dew_point_c":          "°C",
                "visibility_m":         "metres",
                "wind_speed_kmph":      "km/h",
                "precipitation_mm":     "mm/h",
                "weather_code":         "WMO code"
            },
            "risk_level":  "low",          # "low" | "moderate" | "high"
            "risk_reasons": [],            # list[str], empty when risk is low
            "unavailable_fields": [],      # list[str] of fields that returned None
            "risk_disclaimer": (
                "Risk level reflects environmental conditions only. "
                "It does not indicate bus delays or service disruptions."
            )
        }

    On failure the dict has ``"success": False``::

        {
            "success": False,
            "error_type":  "timeout" | "connection" | "invalid_response" | "unknown",
            "error_detail": "<human-readable message>",
            "fetch_time_utc": "...",
            "data_source": "Open-Meteo (https://open-meteo.com)"
        }

    Notes
    -----
    * No synthetic data is generated when the API is unavailable.
    * All times are in ISO-8601 format.
    * ``observation_time`` is derived from the hourly timestamp in the
      API response and expressed in IST (UTC+05:30).
    * ``fetch_time_utc`` is the wall-clock time at which this function
      ran, in UTC.
    """
    fetch_time_utc = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    data_source = "Open-Meteo (https://open-meteo.com)"

    url = _build_api_url()

    # --- Fetch ---
    try:
        raw = _fetch_raw(url)
    except TimeoutError as exc:
        return {
            "success": False,
            "error_type": "timeout",
            "error_detail": str(exc),
            "fetch_time_utc": fetch_time_utc,
            "data_source": data_source,
        }
    except ConnectionError as exc:
        return {
            "success": False,
            "error_type": "connection",
            "error_detail": str(exc),
            "fetch_time_utc": fetch_time_utc,
            "data_source": data_source,
        }
    except ValueError as exc:
        return {
            "success": False,
            "error_type": "invalid_response",
            "error_detail": str(exc),
            "fetch_time_utc": fetch_time_utc,
            "data_source": data_source,
        }
    except Exception as exc:  # pragma: no cover – defensive catch-all
        return {
            "success": False,
            "error_type": "unknown",
            "error_detail": str(exc),
            "fetch_time_utc": fetch_time_utc,
            "data_source": data_source,
        }

    # --- Extract latest hour ---
    try:
        values = _extract_latest_hour(raw)
    except Exception as exc:
        return {
            "success": False,
            "error_type": "invalid_response",
            "error_detail": f"Could not parse hourly data: {exc}",
            "fetch_time_utc": fetch_time_utc,
            "data_source": data_source,
        }

    # --- Determine observation timestamp from API data ---
    hourly_times: List[str] = raw.get("hourly", {}).get("time", [])
    now_str = datetime.now().strftime("%Y-%m-%dT%H:00")
    obs_index = 0
    for i, t in enumerate(hourly_times):
        if t <= now_str:
            obs_index = i

    if hourly_times:
        # Open-Meteo returns times in the requested timezone; append IST offset.
        obs_time_raw = hourly_times[obs_index]
        observation_time = f"{obs_time_raw}:00+05:30"
    else:
        observation_time = None

    # --- Risk classification ---
    risk_level, risk_reasons = _classify_risk(values)

    # --- Weather code description ---
    wcode_raw = values.get("weather_code")
    wcode = int(wcode_raw) if wcode_raw is not None else None
    weather_desc = _WMO_DESCRIPTIONS.get(wcode, None) if wcode is not None else None

    # --- Unavailable fields ---
    unavailable = _unavailable_fields(values)

    return {
        "success": True,
        "observation_time": observation_time,
        "fetch_time_utc": fetch_time_utc,
        "data_source": data_source,
        "location": {
            "latitude":  DELHI_LATITUDE,
            "longitude": DELHI_LONGITUDE,
            "timezone":  DELHI_TIMEZONE,
        },
        "weather": {
            "temperature_c":         values.get("temperature_2m"),
            "relative_humidity_pct": values.get("relative_humidity_2m"),
            "dew_point_c":           values.get("dew_point_2m"),
            "visibility_m":          values.get("visibility"),
            "wind_speed_kmph":       values.get("wind_speed_10m"),
            "precipitation_mm":      values.get("precipitation"),
            "weather_code":          wcode,
            "weather_description":   weather_desc,
        },
        "units": {
            "temperature_c":         "°C",
            "relative_humidity_pct": "%",
            "dew_point_c":           "°C",
            "visibility_m":          "metres",
            "wind_speed_kmph":       "km/h",
            "precipitation_mm":      "mm/h",
            "weather_code":          "WMO code",
        },
        "risk_level":    risk_level,
        "risk_reasons":  risk_reasons,
        "unavailable_fields": unavailable,
        "risk_disclaimer": (
            "Risk level reflects environmental conditions only. "
            "It does not indicate bus delays or service disruptions."
        ),
    }


# --------------------------------------------------
# CLI ENTRY POINT
# --------------------------------------------------

if __name__ == "__main__":
    import sys

    result = get_current_weather()

    if not result["success"]:
        print(f"[ERROR] {result['error_type'].upper()}: {result['error_detail']}")
        sys.exit(1)

    w = result["weather"]
    print(f"\nWaitWise AI — Delhi Weather")
    print(f"Observation time : {result['observation_time']}")
    print(f"Fetched at (UTC) : {result['fetch_time_utc']}")
    print(f"Source           : {result['data_source']}")
    print()
    print(f"Temperature      : {w['temperature_c']} °C")
    print(f"Relative humidity: {w['relative_humidity_pct']} %")
    print(f"Dew point        : {w['dew_point_c']} °C")
    print(f"Visibility       : {w['visibility_m']} m")
    print(f"Wind speed       : {w['wind_speed_kmph']} km/h")
    print(f"Precipitation    : {w['precipitation_mm']} mm/h")
    print(f"Condition        : {w['weather_description']} (WMO {w['weather_code']})")
    print()
    print(f"Risk level       : {result['risk_level'].upper()}")
    if result["risk_reasons"]:
        for r in result["risk_reasons"]:
            print(f"  • {r}")
    if result["unavailable_fields"]:
        print(f"Unavailable      : {', '.join(result['unavailable_fields'])}")
    print(f"\nNote: {result['risk_disclaimer']}")
