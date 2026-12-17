"""
WaitWise AI – FastAPI backend
=============================
Exposes scheduled GTFS journey search and ETA enrichment via HTTP.

Endpoints
---------
GET  /health
GET  /stops/search
POST /journeys/search
POST /decision/evaluate
POST /reports
GET  /reports
GET  /reports/{report_id}/trust-score

Important
---------
All journey times are scheduled estimates derived from static GTFS data.
They do not reflect live bus positions, actual delays, or real-time
traffic conditions.

CORS
----
Allowed origins are read from the CORS_ALLOWED_ORIGINS environment
variable (comma-separated).  When the variable is absent the default
is "http://localhost:5173" (Vite dev server).

Example — single origin:
    CORS_ALLOWED_ORIGINS=http://localhost:5173

Example — multiple origins:
    CORS_ALLOWED_ORIGINS=http://localhost:5173,https://waitwise.example.com
"""

import os
from datetime import datetime
from typing import Annotated, Optional

from fastapi import FastAPI, HTTPException, Query
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel, field_validator

from journey_service import search_journeys
from eta_service import enrich_with_eta
from weather_service import get_current_weather
from decision_engine import decide_wait_or_switch
from stop_service import search_stops, get_stops_nearby
from community_service import (
    submit_report,
    get_active_reports,
    get_report_by_id,
    VALID_CATEGORIES,
    DEFAULT_EXPIRY_MINUTES,
    MAX_EXPIRY_MINUTES,
)
from trust_score import calculate_trust_score


# --------------------------------------------------
# APP INSTANCE
# --------------------------------------------------

app = FastAPI(
    title="WaitWise AI",
    description=(
        "Delhi winter-commute decision assistant. "
        "Journey times are scheduled GTFS estimates, "
        "not live bus predictions."
    ),
    version="0.1.0",
)


# --------------------------------------------------
# CORS
# --------------------------------------------------
# Read allowed origins from the environment.  The default covers the
# standard Vite development server so local development works without
# any configuration.
#
# Production deployment: set CORS_ALLOWED_ORIGINS to your actual
# frontend origin(s) before starting the server.
#
# credentials=False — the API is stateless and anonymous; no cookies or
# Authorization headers are sent.  Using allow_credentials=False means
# wildcard origins are safe, but we keep explicit origins anyway so that
# the configuration is production-appropriate by default.

_raw_origins = os.environ.get(
    "CORS_ALLOWED_ORIGINS",
    "http://localhost:5173",
)
CORS_ALLOWED_ORIGINS: list[str] = [
    o.strip() for o in _raw_origins.split(",") if o.strip()
]

app.add_middleware(
    CORSMiddleware,
    allow_origins=CORS_ALLOWED_ORIGINS,
    allow_credentials=False,
    allow_methods=["GET", "POST", "OPTIONS"],
    allow_headers=["Content-Type", "Accept"],
)


# --------------------------------------------------
# REQUEST / RESPONSE MODELS
# --------------------------------------------------

class JourneySearchRequest(BaseModel):
    """
    Body for POST /journeys/search.

    Fields
    ------
    origin_id : str
        GTFS stop_id of the boarding stop.
    destination_id : str
        GTFS stop_id of the alighting stop.
    current_datetime : str, optional
        ISO-8601 datetime string used as the reference time
        (e.g. "2026-12-17T09:00:00").  Defaults to server time
        when omitted.  Useful for reproducible testing.
    max_results : int, optional
        Maximum journey options to return (1–50, default 10).
    """

    origin_id: str
    destination_id: str
    current_datetime: Optional[str] = None
    max_results: int = 10

    @field_validator("origin_id", "destination_id")
    @classmethod
    def must_not_be_blank(cls, value: str) -> str:
        value = value.strip()
        if not value:
            raise ValueError("Stop ID must not be blank.")
        return value

    @field_validator("max_results")
    @classmethod
    def clamp_max_results(cls, value: int) -> int:
        if value < 1 or value > 50:
            raise ValueError("max_results must be between 1 and 50.")
        return value


