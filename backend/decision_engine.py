"""
WaitWise AI – WAIT/SWITCH Decision Engine
==========================================
Analyses a commuter's selected journey against available alternatives and
recommends whether to WAIT for the current bus or SWITCH to a better option.

Design principles
-----------------
* Consumes outputs from journey_service, eta_service, and weather_service.
  It does NOT call any of those services itself.
* All journey times come from the static GTFS schedule.  There is no live
  vehicle tracking, no real-time delay feed, and no traffic data.
* Weather risk is an environmental indicator only.  It does not prove that
  a bus is delayed and does not adjust scheduled journey durations.
* Decision rules and all numeric thresholds are documented and configurable.
* No machine-learning models, heuristic "confidence scores" presented as
  calibrated probabilities, or fake data are used.

Outcomes
--------
WAIT               – Stay with the selected journey; no meaningful improvement
                     is available from an alternative.
SWITCH             – An alternative journey offers a material improvement in
                     arrival time and is still feasible to board.
INSUFFICIENT_DATA  – The situation is ambiguous (e.g. the selected journey's
                     scheduled departure has passed and no live position is
                     available), so a reliable recommendation cannot be made.

Usage
-----
    from eta_service import enrich_with_eta
    from weather_service import get_current_weather
    from decision_engine import decide_wait_or_switch

    enriched = enrich_with_eta(search_journeys(...), current_datetime=now)
    weather  = get_current_weather()
    result   = decide_wait_or_switch(enriched, selected_index=0, weather=weather)
    print(result["action"])          # "WAIT" / "SWITCH" / "INSUFFICIENT_DATA"
    print(result["reasons"])
"""

from datetime import datetime
from typing import Any, Dict, List, Optional

import pandas as pd


# --------------------------------------------------
# OUTCOME CONSTANTS
# --------------------------------------------------

ACTION_WAIT             = "WAIT"
ACTION_SWITCH           = "SWITCH"
ACTION_INSUFFICIENT     = "INSUFFICIENT_DATA"


# --------------------------------------------------
# DECISION THRESHOLDS  (all configurable via parameters)
# --------------------------------------------------

# Minimum arrival-time improvement (minutes) an alternative must offer
# before a SWITCH is recommended.  Below this the saving is not worth
# the disruption of changing plans.
DEFAULT_MIN_IMPROVEMENT_MINS: float = 10.0

# Maximum scheduled wait for the selected journey's departure before the
# engine considers alternatives more seriously.
# If the selected departure is more than this many minutes away, a SWITCH
# to a sooner-departing alternative is worth considering.
DEFAULT_MAX_WAIT_MINS: float = 30.0

# After a journey's scheduled departure has passed, we have no live data
# to determine whether the bus actually departed on time.  If the
# scheduled departure passed more than this many minutes ago and the bus
# has not (per schedule) arrived yet, the situation is ambiguous.
DEFAULT_DEPARTED_UNCERTAINTY_MINS: float = 20.0


# --------------------------------------------------
# MULTI-CRITERION RANKING WEIGHTS
# --------------------------------------------------
# These weights govern _score_alternative().  All are exposed as module-level
# constants so they can be audited, overridden in tests, and documented.
#
# The scoring formula for a candidate alternative j against selected journey s:
#
#   score(j) =
#       WEIGHT_ARRIVAL_IMPROVEMENT * arrival_improvement_mins(s, j)
#     - WEIGHT_DEPARTURE_WAIT      * max(0, mins_to_departure(j))
#     - PENALTY_TRANSFER           * is_one_transfer(j)
#     + WEATHER_WAIT_DISCOUNT      * max(0, mins_to_departure(j))  [if HIGH risk]
#
# Higher score → better alternative.
#
# Criterion 1 — Arrival improvement (minutes saved vs selected journey).
#   Positive reward.  Primary driver.
WEIGHT_ARRIVAL_IMPROVEMENT: float = 2.0

# Criterion 2 — Departure wait penalty (minutes until alternative departs).
#   A candidate that departs in 20 min is penalised relative to one that
#   departs in 5 min, so the commuter does not needlessly stand longer.
#   Applied only to the alternative's own wait; the selected journey's wait
#   is already captured by trigger 7b in decide_wait_or_switch().
WEIGHT_DEPARTURE_WAIT: float = 1.0

