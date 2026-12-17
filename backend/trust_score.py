"""
WaitWise AI – TrustScore Service
==================================
Evaluates the heuristic reliability of a community disruption report
produced by ``community_service.submit_report()``.

Design principles
-----------------
* TrustScore is a transparent heuristic signal, NOT a statistically
  calibrated probability.  It is intended to help commuters understand
  how much weight to give an individual report, not to prove or disprove
  a disruption.
* All scoring weights and thresholds are documented as module-level
  constants and can be overridden via function parameters.
* This module does NOT read from disk.  It operates solely on the data
  the caller provides.  Loading reports from storage is the caller's
  responsibility (use ``community_service.get_active_reports()``).
* Anonymous reports cannot be attributed to distinct individuals.
  Multiple reports with the same route/stop may come from the same
  person.  Corroboration weight is therefore intentionally conservative.
* Weather conditions are NOT used as evidence that a reported disruption
  occurred.  Weather data may appear in context explanations only.
* Expired reports passed in ``all_reports`` are ignored and do not
  increase the score of the target report.

Score components (additive, capped at 100)
-------------------------------------------
1. BASE       – Every valid, active report starts with a base score.
2. FRESHNESS  – Full freshness points for very recent reports; decays
                linearly to zero at the staleness ceiling.
3. CORROBORATION – Additional points per independent-looking report
                   (same category + same route/stop) that is still
                   active.  Capped to prevent runaway inflation.
4. COMPLETENESS – Small bonus for including both route_id and stop_id,
                  which makes the report more actionable.

Trust levels
------------
  low      – score < LOW_THRESHOLD    (0 – 39)
  moderate – score < HIGH_THRESHOLD   (40 – 69)
  high     – score ≥ HIGH_THRESHOLD   (70 – 100)

Usage
-----
    from community_service import get_active_reports
    from trust_score import calculate_trust_score

    all_active = get_active_reports()["reports"]
    target_report = all_active[0]           # or fetch by ID

    result = calculate_trust_score(target_report, all_reports=all_active)
    print(result["trust_score"])            # 0–100
    print(result["trust_level"])            # "low" / "moderate" / "high"
    print(result["explanation"])
"""

from datetime import datetime, timezone
from typing import Any, Dict, List, Optional


# --------------------------------------------------
# SCORE COMPONENT WEIGHTS  (all configurable via parameters)
# --------------------------------------------------

# Every valid active report earns a base score.
# This acknowledges that even a single unverified observation has
# some informational value.
BASE_SCORE: int = 20

# Maximum points awarded for freshness (report age).
FRESHNESS_MAX_POINTS: int = 40

# Age ceiling in minutes: a report this old receives 0 freshness points.
# Reports submitted within the last FRESHNESS_FULL_MINUTES get full points.
# Between FRESHNESS_FULL_MINUTES and FRESHNESS_STALE_MINUTES the score
# decays linearly.
FRESHNESS_FULL_MINUTES: int = 15     # ≤ 15 min old → full freshness points
FRESHNESS_STALE_MINUTES: int = 90    # ≥ 90 min old → 0 freshness points

# Points awarded per corroborating report (same category + route/stop match).
# Conservative by design: we cannot verify that multiple report IDs came
# from different people.
CORROBORATION_POINTS_PER_REPORT: int = 10

# Maximum points from corroboration, regardless of how many reports exist.
CORROBORATION_MAX_POINTS: int = 30

# Bonus points for a report that includes both route_id and stop_id.
# A report with concrete location context is more actionable.
COMPLETENESS_BONUS: int = 10

# Trust level thresholds.
LOW_THRESHOLD: int    = 40   # score < 40  → "low"
HIGH_THRESHOLD: int   = 70   # score ≥ 70  → "high"
                              # 40–69       → "moderate"

# Score ceiling.
MAX_SCORE: int = 100


# --------------------------------------------------
# INTERNAL HELPERS
# --------------------------------------------------

def _utc_now() -> datetime:
    """Return the current time as a timezone-aware UTC datetime."""
    return datetime.now(timezone.utc)