class JourneyOption(BaseModel):
    """
    One enriched journey option returned by the search endpoint.
    All datetime fields are ISO-8601 strings.
    """

    # --- from journey_service ---
    journey_type: str
    origin_stop_id: str
    destination_stop_id: str
    departure_datetime: str
    arrival_datetime: str
    journey_minutes: float
    route_details: str
    transfer_stop: Optional[str]
    transfer_wait_minutes: float
    first_trip_id: str
    second_trip_id: Optional[str]

    # --- added by eta_service ---
    eta_reference_time: str
    mins_to_departure: Optional[float]
    mins_to_arrival: Optional[float]
    departure_passed: bool
    arrival_passed: bool
    is_feasible: bool
    scheduled_status: str


class JourneySearchResponse(BaseModel):
    """
    Response body for POST /journeys/search.
    """

    origin_id: str
    destination_id: str
    reference_time: str
    journey_count: int
    data_note: str
    journeys: list[JourneyOption]


# --------------------------------------------------
# DATETIME HELPERS
# --------------------------------------------------

_ISO_FORMATS = [
    "%Y-%m-%dT%H:%M:%S",
    "%Y-%m-%dT%H:%M",
    "%Y-%m-%d %H:%M:%S",
    "%Y-%m-%d %H:%M",
]

def _parse_datetime(value: str) -> datetime:
    """
    Parse an ISO-8601-ish datetime string into a naive Python datetime.
    Raises ValueError with a human-readable message on failure.
    """
    for fmt in _ISO_FORMATS:
        try:
            return datetime.strptime(value, fmt)
        except ValueError:
            continue
    raise ValueError(
        f"Cannot parse '{value}' as a datetime. "
        "Use ISO-8601 format, e.g. '2026-12-17T09:00:00'."
    )


def _fmt(dt: object) -> str:
    """Format a datetime to an ISO-8601 string; return str() as fallback."""
    if isinstance(dt, datetime):
        return dt.strftime("%Y-%m-%dT%H:%M:%S")
    try:
        import pandas as pd
        if isinstance(dt, pd.Timestamp):
            return dt.to_pydatetime().strftime("%Y-%m-%dT%H:%M:%S")
    except Exception:
        pass
    return str(dt)


def _safe_float(value) -> Optional[float]:
    """Return a plain Python float, or None for missing/NaN values."""
    if value is None:
        return None
    try:
        import math
        f = float(value)
        return None if math.isnan(f) else round(f, 2)
    except (TypeError, ValueError):
        return None


def _safe_bool(value) -> bool:
    """Convert numpy bool_ or plain bool to a Python bool."""
    try:
        return bool(value)
    except Exception:
        return False


def _safe_str(value) -> Optional[str]:
    """Return a str or None; avoids serialising float('nan') as a string."""
    if value is None:
        return None
    try:
        import math
        import pandas as pd
        if isinstance(value, float) and math.isnan(value):
            return None
        if pd.isna(value):
            return None
    except Exception:
        pass
    return str(value)


# --------------------------------------------------
# HEALTH ENDPOINT
# --------------------------------------------------

@app.get("/health", summary="Service health check")
def health():
    """
    Returns a simple status response confirming the service is running.
    Does not load GTFS data.
    """
    return {
        "status": "ok",
        "service": "WaitWise AI",
        "version": "0.1.0",
        "note": (
            "Journey times are scheduled GTFS estimates, "
            "not live bus predictions."
        ),
    }


# --------------------------------------------------
# JOURNEY SEARCH ENDPOINT
# --------------------------------------------------