# Criterion 3 — One-transfer penalty (flat deduction, in score units).
#   Reflects the extra complexity and reliability risk of a transfer.
#   Direct journeys are preferred when scores are otherwise close.
#   Not applied when the SELECTED journey is also a one-transfer; in that
#   case both are equally complex and the penalty would be misleading.
PENALTY_TRANSFER: float = 5.0

# Criterion 4 — Weather-risk departure-wait discount.
#   When weather risk is HIGH, standing at a stop for N minutes is riskier
#   than in clear conditions.  The discount increases the effective cost of
#   a long departure wait under adverse weather.  Applied as an ADDITIONAL
#   per-minute penalty on top of WEIGHT_DEPARTURE_WAIT — it multiplies the
#   existing wait penalty rather than replacing it.
#
#   Only HIGH risk triggers this; MODERATE does not because visibility ≥ 500m
#   is uncomfortable but not exposure-threatening.
#
#   IMPORTANT: this criterion affects which alternative RANKS BEST among
#   candidates that have already passed the min_improvement_mins threshold.
#   It never claims a bus is delayed.  It is an environmental context signal.
WEATHER_WAIT_DISCOUNT: float = 0.5


# --------------------------------------------------
# INTERNAL HELPERS
# --------------------------------------------------

def _safe_float(value: Any) -> Optional[float]:
    """Return a plain Python float, or None for missing / NaN values."""
    if value is None:
        return None
    try:
        import math
        f = float(value)
        return None if math.isnan(f) else f
    except (TypeError, ValueError):
        return None


def _safe_bool(value: Any) -> bool:
    """Convert any truthy value (including numpy bool_) to a plain bool."""
    try:
        return bool(value)
    except Exception:
        return False


def _fmt_dt(value: Any) -> Optional[str]:
    """Format a datetime to ISO-8601; return None on failure."""
    if isinstance(value, datetime):
        return value.strftime("%Y-%m-%dT%H:%M")
    try:
        ts = pd.Timestamp(value)
        return ts.strftime("%Y-%m-%dT%H:%M")
    except Exception:
        return None


def _journey_summary(row: pd.Series) -> Dict[str, Any]:
    """
    Extract a serialisable summary dict from one enriched journey row.
    All column names are taken verbatim from eta_service / journey_service
    output; no assumed extras.
    """
    return {
        "journey_type":          str(row.get("journey_type", "unknown")),
        "route_details":         str(row.get("route_details", "unknown")),
        "departure_datetime":    _fmt_dt(row.get("departure_datetime")),
        "arrival_datetime":      _fmt_dt(row.get("arrival_datetime")),
        "journey_minutes":       _safe_float(row.get("journey_minutes")),
        "transfer_stop":         row.get("transfer_stop"),          # None for direct
        "transfer_wait_minutes": _safe_float(row.get("transfer_wait_minutes")),
        "mins_to_departure":     _safe_float(row.get("mins_to_departure")),
        "mins_to_arrival":       _safe_float(row.get("mins_to_arrival")),
        "is_feasible":           _safe_bool(row.get("is_feasible")),
        "scheduled_status":      str(row.get("scheduled_status", "unknown")),
        "departure_passed":      _safe_bool(row.get("departure_passed")),
    }


def _validate_enriched_df(enriched: Any) -> Optional[str]:
    """
    Return an error string if *enriched* is not a usable enriched DataFrame,
    or None if it looks valid.
    """
    if enriched is None:
        return "Journey data is None."
    if not isinstance(enriched, pd.DataFrame):
        return f"Journey data must be a DataFrame, got {type(enriched).__name__}."
    if enriched.empty:
        return "Journey data is empty."

    required = {
        "departure_datetime", "arrival_datetime", "journey_minutes",
        "mins_to_departure", "mins_to_arrival",
        "is_feasible", "departure_passed", "scheduled_status",
    }
    missing = required - set(enriched.columns)
    if missing:
        return (
            f"Journey DataFrame is missing ETA columns: {sorted(missing)}. "
            "Pass the output of enrich_with_eta() as the first argument."
        )
    return None