def _parse_dt(value: Any) -> Optional[datetime]:
    """
    Parse an ISO-8601 UTC string (ending with 'Z') to a timezone-aware
    datetime.  Returns None on any parse failure.
    """
    if not isinstance(value, str):
        return None
    try:
        return datetime.fromisoformat(value.replace("Z", "+00:00"))
    except (ValueError, AttributeError):
        return None


def _is_expired_report(report: Dict[str, Any]) -> bool:
    """
    Return True if the report has passed its expires_at time, or if
    the expires_at field is missing or unparseable.
    """
    expires_at = _parse_dt(report.get("expires_at"))
    if expires_at is None:
        return True          # malformed or missing → treat as expired
    return _utc_now() >= expires_at


def _age_minutes(report: Dict[str, Any]) -> Optional[float]:
    """
    Return the age of a report in minutes (elapsed since created_at).
    Returns None if created_at is missing or unparseable.
    """
    created_at = _parse_dt(report.get("created_at"))
    if created_at is None:
        return None
    delta = _utc_now() - created_at
    return delta.total_seconds() / 60.0


def _freshness_points(
    age_mins: Optional[float],
    freshness_max: int,
    full_mins: int,
    stale_mins: int,
) -> tuple[int, str]:
    """
    Calculate freshness points and a human-readable assessment.

    Returns
    -------
    (points, assessment_str)
        points        – integer freshness contribution (0 to freshness_max)
        assessment_str – short description for the explanation
    """
    if age_mins is None:
        return 0, "Submission time unknown — freshness cannot be assessed."

    if age_mins < 0:
        # created_at is in the future (clock skew); treat as maximally fresh.
        return freshness_max, "Very recent (submitted within the last minute)."

    if age_mins <= full_mins:
        return freshness_max, (
            f"Very fresh — submitted {age_mins:.0f} minute(s) ago "
            f"(≤ {full_mins} min threshold)."
        )

    if age_mins >= stale_mins:
        return 0, (
            f"Stale — submitted {age_mins:.0f} minute(s) ago "
            f"(≥ {stale_mins} min staleness ceiling)."
        )

    # Linear decay between full_mins and stale_mins.
    decay_range  = stale_mins - full_mins
    elapsed      = age_mins - full_mins
    fraction_remaining = 1.0 - (elapsed / decay_range)
    points = round(freshness_max * fraction_remaining)
    return points, (
        f"Moderately fresh — submitted {age_mins:.0f} minute(s) ago "
        f"(decaying linearly between {full_mins} and {stale_mins} min)."
    )


def _corroboration_count(
    target: Dict[str, Any],
    all_reports: List[Dict[str, Any]],
) -> int:
    """
    Count active reports (excluding the target itself) that share the
    same category AND overlap on at least one of route_id / stop_id with
    the target.

    Matching rules
    --------------
    * The target report is excluded from the count (by report_id).
    * Expired reports are excluded.
    * A corroborating report must share the same ``category``.
    * It must also share at least one non-None identifier:
        - same route_id  (when both have route_id set), OR
        - same stop_id   (when both have stop_id set).
      If the target has neither route_id nor stop_id, corroboration is
      not possible (returns 0).
    """
    target_id       = target.get("report_id")
    target_category = target.get("category")
    target_route    = target.get("route_id")
    target_stop     = target.get("stop_id")

    # Cannot corroborate a report with no location context.
    if not target_route and not target_stop:
        return 0

    count = 0
    for r in all_reports:
        if not isinstance(r, dict):
            continue
        if r.get("report_id") == target_id:
            continue
        if _is_expired_report(r):
            continue
        if r.get("category") != target_category:
            continue

        route_match = (
            target_route is not None
            and r.get("route_id") == target_route
        )
        stop_match = (
            target_stop is not None
            and r.get("stop_id") == target_stop
        )

        if route_match or stop_match:
            count += 1

    return count