@app.post(
    "/journeys/search",
    response_model=JourneySearchResponse,
    summary="Search direct and one-transfer journeys",
)
def journeys_search(request: JourneySearchRequest):
    """
    Search for scheduled journeys between two Delhi GTFS stops.

    - Searches both direct and one-transfer journeys.
    - Results are ordered by earliest departure, then arrival, then
      shortest duration, then shortest transfer wait.
    - Each journey is enriched with scheduled countdown information
      (minutes to departure/arrival, feasibility, status).

    **Data note**: All times are from the static GTFS schedule.
    They are not live bus predictions and do not reflect actual delays.
    """

    # --- parse optional reference datetime ---
    if request.current_datetime:
        try:
            ref_time = _parse_datetime(request.current_datetime)
        except ValueError as exc:
            raise HTTPException(status_code=422, detail=str(exc))
    else:
        ref_time = datetime.now()

    # --- call existing journey service ---
    try:
        raw_results = search_journeys(
            origin_id=request.origin_id,
            destination_id=request.destination_id,
            current_datetime=ref_time,
            max_results=request.max_results,
        )
    except ValueError as exc:
        # search_journeys raises ValueError for invalid stop IDs
        # and identical origin/destination.
        raise HTTPException(status_code=422, detail=str(exc))
    except FileNotFoundError as exc:
        raise HTTPException(
            status_code=503,
            detail=f"GTFS data unavailable: {exc}",
        )
    except Exception as exc:
        # Unexpected errors must not expose internal tracebacks.
        raise HTTPException(
            status_code=500,
            detail="An unexpected error occurred during journey search.",
        )

    # --- enrich with ETA ---
    try:
        enriched = enrich_with_eta(raw_results, current_datetime=ref_time)
    except Exception:
        raise HTTPException(
            status_code=500,
            detail="An unexpected error occurred during ETA enrichment.",
        )

    # --- serialise rows -----------------------------------------------
    # datetime objects and numpy scalar types are not JSON-serialisable
    # by default; convert every value explicitly.

    journey_options: list[JourneyOption] = []

    for _, row in enriched.iterrows():
        journey_options.append(
            JourneyOption(
                journey_type=str(row["journey_type"]),
                origin_stop_id=str(row["origin_stop_id"]),
                destination_stop_id=str(row["destination_stop_id"]),
                departure_datetime=_fmt(row["departure_datetime"]),
                arrival_datetime=_fmt(row["arrival_datetime"]),
                journey_minutes=_safe_float(row["journey_minutes"]),
                route_details=str(row["route_details"]),
                transfer_stop=_safe_str(row["transfer_stop"]),
                transfer_wait_minutes=_safe_float(row["transfer_wait_minutes"]),
                first_trip_id=str(row["first_trip_id"]),
                second_trip_id=_safe_str(row["second_trip_id"]),
                eta_reference_time=_fmt(row["eta_reference_time"]),
                mins_to_departure=_safe_float(row["mins_to_departure"]),
                mins_to_arrival=_safe_float(row["mins_to_arrival"]),
                departure_passed=_safe_bool(row["departure_passed"]),
                arrival_passed=_safe_bool(row["arrival_passed"]),
                is_feasible=_safe_bool(row["is_feasible"]),
                scheduled_status=str(row["scheduled_status"]),
            )
        )

    return JourneySearchResponse(
        origin_id=request.origin_id,
        destination_id=request.destination_id,
        reference_time=_fmt(ref_time),
        journey_count=len(journey_options),
        data_note=(
            "All times are scheduled GTFS estimates. "
            "They do not reflect live bus positions or actual delays."
        ),
        journeys=journey_options,
    )


# --------------------------------------------------
# DECISION EVALUATE — REQUEST / RESPONSE MODELS
# --------------------------------------------------

class DecisionRequest(BaseModel):
    """Body for POST /decision/evaluate."""

    origin_id: str
    destination_id: str
    selected_index: int = 0
    current_datetime: Optional[str] = None
    max_wait_mins: Optional[float] = None

    @field_validator("origin_id", "destination_id")
    @classmethod
    def _must_not_be_blank(cls, value: str) -> str:
        value = value.strip()
        if not value:
            raise ValueError("Stop ID must not be blank.")
        return value

    @field_validator("selected_index")
    @classmethod
    def _non_negative_index(cls, value: int) -> int:
        if value < 0:
            raise ValueError("selected_index must be a non-negative integer.")
        return value


class DecisionResponse(BaseModel):
    """Response body for POST /decision/evaluate."""

    action: str                        # WAIT | SWITCH | INSUFFICIENT_DATA
    selected_journey: Optional[dict]
    best_alternative: Optional[dict]
    reasons: list[str]
    uncertainty_note: Optional[str]
    weather_context: dict
    thresholds_used: dict
    data_limitations: list[str]
    # Active community reports for the origin stop (unverified observations).
    community_reports: list[dict] = []
    # Carry-through metadata
    origin_id: str
    destination_id: str
    selected_index: int
    reference_time: str
    journey_count: int


# --------------------------------------------------
# DECISION EVALUATE ENDPOINT
# --------------------------------------------------