def _extract_weather_context(weather: Optional[Dict[str, Any]]) -> Dict[str, Any]:
    """
    Pull the fields the decision engine needs from a weather dict.
    Returns a normalised context dict whether the weather call succeeded
    or failed (or was None).
    """
    if not isinstance(weather, dict):
        return {
            "available": False,
            "risk_level": None,
            "risk_reasons": [],
            "risk_disclaimer": (
                "Weather data was not provided. "
                "Environmental conditions are unknown."
            ),
            "condition_summary": None,
        }

    if not weather.get("success", False):
        error_detail = weather.get("error_detail", "unknown error")
        return {
            "available": False,
            "risk_level": None,
            "risk_reasons": [],
            "risk_disclaimer": (
                f"Weather data unavailable ({error_detail}). "
                "Environmental conditions are unknown."
            ),
            "condition_summary": None,
        }

    w = weather.get("weather", {})
    desc = w.get("weather_description")
    vis  = w.get("visibility_m")
    summary_parts = []
    if desc:
        summary_parts.append(desc)
    if vis is not None:
        summary_parts.append(f"visibility {vis:.0f} m")
    condition_summary = "; ".join(summary_parts) if summary_parts else None

    return {
        "available":         True,
        "risk_level":        weather.get("risk_level"),          # "low"/"moderate"/"high"
        "risk_reasons":      weather.get("risk_reasons", []),
        "risk_disclaimer":   weather.get("risk_disclaimer", ""),
        "condition_summary": condition_summary,
    }


def _score_alternative(
    alt_row: pd.Series,
    arrival_improvement_mins: float,
    selected_is_transfer: bool,
    weather_risk: Optional[str],
) -> tuple[float, List[str]]:
    """
    Compute a composite ranking score and a list of human-readable reason
    fragments for one candidate alternative journey.

    Parameters
    ----------
    alt_row : pd.Series
        One row from the enriched DataFrame (the candidate alternative).
    arrival_improvement_mins : float
        How many minutes earlier this alternative arrives vs the selected
        journey.  Must be ≥ min_improvement_mins before this is called.
    selected_is_transfer : bool
        Whether the selected (reference) journey is itself a one-transfer.
        When True, the transfer penalty is not applied to transfer alternatives
        because both journeys carry equivalent complexity.
    weather_risk : str or None
        Current weather risk level ("low", "moderate", "high", or None).
        Only "high" risk activates the departure-wait weather discount.

    Returns
    -------
    (score, reason_fragments)
        score           – higher is better; used only for ranking among
                          candidates that have already passed the
                          min_improvement_mins threshold.
        reason_fragments – short strings explaining each scoring component;
                           included in the best_alternative response so the
                           commuter can see why this option was chosen.

    Scoring is deterministic: same inputs always produce the same score.
    It is a heuristic, not a calibrated probability.
    """
    reasons: List[str] = []
    score: float = 0.0

    # --- Criterion 1: arrival improvement ---------------------------------
    score += WEIGHT_ARRIVAL_IMPROVEMENT * arrival_improvement_mins
    reasons.append(
        f"Arrives {arrival_improvement_mins:.0f} min earlier "
        f"(+{WEIGHT_ARRIVAL_IMPROVEMENT * arrival_improvement_mins:.1f} pts)."
    )

    # --- Criterion 2: departure wait penalty ------------------------------
    # alt_row["mins_to_departure"] is the scheduled minutes until this
    # alternative departs.  A candidate that departs soon is better.
    alt_mtd = _safe_float(alt_row.get("mins_to_departure"))
    if alt_mtd is not None and alt_mtd > 0:
        wait_penalty = WEIGHT_DEPARTURE_WAIT * alt_mtd
        score -= wait_penalty
        reasons.append(
            f"Departs in {alt_mtd:.0f} min "
            f"(−{wait_penalty:.1f} pts departure-wait penalty)."
        )

        # --- Criterion 4: weather-risk wait discount ----------------------
        # HIGH weather risk makes standing at a stop longer genuinely
        # worse.  Apply an additional per-minute penalty on the wait.
        # DOES NOT imply the bus is delayed; it is an environmental signal.
        if weather_risk == "high" and alt_mtd is not None and alt_mtd > 0:
            weather_penalty = WEATHER_WAIT_DISCOUNT * alt_mtd
            score -= weather_penalty
            reasons.append(
                f"Weather risk HIGH: additional wait-time penalty "
                f"(−{weather_penalty:.1f} pts). "
                "This reflects environmental conditions only, "
                "not bus delay information."
            )

    # --- Criterion 3: one-transfer penalty --------------------------------
    # Applied only when the selected journey is NOT a transfer; if the
    # commuter is already on a transfer journey, switching to another
    # transfer is not additionally penalised.
    is_transfer = str(alt_row.get("journey_type", "")) == "one_transfer"
    if is_transfer and not selected_is_transfer:
        score -= PENALTY_TRANSFER
        reasons.append(
            f"One-transfer journey (−{PENALTY_TRANSFER:.0f} pts complexity penalty). "
            "Transfer adds reliability risk vs a direct option."
        )

    return score, reasons