def _completeness_bonus(
    report: Dict[str, Any],
    bonus: int,
) -> tuple[int, List[str]]:
    """
    Return (bonus_points, missing_fields_list).
    Full bonus when both route_id and stop_id are present.
    Half bonus when only one is present.
    No bonus when neither is present.
    """
    has_route = bool(report.get("route_id"))
    has_stop  = bool(report.get("stop_id"))
    missing: List[str] = []

    if not has_route:
        missing.append("route_id")
    if not has_stop:
        missing.append("stop_id")

    if has_route and has_stop:
        return bonus, missing
    if has_route or has_stop:
        return bonus // 2, missing
    return 0, missing


def _trust_level(score: int, low_threshold: int, high_threshold: int) -> str:
    """Map a numeric score to a trust level string."""
    if score >= high_threshold:
        return "high"
    if score >= low_threshold:
        return "moderate"
    return "low"


def _validate_report(report: Any) -> Optional[str]:
    """
    Return an error string if *report* is not a usable report dict,
    or None if it looks valid enough to score.
    """
    if report is None:
        return "Report is None."
    if not isinstance(report, dict):
        return f"Report must be a dict, got {type(report).__name__}."
    if not report:
        return "Report dict is empty."
    if not report.get("report_id"):
        return "Report is missing 'report_id'."
    return None


# --------------------------------------------------
# PUBLIC API
# --------------------------------------------------