@app.post(
    "/decision/evaluate",
    response_model=DecisionResponse,
    summary="Evaluate WAIT or SWITCH for a selected journey",
)
def decision_evaluate(request: DecisionRequest):
    """
    Given two stops and the commuter's chosen journey index, return a
    WAIT / SWITCH / INSUFFICIENT_DATA recommendation.

    Steps performed internally:
    1. Search journeys via the GTFS journey service.
    2. Enrich with scheduled ETA countdowns.
    3. Retrieve current Delhi weather (failure is handled gracefully).
    4. Run the decision engine and return structured output.

    **Data note**: All journey times are scheduled GTFS estimates.
    No live vehicle positions or real-time delay data are used.
    Weather risk is an environmental indicator only; it does not prove
    a bus is delayed.
    """

    # --- parse optional reference datetime ---
    if request.current_datetime:
        try:
            ref_time = _parse_datetime(request.current_datetime)
        except ValueError as exc:
            raise HTTPException(status_code=422, detail=str(exc))
    else:
        ref_time = datetime.now()

    # --- journey search ---
    try:
        raw_results = search_journeys(
            origin_id=request.origin_id,
            destination_id=request.destination_id,
            current_datetime=ref_time,
        )
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc))
    except FileNotFoundError as exc:
        raise HTTPException(
            status_code=503,
            detail=f"GTFS data unavailable: {exc}",
        )
    except Exception:
        raise HTTPException(
            status_code=500,
            detail="An unexpected error occurred during journey search.",
        )

    # --- ETA enrichment ---
    try:
        enriched = enrich_with_eta(raw_results, current_datetime=ref_time)
    except Exception:
        raise HTTPException(
            status_code=500,
            detail="An unexpected error occurred during ETA enrichment.",
        )

    # --- weather (failure is non-fatal; engine handles missing weather) ---
    try:
        weather = get_current_weather()
    except Exception:
        weather = {
            "success": False,
            "error_type": "unknown",
            "error_detail": "Weather retrieval failed unexpectedly.",
        }

    # --- community reports for origin stop (failure is non-fatal) ---
    try:
        cr_result = get_active_reports(stop_id=request.origin_id)
        community_reports = (
            cr_result.get("reports", [])
            if cr_result.get("success")
            else []
        )
    except Exception:
        community_reports = []

    # --- decision engine ---
    engine_kwargs = {
        "enriched_journeys": enriched,
        "selected_index":    request.selected_index,
        "weather":           weather,
    }
    if request.max_wait_mins is not None:
        engine_kwargs["max_wait_mins"] = request.max_wait_mins

    try:
        decision = decide_wait_or_switch(**engine_kwargs)
    except Exception:
        raise HTTPException(
            status_code=500,
            detail="An unexpected error occurred in the decision engine.",
        )

    return DecisionResponse(
        action            = decision["action"],
        selected_journey  = decision["selected_journey"],
        best_alternative  = decision["best_alternative"],
        reasons           = decision["reasons"],
        uncertainty_note  = decision.get("uncertainty_note"),
        weather_context   = decision["weather_context"],
        thresholds_used   = decision["thresholds_used"],
        data_limitations  = decision["data_limitations"],
        community_reports = community_reports,
        origin_id         = request.origin_id,
        destination_id    = request.destination_id,
        selected_index    = request.selected_index,
        reference_time    = _fmt(ref_time),
        journey_count     = len(enriched),
    )


# --------------------------------------------------
# STOP SEARCH ENDPOINT
# --------------------------------------------------

@app.get("/stops/search", summary="Search GTFS stops by name")
def stops_search(
    q: Annotated[str, Query(min_length=1, description="Stop name substring to search for.")],
    limit: Annotated[int, Query(ge=1, le=200, description="Maximum results (1–200).")] = 10,
):
    """
    Search Delhi GTFS stops by name using case-insensitive partial matching.

    Parameters
    ----------
    q : str
        Substring to search for in stop names.  Must not be blank (min 1 character).
    limit : int, default 10
        Maximum results to return (1–200).

    Returns a list of matching stops with stop_id, stop_name, and
    coordinates where available.

    **Data note**: Results are from the static GTFS schedule.
    """
    result = search_stops(q, limit=limit)

    if not result["success"]:
        error_type   = result.get("error_type",   "error")
        error_detail = result.get("error_detail", "Unknown error.")

        if error_type == "validation":
            raise HTTPException(status_code=422, detail=error_detail)

        # data_unavailable or any other failure
        raise HTTPException(status_code=503, detail=error_detail)

    return {
        "query":     result["query"],
        "total":     result["total"],
        "stops":     result["results"],
        "data_note": result["data_note"],
    }