def _find_best_alternative(
    enriched: pd.DataFrame,
    selected_index: int,
    min_improvement_mins: float,
    weather_risk: Optional[str] = None,
) -> Optional[Dict[str, Any]]:
    """
    Find the best feasible alternative to the journey at *selected_index*
    using multi-criterion ranking.

    **Eligibility gate (unchanged from original):**
    An alternative must be feasible and arrive at least *min_improvement_mins*
    earlier than the selected journey.

    **Tie-breaking / ranking (new):**
    Among all qualifying alternatives, the one with the highest composite
    score from ``_score_alternative()`` is chosen.  The score weighs
    arrival improvement, departure wait, transfer type and (under high
    weather risk) the extra exposure cost of a longer wait.

    When multiple candidates are exactly tied on composite score (e.g. two
    otherwise identical journeys), the one with the lower DataFrame index
    is returned, making the result deterministic.

    Returns a dict with "index", "summary", "arrival_improvement_mins"
    and "ranking_reasons" keys, or None.
    """
    try:
        selected_row = enriched.iloc[selected_index]
    except IndexError:
        return None

    selected_arr_dt = selected_row.get("arrival_datetime")
    selected_is_transfer = (
        str(selected_row.get("journey_type", "")) == "one_transfer"
    )

    # Collect all qualifying candidates with their scores.
    candidates: List[Dict[str, Any]] = []

    for i, (_, row) in enumerate(enriched.iterrows()):
        if i == selected_index:
            continue
        if not _safe_bool(row.get("is_feasible")):
            continue

        alt_arr_dt = row.get("arrival_datetime")
        if alt_arr_dt is None or selected_arr_dt is None:
            continue

        # Compute arrival improvement.
        try:
            improvement = (selected_arr_dt - alt_arr_dt).total_seconds() / 60.0
        except TypeError:
            sel_mta = _safe_float(selected_row.get("mins_to_arrival"))
            alt_mta = _safe_float(row.get("mins_to_arrival"))
            if sel_mta is None or alt_mta is None:
                continue
            improvement = sel_mta - alt_mta

        if improvement < min_improvement_mins:
            continue

        score, ranking_reasons = _score_alternative(
            row,
            improvement,
            selected_is_transfer,
            weather_risk,
        )
        candidates.append({
            "index":               i,
            "arr_dt":              alt_arr_dt,
            "arrival_improvement": improvement,
            "score":               score,
            "ranking_reasons":     ranking_reasons,
        })

    if not candidates:
        return None

    # Sort: highest score first; ties broken by lower DataFrame index
    # (deterministic — earlier rows in the GTFS-ordered results win).
    candidates.sort(key=lambda c: (-c["score"], c["index"]))
    best = candidates[0]

    best_row = enriched.iloc[best["index"]]
    improvement_mins = best["arrival_improvement"]

    return {
        "index":                  best["index"],
        "summary":                _journey_summary(best_row),
        "arrival_improvement_mins": round(improvement_mins, 1),
        "ranking_reasons":        best["ranking_reasons"],
    }
    """
    Find the best feasible alternative to the journey at *selected_index*.

    An alternative must:
    1. Be at a different row index than the selected journey.
    2. Have is_feasible == True (departure has not yet passed).
    3. Arrive at least *min_improvement_mins* earlier than the selected
       journey's scheduled arrival.

    Among qualifying alternatives the one with the earliest arrival is
    chosen.  Ties are broken by earliest departure, then shortest duration.

    Returns a dict with "index" and "summary" keys, or None.
    """
    try:
        selected_row = enriched.iloc[selected_index]
    except IndexError:
        return None

    selected_arrival = _safe_float(selected_row.get("arrival_datetime") and
                                   _arrival_as_minutes_epoch(selected_row))

    # We compare arrival_datetime objects directly (they are naive datetimes).
    selected_arr_dt = selected_row.get("arrival_datetime")

    best_row_idx: Optional[int] = None
    best_arr_dt = None

    for i, (_, row) in enumerate(enriched.iterrows()):
        if i == selected_index:
            continue
        if not _safe_bool(row.get("is_feasible")):
            continue

        alt_arr_dt = row.get("arrival_datetime")
        if alt_arr_dt is None or selected_arr_dt is None:
            continue

        try:
            # Both should be naive datetimes from GTFS.
            improvement = (selected_arr_dt - alt_arr_dt).total_seconds() / 60.0
        except TypeError:
            # Fallback: use pre-computed mins_to_arrival difference.
            sel_mta = _safe_float(selected_row.get("mins_to_arrival"))
            alt_mta = _safe_float(row.get("mins_to_arrival"))
            if sel_mta is None or alt_mta is None:
                continue
            improvement = sel_mta - alt_mta

        if improvement < min_improvement_mins:
            continue

        # Pick the alternative with the earliest arrival.
        if best_arr_dt is None or alt_arr_dt < best_arr_dt:
            best_arr_dt = alt_arr_dt
            best_row_idx = i

    if best_row_idx is None:
        return None

    best_row = enriched.iloc[best_row_idx]
    # Compute actual improvement for the report.
    try:
        improvement_mins = (
            selected_arr_dt - best_arr_dt
        ).total_seconds() / 60.0
    except Exception:
        improvement_mins = None

    return {
        "index": best_row_idx,
        "summary": _journey_summary(best_row),
        "arrival_improvement_mins": round(improvement_mins, 1)
            if improvement_mins is not None else None,
    }