def calculate_trust_score(
    report: Dict[str, Any],
    all_reports: Optional[List[Dict[str, Any]]] = None,
    *,
    base_score: int                        = BASE_SCORE,
    freshness_max_points: int              = FRESHNESS_MAX_POINTS,
    freshness_full_minutes: int            = FRESHNESS_FULL_MINUTES,
    freshness_stale_minutes: int           = FRESHNESS_STALE_MINUTES,
    corroboration_points_per_report: int   = CORROBORATION_POINTS_PER_REPORT,
    corroboration_max_points: int          = CORROBORATION_MAX_POINTS,
    completeness_bonus: int                = COMPLETENESS_BONUS,
    low_threshold: int                     = LOW_THRESHOLD,
    high_threshold: int                    = HIGH_THRESHOLD,
) -> Dict[str, Any]:
    """
    Calculate a heuristic TrustScore for a single community report.

    Parameters
    ----------
    report : dict
        A report dict as returned by ``community_service.submit_report()``
        or as an element of ``community_service.get_active_reports()
        ["reports"]``.  Must contain at minimum ``report_id`` and ideally
        ``created_at``, ``expires_at``, ``category``, ``route_id``,
        ``stop_id``.

    all_reports : list[dict], optional
        All known reports (active and expired) against which corroboration
        is measured.  Pass ``get_active_reports()["reports"]`` to include
        only active reports.  Pass an empty list or omit to skip
        corroboration.  Expired entries in this list are ignored.

    base_score : int, default BASE_SCORE (20)
        Starting score for any valid report.

    freshness_max_points : int, default FRESHNESS_MAX_POINTS (40)
        Maximum points awarded for freshness.

    freshness_full_minutes : int, default FRESHNESS_FULL_MINUTES (15)
        Reports younger than this many minutes receive full freshness points.

    freshness_stale_minutes : int, default FRESHNESS_STALE_MINUTES (90)
        Reports older than this many minutes receive zero freshness points.

    corroboration_points_per_report : int, default 10
        Points added for each corroborating active report.

    corroboration_max_points : int, default 30
        Cap on total corroboration points.

    completeness_bonus : int, default 10
        Bonus points for including both route_id and stop_id.

    low_threshold : int, default LOW_THRESHOLD (40)
        Scores below this are classified as "low" trust.

    high_threshold : int, default HIGH_THRESHOLD (70)
        Scores at or above this are classified as "high" trust.

    Returns
    -------
    dict::

        On success:
        {
            "success":       True,
            "report_id":     "<uuid>",
            "trust_score":   int,            # 0–100
            "trust_level":   "low" | "moderate" | "high",

            "components": {
                "base":            int,
                "freshness":       int,
                "corroboration":   int,
                "completeness":    int,
            },

            "freshness": {
                "age_minutes":    float | None,
                "assessment":     str,
            },

            "corroboration": {
                "corroborating_count": int,
                "note":                str,
            },

            "completeness": {
                "has_route_id":    bool,
                "has_stop_id":     bool,
                "missing_fields":  [str, ...],
            },

            "factors_increased":  [str, ...],   # reasons score went up
            "factors_reduced":    [str, ...],   # reasons score was limited
            "explanation":        str,           # commuter-readable summary
            "limitations":        [str, ...],   # explicit caveats
        }

        On invalid input:
        {
            "success":       False,
            "error_type":    "validation",
            "error_detail":  str,
        }

    Scoring formula
    ---------------
    score = BASE
          + freshness_points       (0 – freshness_max_points)
          + corroboration_points   (0 – corroboration_max_points)
          + completeness_bonus     (0, bonus//2, or bonus)
    score = min(score, MAX_SCORE)

    All component weights are documented above and overridable via
    keyword parameters.

    Safeguards
    ----------
    * Expired reports do NOT contribute to corroboration count.
    * If the target report itself is expired, it still receives a score
      (so callers can inspect it) but the explanation notes the expiry.
    * Weather conditions are not consulted by this function.
    * Reporter identity is not considered (reports are anonymous).
    * The score is explicitly described as a heuristic signal, not a
      statistically calibrated probability.
    """

    # ------------------------------------------------------------------
    # Validate input
    # ------------------------------------------------------------------
    validation_error = _validate_report(report)
    if validation_error:
        return {
            "success":      False,
            "error_type":   "validation",
            "error_detail": validation_error,
        }

    safe_all_reports: List[Dict[str, Any]] = (
        all_reports if isinstance(all_reports, list) else []
    )

    # ------------------------------------------------------------------
    # Component 1: BASE
    # ------------------------------------------------------------------
    score = base_score
    factors_increased: List[str] = [
        f"Base score of {base_score} awarded for a valid, submitted report."
    ]
    factors_reduced: List[str] = []

    # ------------------------------------------------------------------
    # Component 2: FRESHNESS
    # ------------------------------------------------------------------
    age_mins = _age_minutes(report)
    fresh_pts, fresh_assessment = _freshness_points(
        age_mins,
        freshness_max_points,
        freshness_full_minutes,
        freshness_stale_minutes,
    )
    score += fresh_pts

    if age_mins is None:
        factors_reduced.append(
            "Submission timestamp (created_at) is missing or unreadable — "
            "freshness cannot be assessed (0 freshness points)."
        )
    elif fresh_pts == freshness_max_points:
        factors_increased.append(
            f"Full freshness points ({fresh_pts}) — report is very recent."
        )
    elif fresh_pts > 0:
        factors_increased.append(
            f"Partial freshness points ({fresh_pts}/{freshness_max_points}) — "
            "report is ageing."
        )
    else:
        factors_reduced.append(
            f"Zero freshness points — report is stale "
            f"(≥ {freshness_stale_minutes} minutes old)."
        )

    # ------------------------------------------------------------------
    # Component 3: CORROBORATION
    # ------------------------------------------------------------------
    corroborating_count = _corroboration_count(report, safe_all_reports)
    raw_corroboration   = corroborating_count * corroboration_points_per_report
    corroboration_pts   = min(raw_corroboration, corroboration_max_points)
    score += corroboration_pts

    target_route = report.get("route_id")
    target_stop  = report.get("stop_id")

    if not target_route and not target_stop:
        corroboration_note = (
            "Corroboration skipped — report has no route_id or stop_id, "
            "so matching reports cannot be identified."
        )
        factors_reduced.append(corroboration_note)
    elif corroborating_count == 0:
        corroboration_note = (
            "No other active reports found for the same category and "
            "route/stop — this is a lone observation."
        )
        factors_reduced.append(
            "No corroborating reports found (0 corroboration points)."
        )
    else:
        corroboration_note = (
            f"{corroborating_count} other active report(s) found for the "
            "same category and route/stop. "
            "Note: multiple reports do not guarantee multiple reporters — "
            "they may originate from the same person."
        )
        if corroboration_pts > 0:
            factors_increased.append(
                f"Corroboration: {corroborating_count} matching active "
                f"report(s) (+{corroboration_pts} points)."
            )
        if raw_corroboration > corroboration_max_points:
            factors_reduced.append(
                f"Corroboration points capped at {corroboration_max_points} "
                f"(raw would have been {raw_corroboration})."
            )

    # ------------------------------------------------------------------
    # Component 4: COMPLETENESS
    # ------------------------------------------------------------------
    comp_pts, missing_fields = _completeness_bonus(report, completeness_bonus)
    score += comp_pts

    has_route = bool(report.get("route_id"))
    has_stop  = bool(report.get("stop_id"))

    if comp_pts == completeness_bonus:
        factors_increased.append(
            f"Completeness bonus (+{comp_pts}): "
            "report includes both route_id and stop_id."
        )
    elif comp_pts > 0:
        factors_increased.append(
            f"Partial completeness bonus (+{comp_pts}): "
            "report includes one of route_id / stop_id."
        )
    else:
        factors_reduced.append(
            "No completeness bonus — report is missing both route_id and stop_id."
        )

    if missing_fields:
        factors_reduced.append(
            f"Missing location fields: {', '.join(missing_fields)}. "
            "Including these makes the report more useful to other commuters."
        )

    # ------------------------------------------------------------------
    # Cap and classify
    # ------------------------------------------------------------------
    score = min(score, MAX_SCORE)
    trust_level = _trust_level(score, low_threshold, high_threshold)

    # ------------------------------------------------------------------
    # Expiry note
    # ------------------------------------------------------------------
    report_is_expired = _is_expired_report(report)
    if report_is_expired:
        factors_reduced.append(
            "This report has expired. It is shown for reference only and "
            "should not influence current decisions."
        )

    # ------------------------------------------------------------------
    # Human-readable explanation
    # ------------------------------------------------------------------
    explanation_parts = [
        f"TrustScore: {score}/100 ({trust_level.upper()}).",
        f"Freshness: {fresh_assessment}",
    ]
    if corroborating_count > 0:
        explanation_parts.append(
            f"Corroboration: {corroborating_count} similar active report(s) "
            "found for the same category and location."
        )
    else:
        explanation_parts.append(
            "Corroboration: no other matching reports found."
        )
    if missing_fields:
        explanation_parts.append(
            f"Data gaps: {', '.join(missing_fields)} not provided."
        )
    if report_is_expired:
        explanation_parts.append("This report has expired.")
    explanation_parts.append(
        "TrustScore is a heuristic signal based on report age, "
        "corroboration, and completeness. It is not a statistically "
        "calibrated probability and does not confirm a service disruption."
    )
    explanation = " ".join(explanation_parts)

    # ------------------------------------------------------------------
    # Limitations (always explicit)
    # ------------------------------------------------------------------
    limitations = [
        "Reports are anonymous; multiple report IDs may originate from "
        "the same person. Corroboration count is not a verified headcount.",
        "TrustScore does not use weather conditions as evidence of a "
        "disruption. Weather risk is an environmental indicator only.",
        "A high TrustScore does not confirm a service disruption. It "
        "indicates that the report is recent, corroborated, and complete.",
        "Reporter reputation is not tracked because there are no "
        "authenticated identities in the current system.",
        "TrustScore is a heuristic signal, not a statistical probability.",
    ]

    return {
        "success":     True,
        "report_id":   report.get("report_id"),
        "trust_score": score,
        "trust_level": trust_level,

        "components": {
            "base":          base_score,
            "freshness":     fresh_pts,
            "corroboration": corroboration_pts,
            "completeness":  comp_pts,
        },

        "freshness": {
            "age_minutes":  round(age_mins, 1) if age_mins is not None else None,
            "assessment":   fresh_assessment,
        },

        "corroboration": {
            "corroborating_count": corroborating_count,
            "note":                corroboration_note
                if (not target_route and not target_stop) or corroborating_count == 0
                else corroboration_note,
        },

        "completeness": {
            "has_route_id":   has_route,
            "has_stop_id":    has_stop,
            "missing_fields": missing_fields,
        },

        "factors_increased": factors_increased,
        "factors_reduced":   factors_reduced,
        "explanation":       explanation,
        "limitations":       limitations,
    }