# --------------------------------------------------
# NEARBY STOPS ENDPOINT
# --------------------------------------------------

@app.get("/stops/nearby", summary="Find GTFS stops near a coordinate")
def stops_nearby(
    latitude:  Annotated[float, Query(ge=-90.0,   le=90.0,  description="WGS-84 latitude (−90 to +90).")],
    longitude: Annotated[float, Query(ge=-180.0,  le=180.0, description="WGS-84 longitude (−180 to +180).")],
    radius_km: Annotated[float, Query(gt=0.0,     le=50.0,  description="Search radius in km (0 < r ≤ 50).")] = 2.0,
    limit:     Annotated[int,   Query(ge=1,        le=200,   description="Maximum stops to return (1–200).")] = 10,
):
    """
    Return GTFS stops within *radius_km* kilometres of the given
    coordinate, ordered by ascending Haversine distance.

    Parameters
    ----------
    latitude : float
        WGS-84 latitude (−90 to +90).  Required.
    longitude : float
        WGS-84 longitude (−180 to +180).  Required.
    radius_km : float, default 2.0
        Search radius in kilometres (0 < radius_km ≤ 50).
    limit : int, default 10
        Maximum stops to return (1–200).

    **Data note**: Stop locations are from the static GTFS schedule.
    Distances are straight-line (Haversine) approximations.
    """
    result = get_stops_nearby(
        latitude=latitude,
        longitude=longitude,
        radius_km=radius_km,
        limit=limit,
    )

    if not result.get("success"):
        error_type   = result.get("error_type",   "error")
        error_detail = result.get("error_detail", "Unknown error.")

        if error_type == "validation":
            raise HTTPException(status_code=422, detail=error_detail)

        # data_unavailable or any other failure
        raise HTTPException(status_code=503, detail=error_detail)

    return {
        "latitude":  result["latitude"],
        "longitude": result["longitude"],
        "radius_km": result["radius_km"],
        "total":     result["total"],
        "stops":     result["results"],
        "data_note": result["data_note"],
    }


# --------------------------------------------------
# COMMUNITY REPORT — REQUEST / RESPONSE MODELS
# --------------------------------------------------

class ReportRequest(BaseModel):
    """
    Body for POST /reports.

    Fields
    ------
    category : str
        One of BUS_MISSING, STOP_SKIPPED, CROWDING,
        ROUTE_DISRUPTION, POOR_VISIBILITY.  Case-sensitive.
    description : str
        Short description of the observation.  Must not be blank.
        Trimmed to 500 characters by the community service.
    route_id : str, optional
        GTFS route_id or route short name this report relates to.
    stop_id : str, optional
        GTFS stop_id this report relates to.
    expiry_minutes : int, optional
        How long (in minutes) the report remains active.
        Defaults to DEFAULT_EXPIRY_MINUTES (90).
        Clamped to [1, MAX_EXPIRY_MINUTES] by the community service.
    """

    category: str
    description: str
    route_id: Optional[str] = None
    stop_id: Optional[str] = None
    expiry_minutes: int = DEFAULT_EXPIRY_MINUTES

    @field_validator("category")
    @classmethod
    def _valid_category(cls, value: str) -> str:
        if value not in VALID_CATEGORIES:
            raise ValueError(
                f"Invalid category '{value}'. "
                f"Must be one of: {sorted(VALID_CATEGORIES)}."
            )
        return value

    @field_validator("description")
    @classmethod
    def _description_not_blank(cls, value: str) -> str:
        if not value or not value.strip():
            raise ValueError("description must not be blank.")
        return value


class ReportResponse(BaseModel):
    """
    Response body for POST /reports.
    Fields mirror the dict returned by community_service.submit_report().
    """

    report_id: str
    category: str
    route_id: Optional[str]
    stop_id: Optional[str]
    description: str
    created_at: str
    expires_at: str
    status: str
    disclaimer: str


# --------------------------------------------------
# COMMUNITY REPORT ENDPOINT
# --------------------------------------------------