def _arrival_as_minutes_epoch(row: pd.Series) -> Optional[float]:
    """Helper used only internally; convert arrival_datetime to float minutes."""
    arr = row.get("arrival_datetime")
    if isinstance(arr, datetime):
        return arr.timestamp() / 60.0
    try:
        return pd.Timestamp(arr).timestamp() / 60.0
    except Exception:
        return None


# --------------------------------------------------
# PUBLIC API
# --------------------------------------------------

def decide_wait_or_switch(
    enriched_journeys: pd.DataFrame,
    selected_index: int = 0,
    weather: Optional[Dict[str, Any]] = None,
    max_wait_mins: float = DEFAULT_MAX_WAIT_MINS,
    min_improvement_mins: float = DEFAULT_MIN_IMPROVEMENT_MINS,
    departed_uncertainty_mins: float = DEFAULT_DEPARTED_UNCERTAINTY_MINS,
) -> Dict[str, Any]:
    """
    Recommend whether the commuter should WAIT for their selected journey
    or SWITCH to a better alternative.

    Parameters
    ----------
    enriched_journeys : pd.DataFrame
        Output of ``eta_service.enrich_with_eta()``.  Must contain all ETA
        columns (mins_to_departure, mins_to_arrival, is_feasible,
        departure_passed, scheduled_status, etc.) as well as the journey
        columns from ``journey_service.search_journeys()`` (journey_type,
        route_details, departure_datetime, arrival_datetime,
        journey_minutes, transfer_stop, transfer_wait_minutes).

    selected_index : int, default 0
        Zero-based row index of the journey the commuter intends to take.
        Must be a valid index into *enriched_journeys*.

    weather : dict, optional
        Output of ``weather_service.get_current_weather()``.
        Pass None (or omit) if weather data is not available.
        Weather context is included in the explanation but does NOT alter
        scheduled journey durations or arrival times.

    max_wait_mins : float, default 30.0
        If the selected journey departs more than this many minutes from
        now, waiting that long is flagged as a reason to consider switching.
        Does not force a SWITCH recommendation by itself.

    min_improvement_mins : float, default 10.0
        Minimum arrival-time saving (minutes) an alternative must offer
        before it qualifies as a meaningful improvement worth switching for.

    departed_uncertainty_mins : float, default 20.0
        When the selected journey's scheduled departure has passed more
        than this many minutes ago and the bus has not yet (per schedule)
        arrived, we cannot determine whether it ran on time.  In that
        situation INSUFFICIENT_DATA is returned.

    Returns
    -------
    dict with the following structure::

        {
            # --- Outcome ---
            "action":  "WAIT" | "SWITCH" | "INSUFFICIENT_DATA",

            # --- Journeys ---
            "selected_journey": {           # always present
                "index": int,
                "summary": { ...journey fields... }
            },
            "best_alternative": {           # present when a viable alt exists
                "index": int,
                "summary": { ...journey fields... },
                "arrival_improvement_mins": float
            } | None,

            # --- Explanation ---
            "reasons": [ str, ... ],        # human-readable decision reasons
            "uncertainty_note": str | None, # present when outcome is ambiguous

            # --- Weather context ---
            "weather_context": {
                "available":          bool,
                "risk_level":         "low" | "moderate" | "high" | None,
                "risk_reasons":       [ str, ... ],
                "risk_disclaimer":    str,
                "condition_summary":  str | None,
            },

            # --- Thresholds used ---
            "thresholds_used": {
                "max_wait_mins":              float,
                "min_improvement_mins":       float,
                "departed_uncertainty_mins":  float,
            },

            # --- Data limitations ---
            "data_limitations": [ str, ... ],
        }

    Decision rules (in order of evaluation)
    ----------------------------------------
    1. If *enriched_journeys* is None, non-DataFrame, empty, or missing
       required columns → return INSUFFICIENT_DATA with an explanation.

    2. If *selected_index* is out of range → INSUFFICIENT_DATA.

    3. If the selected journey's scheduled_status is "unknown" (datetime
       data could not be parsed) → INSUFFICIENT_DATA.

    4. If the selected journey's scheduled departure has passed more than
       *departed_uncertainty_mins* minutes ago AND the scheduled arrival
       has not yet passed → INSUFFICIENT_DATA.
       Rationale: the bus may still be en route or may have been cancelled,
       but without live vehicle data we cannot distinguish these cases.

    5. If the selected journey's scheduled arrival has already passed
       (status "completed") → INSUFFICIENT_DATA (the journey is over).

    6. Search for the best feasible alternative (see _find_best_alternative).

    7. SWITCH if a qualifying alternative exists AND at least one of:
       a. The alternative arrives at least *min_improvement_mins* earlier.
       b. The selected departure is more than *max_wait_mins* away AND
          the alternative departs sooner.

    8. WAIT otherwise.
    """

    # ------------------------------------------------------------------
    # 1–3. Validate inputs
    # ------------------------------------------------------------------

    data_limitations = [
        "All journey times are scheduled GTFS estimates. "
        "No live vehicle positions or real-time delay data are used.",
        "Weather risk reflects environmental conditions only. "
        "It does not indicate bus delays or service disruptions.",
    ]

    validation_error = _validate_enriched_df(enriched_journeys)
    if validation_error:
        return {
            "action":           ACTION_INSUFFICIENT,
            "selected_journey": None,
            "best_alternative": None,
            "reasons":          [validation_error],
            "uncertainty_note": (
                "Journey data is unavailable or invalid. "
                "Cannot make a recommendation."
            ),
            "weather_context":  _extract_weather_context(weather),
            "thresholds_used": {
                "max_wait_mins":             max_wait_mins,
                "min_improvement_mins":      min_improvement_mins,
                "departed_uncertainty_mins": departed_uncertainty_mins,
            },
            "data_limitations": data_limitations,
        }

    if not isinstance(selected_index, int) or selected_index < 0:
        return {
            "action":           ACTION_INSUFFICIENT,
            "selected_journey": None,
            "best_alternative": None,
            "reasons":          [
                f"selected_index must be a non-negative integer, "
                f"got {selected_index!r}."
            ],
            "uncertainty_note": "Invalid journey selection.",
            "weather_context":  _extract_weather_context(weather),
            "thresholds_used": {
                "max_wait_mins":             max_wait_mins,
                "min_improvement_mins":      min_improvement_mins,
                "departed_uncertainty_mins": departed_uncertainty_mins,
            },
            "data_limitations": data_limitations,
        }

    if selected_index >= len(enriched_journeys):
        return {
            "action":           ACTION_INSUFFICIENT,
            "selected_journey": None,
            "best_alternative": None,
            "reasons":          [
                f"selected_index {selected_index} is out of range "
                f"(DataFrame has {len(enriched_journeys)} row(s))."
            ],
            "uncertainty_note": "Selected journey not found in results.",
            "weather_context":  _extract_weather_context(weather),
            "thresholds_used": {
                "max_wait_mins":             max_wait_mins,
                "min_improvement_mins":      min_improvement_mins,
                "departed_uncertainty_mins": departed_uncertainty_mins,
            },
            "data_limitations": data_limitations,
        }

    sel_row     = enriched_journeys.iloc[selected_index]
    sel_summary = _journey_summary(sel_row)
    sel_status  = str(sel_row.get("scheduled_status", "unknown"))
    sel_mtd     = _safe_float(sel_row.get("mins_to_departure"))  # negative = past
    sel_mta     = _safe_float(sel_row.get("mins_to_arrival"))

    weather_ctx = _extract_weather_context(weather)

    base_return = {
        "selected_journey": {"index": selected_index, "summary": sel_summary},
        "best_alternative": None,
        "weather_context":  weather_ctx,
        "thresholds_used": {
            "max_wait_mins":             max_wait_mins,
            "min_improvement_mins":      min_improvement_mins,
            "departed_uncertainty_mins": departed_uncertainty_mins,
            "weight_arrival_improvement": WEIGHT_ARRIVAL_IMPROVEMENT,
            "weight_departure_wait":      WEIGHT_DEPARTURE_WAIT,
            "penalty_transfer":          PENALTY_TRANSFER,
            "weather_wait_discount":     WEATHER_WAIT_DISCOUNT,
        },
        "data_limitations": data_limitations,
    }

    # ------------------------------------------------------------------
    # 3. Unknown datetime data
    # ------------------------------------------------------------------

    if sel_status == "unknown":
        return {
            **base_return,
            "action":           ACTION_INSUFFICIENT,
            "reasons":          [
                "The selected journey has incomplete datetime information. "
                "Its departure and arrival times could not be determined."
            ],
            "uncertainty_note": (
                "Cannot evaluate the journey without valid departure "
                "and arrival times."
            ),
        }

    # ------------------------------------------------------------------
    # 4. Departed but not yet arrived — ambiguous without live data
    # ------------------------------------------------------------------

    if sel_status == "departed":
        # sel_mtd is negative (departure is in the past).
        mins_since_departure = abs(sel_mtd) if sel_mtd is not None else 0.0

        if mins_since_departure > departed_uncertainty_mins:
            return {
                **base_return,
                "action":  ACTION_INSUFFICIENT,
                "reasons": [
                    f"The selected journey's scheduled departure passed "
                    f"{mins_since_departure:.0f} minutes ago. "
                    "Without live vehicle tracking it is not known whether "
                    "the bus departed on time, is running late, or was "
                    "cancelled.",
                ],
                "uncertainty_note": (
                    "Real-time bus position data is not available. "
                    "Consider checking with fellow commuters or on-site "
                    "signage if available."
                ),
            }
        else:
            # Departure was very recent; bus may still be at the stop.
            # Fall through to normal evaluation — the selected journey is
            # still the reference point but we note the uncertainty.
            data_limitations = data_limitations + [
                f"The selected journey's scheduled departure passed "
                f"{mins_since_departure:.0f} minute(s) ago. "
                "It is unclear whether the bus has already left."
            ]

    # ------------------------------------------------------------------
    # 5. Journey already completed per schedule
    # ------------------------------------------------------------------

    if sel_status == "completed":
        return {
            **base_return,
            "action":  ACTION_INSUFFICIENT,
            "reasons": [
                "The selected journey's scheduled arrival time has already "
                "passed. This journey is no longer a valid option."
            ],
            "uncertainty_note": (
                "Please select a different journey from the available options."
            ),
        }

    # ------------------------------------------------------------------
    # 6. Find best alternative
    # ------------------------------------------------------------------

    best_alt = _find_best_alternative(
        enriched_journeys, selected_index, min_improvement_mins,
        weather_risk=weather_ctx.get("risk_level"),
    )

    # Update base_return with the found alternative.
    base_return["best_alternative"] = best_alt

    # ------------------------------------------------------------------
    # 7. SWITCH decision
    # ------------------------------------------------------------------

    reasons: List[str] = []
    switch_triggers: List[str] = []

    # Trigger 7a: alternative arrives meaningfully earlier.
    if best_alt is not None:
        improvement = best_alt.get("arrival_improvement_mins")
        if improvement is not None and improvement >= min_improvement_mins:
            switch_triggers.append(
                f"Alternative journey arrives {improvement:.0f} minute(s) "
                f"earlier than the selected journey "
                f"(threshold: {min_improvement_mins:.0f} min)."
            )

    # Trigger 7b: selected departure is far off AND alternative departs sooner.
    if best_alt is not None and sel_mtd is not None and sel_mtd > max_wait_mins:
        alt_mtd = _safe_float(
            enriched_journeys.iloc[best_alt["index"]].get("mins_to_departure")
        )
        if alt_mtd is not None and alt_mtd < sel_mtd:
            switch_triggers.append(
                f"Selected journey departs in {sel_mtd:.0f} minute(s) "
                f"(>{max_wait_mins:.0f} min threshold) and an earlier-departing "
                "alternative is available."
            )

    if switch_triggers:
        reasons = switch_triggers
        # Include multi-criterion ranking explanation when available.
        if best_alt is not None and best_alt.get("ranking_reasons"):
            reasons.append(
                "Ranking factors: "
                + " ".join(best_alt["ranking_reasons"])
            )
        # Add weather context note (non-causal).
        if weather_ctx["available"] and weather_ctx["risk_level"] in ("moderate", "high"):
            reasons.append(
                f"Weather context — risk is {weather_ctx['risk_level'].upper()}: "
                + "; ".join(weather_ctx["risk_reasons"])
                + f" {weather_ctx['risk_disclaimer']}"
            )
        return {
            **base_return,
            "action":           ACTION_SWITCH,
            "reasons":          reasons,
            "uncertainty_note": None,
        }

    # ------------------------------------------------------------------
    # 8. WAIT decision
    # ------------------------------------------------------------------

    # Build reasons for staying with the selected journey.
    if best_alt is None:
        reasons.append(
            "No feasible alternative journey offers a meaningful improvement "
            f"(minimum {min_improvement_mins:.0f} min earlier arrival required)."
        )
    else:
        improvement = best_alt.get("arrival_improvement_mins", 0.0) or 0.0
        reasons.append(
            f"The best available alternative arrives only {improvement:.0f} "
            f"minute(s) earlier, which is below the {min_improvement_mins:.0f}-minute "
            "improvement threshold."
        )

    if sel_mtd is not None and sel_mtd >= 0:
        reasons.append(
            f"Selected journey departs in {sel_mtd:.0f} minute(s) "
            "(scheduled)."
        )

    # Add weather context note (non-causal).
    if weather_ctx["available"] and weather_ctx["risk_level"] in ("moderate", "high"):
        reasons.append(
            f"Weather context — risk is {weather_ctx['risk_level'].upper()}: "
            + "; ".join(weather_ctx["risk_reasons"])
            + " "
            + weather_ctx["risk_disclaimer"]
        )

    return {
        **base_return,
        "action":           ACTION_WAIT,
        "reasons":          reasons,
        "uncertainty_note": None,
    }