@app.post(
    "/reports",
    response_model=ReportResponse,
    status_code=201,
    summary="Submit a community disruption report",
)
def create_report(request: ReportRequest):
    """
    Submit an unverified community disruption observation.

    - Reports are stored locally and expire after *expiry_minutes*.
    - A single report does NOT confirm a service disruption.
    - No authentication is required; reports are anonymous.

    **Disclaimer**: Community reports are unverified observations.
    They do not confirm a service disruption.
    """
    result = submit_report(
        category=request.category,
        description=request.description,
        route_id=request.route_id,
        stop_id=request.stop_id,
        expiry_minutes=request.expiry_minutes,
    )

    if not result.get("success"):
        error_type   = result.get("error_type",   "error")
        error_detail = result.get("error_detail", "Unknown error.")

        if error_type == "validation":
            raise HTTPException(status_code=422, detail=error_detail)

        # storage failure or unknown error
        raise HTTPException(status_code=503, detail=error_detail)

    return ReportResponse(
        report_id   = result["report_id"],
        category    = result["category"],
        route_id    = result.get("route_id"),
        stop_id     = result.get("stop_id"),
        description = result["description"],
        created_at  = result["created_at"],
        expires_at  = result["expires_at"],
        status      = result["status"],
        disclaimer  = result["disclaimer"],
    )


# --------------------------------------------------
# GET ACTIVE REPORTS ENDPOINT
# --------------------------------------------------

@app.get(
    "/reports",
    summary="Retrieve active community disruption reports",
)
def list_reports(
    route_id: Optional[str] = None,
    stop_id: Optional[str] = None,
):
    """
    Return all non-expired community disruption reports, optionally
    filtered by ``route_id`` and/or ``stop_id``.

    - Results are newest-first by ``created_at``.
    - Returns an empty list when no active reports match.
    - Both filters are applied with AND logic when both are provided.

    **Disclaimer**: Reports are unverified community observations and
    do not confirm a service disruption.
    """
    try:
        result = get_active_reports(route_id=route_id, stop_id=stop_id)
    except Exception:
        raise HTTPException(
            status_code=500,
            detail="An unexpected error occurred while retrieving reports.",
        )

    if not result.get("success"):
        error_detail = result.get("error_detail", "Unknown error.")
        raise HTTPException(status_code=503, detail=error_detail)

    return {
        "reports":      result["reports"],
        "total":        result["total"],
        "filters_used": result["filters_used"],
        "disclaimer":   result["disclaimer"],
    }


# --------------------------------------------------
# TRUST SCORE ENDPOINT
# --------------------------------------------------

@app.get(
    "/reports/{report_id}/trust-score",
    summary="Calculate the TrustScore for a community report",
)
def get_trust_score(report_id: str):
    """
    Return a heuristic TrustScore for the specified community report.

    Steps performed internally:
    1. Retrieve the report by ID (404 if not found, 503 on storage error).
    2. Retrieve all currently active reports to use as a corroboration pool.
    3. Pass both to ``calculate_trust_score()`` and return the result.

    **TrustScore** is a transparent heuristic signal (0–100) based on
    report freshness, corroboration, and completeness.  It is not a
    statistically calibrated probability and does not confirm a
    service disruption.
    """
    # --- fetch target report ---
    try:
        report_result = get_report_by_id(report_id)
    except Exception:
        raise HTTPException(
            status_code=500,
            detail="An unexpected error occurred while retrieving the report.",
        )

    if not report_result.get("success"):
        error_type   = report_result.get("error_type",   "error")
        error_detail = report_result.get("error_detail", "Unknown error.")
        if error_type == "not_found":
            raise HTTPException(status_code=404, detail=error_detail)
        raise HTTPException(status_code=503, detail=error_detail)

    report = report_result["report"]

    # --- fetch active reports for corroboration (failure is non-fatal) ---
    try:
        active_result = get_active_reports()
        all_active = active_result.get("reports", []) if active_result.get("success") else []
    except Exception:
        all_active = []

    # --- calculate trust score ---
    try:
        score_result = calculate_trust_score(report, all_reports=all_active)
    except Exception:
        raise HTTPException(
            status_code=500,
            detail="An unexpected error occurred while calculating the TrustScore.",
        )

    if not score_result.get("success"):
        error_detail = score_result.get("error_detail", "Unknown error.")
        raise HTTPException(status_code=422, detail=error_detail)

    # Return the score result directly, dropping only the internal
    # success control key.
    score_result.pop("success", None)
    return score_result
