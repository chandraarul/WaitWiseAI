"""
WaitWise AI – Decision Engine Tests
=====================================
Tests for backend/decision_engine.py.

All inputs are built from scratch using real column names taken from
journey_service (RESULT_COLUMNS) and eta_service (enriched columns).
No real GTFS data or HTTP calls are made.

Run with:
    .venv\\Scripts\\python.exe -m pytest test_decision_engine.py -v
"""

import sys
import os
import unittest
from datetime import datetime, timedelta

import pandas as pd

sys.path.insert(0, os.path.dirname(__file__))

from decision_engine import (
    ACTION_INSUFFICIENT,
    ACTION_SWITCH,
    ACTION_WAIT,
    DEFAULT_DEPARTED_UNCERTAINTY_MINS,
    DEFAULT_MAX_WAIT_MINS,
    DEFAULT_MIN_IMPROVEMENT_MINS,
    decide_wait_or_switch,
)


# ---------------------------------------------------------------------------
# HELPERS
# ---------------------------------------------------------------------------

# Fixed "now" used across all tests for reproducibility.
NOW = datetime(2026, 12, 17, 9, 0, 0)

# All column names exactly as produced by journey_service + eta_service.
_JOURNEY_COLS = [
    "journey_type", "origin_stop_id", "destination_stop_id",
    "departure_datetime", "arrival_datetime", "journey_minutes",
    "route_details", "transfer_stop", "transfer_wait_minutes",
    "first_trip_id", "second_trip_id",
]
_ETA_COLS = [
    "eta_reference_time", "mins_to_departure", "mins_to_arrival",
    "departure_passed", "arrival_passed", "is_feasible", "scheduled_status",
]
ALL_COLS = _JOURNEY_COLS + _ETA_COLS


def _make_journey(
    dep_offset_mins: float,       # minutes relative to NOW; positive = future
    duration_mins: float = 40.0,
    journey_type: str = "direct",
    route_details: str = "Route 100",
    transfer_stop=None,
    transfer_wait_minutes: float = 0.0,
    force_status: str = None,     # override auto-computed scheduled_status
) -> dict:
    """
    Build one enriched journey row dict, computing all ETA columns
    consistently from dep_offset_mins and duration_mins relative to NOW.
    """
    dep_dt  = NOW + timedelta(minutes=dep_offset_mins)
    arr_dt  = dep_dt + timedelta(minutes=duration_mins)
    mtd     = dep_offset_mins                           # minutes to departure
    mta     = dep_offset_mins + duration_mins           # minutes to arrival

    dep_passed = dep_offset_mins < 0.0
    arr_passed = mta < 0.0
    is_feasible = not dep_passed

    if force_status is not None:
        status = force_status
    elif dep_offset_mins > 0.0:
        status = "upcoming"
    elif mta > 0.0:
        status = "departed"
    else:
        status = "completed"

    return {
        "journey_type":          journey_type,
        "origin_stop_id":        "STOP_A",
        "destination_stop_id":   "STOP_B",
        "departure_datetime":    dep_dt,
        "arrival_datetime":      arr_dt,
        "journey_minutes":       duration_mins,
        "route_details":         route_details,
        "transfer_stop":         transfer_stop,
        "transfer_wait_minutes": transfer_wait_minutes,
        "first_trip_id":         "TRIP_1",
        "second_trip_id":        None,
        "eta_reference_time":    NOW,
        "mins_to_departure":     float(mtd),
        "mins_to_arrival":       float(mta),
        "departure_passed":      dep_passed,
        "arrival_passed":        arr_passed,
        "is_feasible":           is_feasible,
        "scheduled_status":      status,
    }


def _make_df(*rows: dict) -> pd.DataFrame:
    """Create an enriched DataFrame from one or more row dicts."""
    return pd.DataFrame(list(rows), columns=ALL_COLS)


def _good_weather(risk_level: str = "low") -> dict:
    """Return a weather_service success dict with configurable risk_level."""
    reasons = {
        "low":      [],
        "moderate": ["Reduced visibility (900 m < 1500 m) — mist present."],
        "high":     ["Very low visibility (300 m < 500 m) — dense fog likely."],
    }
    return {
        "success":     True,
        "risk_level":  risk_level,
        "risk_reasons": reasons.get(risk_level, []),
        "risk_disclaimer": (
            "Risk level reflects environmental conditions only. "
            "It does not indicate bus delays or service disruptions."
        ),
        "weather": {
            "temperature_c":         18.0,
            "relative_humidity_pct": 60.0,
            "dew_point_c":           10.0,
            "visibility_m":          900.0 if risk_level != "low" else 8000.0,
            "wind_speed_kmph":       10.0,
            "precipitation_mm":      0.0,
            "weather_code":          0,
            "weather_description":   "Clear sky",
        },
        "unavailable_fields": [],
        "observation_time":   "2026-12-17T09:00:00+05:30",
        "fetch_time_utc":     "2026-12-17T03:30:00Z",
        "data_source":        "Open-Meteo (https://open-meteo.com)",
    }


def _failed_weather(error_type: str = "timeout") -> dict:
    """Return a weather_service failure dict."""
    return {
        "success":      False,
        "error_type":   error_type,
        "error_detail": f"Simulated {error_type} error.",
        "fetch_time_utc": "2026-12-17T03:30:00Z",
        "data_source":    "Open-Meteo (https://open-meteo.com)",
    }


# ---------------------------------------------------------------------------
# TEST 1 — WAIT: current journey is a reasonable option
# ---------------------------------------------------------------------------

class TestWaitRecommendation(unittest.TestCase):
    """Engine recommends WAIT when no alternative offers enough improvement."""

    def test_wait_no_alternatives_at_all(self):
        """Single journey, no alternatives → WAIT."""
        df = _make_df(_make_journey(dep_offset_mins=10))
        result = decide_wait_or_switch(df, selected_index=0,
                                       weather=_good_weather())
        self.assertEqual(result["action"], ACTION_WAIT)

    def test_wait_alternative_improvement_below_threshold(self):
        """Alt arrives 5 min earlier, threshold is 10 min → WAIT."""
        selected = _make_journey(dep_offset_mins=15, duration_mins=50,
                                 route_details="Route A")
        alt      = _make_journey(dep_offset_mins=12, duration_mins=48,
                                 route_details="Route B")
        # alt arrival = NOW+60, selected arrival = NOW+65 → 5 min improvement
        df = _make_df(selected, alt)
        result = decide_wait_or_switch(df, selected_index=0,
                                       min_improvement_mins=10.0,
                                       weather=_good_weather())
        self.assertEqual(result["action"], ACTION_WAIT)

    def test_wait_contains_selected_journey_summary(self):
        """Return dict always includes the selected journey."""
        df = _make_df(_make_journey(dep_offset_mins=5))
        result = decide_wait_or_switch(df, selected_index=0,
                                       weather=_good_weather())
        self.assertIsNotNone(result["selected_journey"])
        self.assertEqual(result["selected_journey"]["index"], 0)

    def test_wait_reasons_list_is_non_empty(self):
        df = _make_df(_make_journey(dep_offset_mins=10))
        result = decide_wait_or_switch(df, selected_index=0)
        self.assertIsInstance(result["reasons"], list)
        self.assertGreater(len(result["reasons"]), 0)

    def test_wait_data_limitations_present(self):
        df = _make_df(_make_journey(dep_offset_mins=10))
        result = decide_wait_or_switch(df, selected_index=0)
        self.assertIsInstance(result["data_limitations"], list)
        self.assertGreater(len(result["data_limitations"]), 0)

    def test_wait_thresholds_echoed_in_result(self):
        df = _make_df(_make_journey(dep_offset_mins=10))
        result = decide_wait_or_switch(df, selected_index=0,
                                       max_wait_mins=25.0,
                                       min_improvement_mins=8.0)
        t = result["thresholds_used"]
        self.assertEqual(t["max_wait_mins"], 25.0)
        self.assertEqual(t["min_improvement_mins"], 8.0)

    def test_wait_alternative_infeasible_is_ignored(self):
        """Alt with departure_passed=True is not feasible; must be ignored."""
        selected = _make_journey(dep_offset_mins=10, duration_mins=50)
        # Alt departed 25 min ago; arrival still 15 min away (departed status)
        alt = _make_journey(dep_offset_mins=-25, duration_mins=40)
        df = _make_df(selected, alt)
        result = decide_wait_or_switch(df, selected_index=0,
                                       min_improvement_mins=10.0)
        # Alt is not feasible; no qualifying switch candidate.
        self.assertEqual(result["action"], ACTION_WAIT)
        self.assertIsNone(result["best_alternative"])


# ---------------------------------------------------------------------------
# TEST 2 — SWITCH: alternative offers meaningful improvement
# ---------------------------------------------------------------------------

class TestSwitchRecommendation(unittest.TestCase):
    """Engine recommends SWITCH when a better feasible alternative exists."""

    def test_switch_on_arrival_improvement(self):
        """Alt arrives 20 min earlier (threshold 10) → SWITCH."""
        selected = _make_journey(dep_offset_mins=15, duration_mins=60,
                                 route_details="Route A")
        alt      = _make_journey(dep_offset_mins=10, duration_mins=40,
                                 route_details="Route B")
        # selected arrival = NOW+75, alt arrival = NOW+50 → 25 min improvement
        df = _make_df(selected, alt)
        result = decide_wait_or_switch(df, selected_index=0,
                                       min_improvement_mins=10.0,
                                       weather=_good_weather())
        self.assertEqual(result["action"], ACTION_SWITCH)

    def test_switch_best_alternative_populated(self):
        """best_alternative is present and correctly identified on SWITCH."""
        selected = _make_journey(dep_offset_mins=5,  duration_mins=60)
        alt      = _make_journey(dep_offset_mins=3,  duration_mins=35)
        df = _make_df(selected, alt)
        result = decide_wait_or_switch(df, selected_index=0,
                                       min_improvement_mins=10.0)
        self.assertEqual(result["action"], ACTION_SWITCH)
        self.assertIsNotNone(result["best_alternative"])
        self.assertEqual(result["best_alternative"]["index"], 1)

    def test_switch_improvement_reported_accurately(self):
        """arrival_improvement_mins in best_alternative matches actual diff."""
        selected = _make_journey(dep_offset_mins=10, duration_mins=60)
        alt      = _make_journey(dep_offset_mins=5,  duration_mins=35)
        # selected arrival = NOW+70, alt arrival = NOW+40 → 30 min improvement
        df = _make_df(selected, alt)
        result = decide_wait_or_switch(df, selected_index=0,
                                       min_improvement_mins=10.0)
        improvement = result["best_alternative"]["arrival_improvement_mins"]
        self.assertAlmostEqual(improvement, 30.0, places=0)

    def test_switch_on_long_wait_with_sooner_alternative(self):
        """
        Selected departs in 40 min (> max_wait_mins=30), and alt departs
        in 8 min with arrival ≥ min_improvement_mins earlier → SWITCH.
        """
        selected = _make_journey(dep_offset_mins=40, duration_mins=45)
        # alt: dep in 8 min, arrives 15 min before selected
        alt      = _make_journey(dep_offset_mins=8,  duration_mins=37)
        df = _make_df(selected, alt)
        result = decide_wait_or_switch(df, selected_index=0,
                                       max_wait_mins=30.0,
                                       min_improvement_mins=10.0)
        self.assertEqual(result["action"], ACTION_SWITCH)

    def test_switch_picks_earliest_arriving_alternative(self):
        """When two alts qualify, engine picks the one arriving first."""
        selected = _make_journey(dep_offset_mins=5, duration_mins=60,
                                 route_details="Slow")
        alt_ok   = _make_journey(dep_offset_mins=5, duration_mins=35,
                                 route_details="Fast")       # arrives NOW+40
        alt_best = _make_journey(dep_offset_mins=5, duration_mins=25,
                                 route_details="Faster")     # arrives NOW+30
        df = _make_df(selected, alt_ok, alt_best)
        result = decide_wait_or_switch(df, selected_index=0,
                                       min_improvement_mins=10.0)
        self.assertEqual(result["action"], ACTION_SWITCH)
        # Faster (index 2) should win.
        self.assertEqual(result["best_alternative"]["index"], 2)

    def test_switch_reasons_non_empty(self):
        selected = _make_journey(dep_offset_mins=10, duration_mins=60)
        alt      = _make_journey(dep_offset_mins=5,  duration_mins=35)
        df = _make_df(selected, alt)
        result = decide_wait_or_switch(df, selected_index=0,
                                       min_improvement_mins=10.0)
        self.assertGreater(len(result["reasons"]), 0)

    def test_switch_selects_non_zero_index(self):
        """selected_index=1 is correctly used as the reference journey."""
        alt      = _make_journey(dep_offset_mins=5,  duration_mins=35,
                                 route_details="Better")   # row 0
        selected = _make_journey(dep_offset_mins=10, duration_mins=60,
                                 route_details="Worse")    # row 1
        df = _make_df(alt, selected)
        result = decide_wait_or_switch(df, selected_index=1,
                                       min_improvement_mins=10.0)
        self.assertEqual(result["action"], ACTION_SWITCH)
        self.assertEqual(result["selected_journey"]["index"], 1)
        self.assertEqual(result["best_alternative"]["index"], 0)


# ---------------------------------------------------------------------------
# TEST 3 — INSUFFICIENT_DATA: departure passed, live data unavailable
# ---------------------------------------------------------------------------

class TestDepartedUncertainty(unittest.TestCase):
    """
    When the selected journey's scheduled departure has passed more than
    departed_uncertainty_mins ago and arrival is still ahead, the engine
    cannot determine bus status → INSUFFICIENT_DATA.
    """

    def test_insufficient_data_when_long_departed(self):
        """Departure 30 min ago (> 20 min threshold), arrival still 10 min away."""
        row = _make_journey(dep_offset_mins=-30, duration_mins=40)
        df  = _make_df(row)
        result = decide_wait_or_switch(
            df, selected_index=0, departed_uncertainty_mins=20.0
        )
        self.assertEqual(result["action"], ACTION_INSUFFICIENT)

    def test_insufficient_data_reason_mentions_no_live_data(self):
        row = _make_journey(dep_offset_mins=-25, duration_mins=40)
        df  = _make_df(row)
        result = decide_wait_or_switch(
            df, selected_index=0, departed_uncertainty_mins=20.0
        )
        combined = " ".join(result["reasons"]).lower()
        self.assertTrue(
            "live" in combined or "real-time" in combined or "tracking" in combined,
            msg=f"Expected live/real-time/tracking in reasons: {result['reasons']}"
        )

    def test_uncertainty_note_present_when_departed(self):
        row = _make_journey(dep_offset_mins=-25, duration_mins=40)
        df  = _make_df(row)
        result = decide_wait_or_switch(
            df, selected_index=0, departed_uncertainty_mins=20.0
        )
        self.assertIsNotNone(result["uncertainty_note"])

    def test_recent_departure_does_not_trigger_insufficient(self):
        """
        Departure only 5 min ago (< 20 min threshold) — engine should still
        attempt a recommendation rather than returning INSUFFICIENT_DATA.
        """
        row = _make_journey(dep_offset_mins=-5, duration_mins=40)
        df  = _make_df(row)
        result = decide_wait_or_switch(
            df, selected_index=0, departed_uncertainty_mins=20.0
        )
        # Should be WAIT or SWITCH, not INSUFFICIENT_DATA.
        self.assertIn(result["action"], {ACTION_WAIT, ACTION_SWITCH})

    def test_completed_journey_is_insufficient(self):
        """Arrival time has passed → INSUFFICIENT_DATA."""
        row = _make_journey(dep_offset_mins=-60, duration_mins=30)
        # dep_offset=-60, duration=30 → arrival at NOW-30 → completed
        df  = _make_df(row)
        result = decide_wait_or_switch(df, selected_index=0)
        self.assertEqual(result["action"], ACTION_INSUFFICIENT)

    def test_unknown_status_is_insufficient(self):
        """scheduled_status='unknown' → INSUFFICIENT_DATA."""
        row = _make_journey(dep_offset_mins=10, duration_mins=40,
                            force_status="unknown")
        df  = _make_df(row)
        result = decide_wait_or_switch(df, selected_index=0)
        self.assertEqual(result["action"], ACTION_INSUFFICIENT)


# ---------------------------------------------------------------------------
# TEST 4 — No alternative journeys available
# ---------------------------------------------------------------------------

class TestNoAlternatives(unittest.TestCase):
    """Single journey in the DataFrame; no alternative to switch to."""

    def test_wait_when_only_one_journey(self):
        df = _make_df(_make_journey(dep_offset_mins=10))
        result = decide_wait_or_switch(df, selected_index=0)
        self.assertEqual(result["action"], ACTION_WAIT)
        self.assertIsNone(result["best_alternative"])

    def test_no_alternative_reason_explains_situation(self):
        df = _make_df(_make_journey(dep_offset_mins=10))
        result = decide_wait_or_switch(df, selected_index=0)
        combined = " ".join(result["reasons"]).lower()
        self.assertIn("alternative", combined)

    def test_multiple_infeasible_alts_still_no_switch(self):
        """All alternatives have passed; still no feasible switch."""
        selected = _make_journey(dep_offset_mins=10)
        past1    = _make_journey(dep_offset_mins=-50, duration_mins=30)
        past2    = _make_journey(dep_offset_mins=-40, duration_mins=25)
        df = _make_df(selected, past1, past2)
        result = decide_wait_or_switch(df, selected_index=0,
                                       min_improvement_mins=10.0)
        self.assertEqual(result["action"], ACTION_WAIT)
        self.assertIsNone(result["best_alternative"])


# ---------------------------------------------------------------------------
# TEST 5 — Empty journey results
# ---------------------------------------------------------------------------

class TestEmptyJourneys(unittest.TestCase):
    """Empty DataFrame must produce INSUFFICIENT_DATA, not an exception."""

    def _empty_df(self):
        """Empty DataFrame with all required columns."""
        return pd.DataFrame(columns=ALL_COLS)

    def test_empty_df_returns_insufficient(self):
        result = decide_wait_or_switch(self._empty_df(), selected_index=0)
        self.assertEqual(result["action"], ACTION_INSUFFICIENT)

    def test_none_input_returns_insufficient(self):
        result = decide_wait_or_switch(None, selected_index=0)
        self.assertEqual(result["action"], ACTION_INSUFFICIENT)

    def test_non_dataframe_returns_insufficient(self):
        result = decide_wait_or_switch([], selected_index=0)
        self.assertEqual(result["action"], ACTION_INSUFFICIENT)

    def test_empty_df_has_reason(self):
        result = decide_wait_or_switch(self._empty_df(), selected_index=0)
        self.assertIsInstance(result["reasons"], list)
        self.assertGreater(len(result["reasons"]), 0)

    def test_empty_df_selected_journey_is_none(self):
        result = decide_wait_or_switch(self._empty_df(), selected_index=0)
        self.assertIsNone(result["selected_journey"])

    def test_out_of_range_index_returns_insufficient(self):
        df = _make_df(_make_journey(dep_offset_mins=10))
        result = decide_wait_or_switch(df, selected_index=5)
        self.assertEqual(result["action"], ACTION_INSUFFICIENT)

    def test_negative_index_returns_insufficient(self):
        df = _make_df(_make_journey(dep_offset_mins=10))
        result = decide_wait_or_switch(df, selected_index=-1)
        self.assertEqual(result["action"], ACTION_INSUFFICIENT)

    def test_missing_eta_columns_returns_insufficient(self):
        """DataFrame missing ETA enrichment columns → INSUFFICIENT_DATA."""
        df = pd.DataFrame([{
            "journey_type": "direct",
            "departure_datetime": NOW + timedelta(minutes=10),
            "arrival_datetime":   NOW + timedelta(minutes=50),
            "journey_minutes":    40.0,
            "route_details":      "Route X",
        }])
        result = decide_wait_or_switch(df, selected_index=0)
        self.assertEqual(result["action"], ACTION_INSUFFICIENT)


# ---------------------------------------------------------------------------
# TEST 6 — Weather API failure
# ---------------------------------------------------------------------------

class TestWeatherAPIFailure(unittest.TestCase):
    """
    When weather data is unavailable or failed, the engine must still
    return a journey recommendation and must not fabricate weather readings.
    """

    def test_weather_failure_does_not_crash(self):
        df = _make_df(_make_journey(dep_offset_mins=10))
        result = decide_wait_or_switch(df, selected_index=0,
                                       weather=_failed_weather("timeout"))
        self.assertIn(result["action"], {ACTION_WAIT, ACTION_SWITCH,
                                         ACTION_INSUFFICIENT})

    def test_weather_failure_marks_unavailable(self):
        df = _make_df(_make_journey(dep_offset_mins=10))
        result = decide_wait_or_switch(df, selected_index=0,
                                       weather=_failed_weather("connection"))
        self.assertFalse(result["weather_context"]["available"])

    def test_weather_none_marks_unavailable(self):
        df = _make_df(_make_journey(dep_offset_mins=10))
        result = decide_wait_or_switch(df, selected_index=0, weather=None)
        self.assertFalse(result["weather_context"]["available"])

    def test_weather_failure_risk_level_is_none(self):
        df = _make_df(_make_journey(dep_offset_mins=10))
        result = decide_wait_or_switch(df, selected_index=0,
                                       weather=_failed_weather())
        self.assertIsNone(result["weather_context"]["risk_level"])

    def test_weather_failure_disclaimer_mentions_unavailable(self):
        df = _make_df(_make_journey(dep_offset_mins=10))
        result = decide_wait_or_switch(df, selected_index=0,
                                       weather=_failed_weather())
        disc = result["weather_context"]["risk_disclaimer"].lower()
        self.assertIn("unavailable", disc)

    def test_journey_decision_unaffected_by_weather_failure(self):
        """
        SWITCH decision based on journey improvement must still work even
        when weather data fails.
        """
        selected = _make_journey(dep_offset_mins=10, duration_mins=60)
        alt      = _make_journey(dep_offset_mins=5,  duration_mins=35)
        df = _make_df(selected, alt)
        result = decide_wait_or_switch(df, selected_index=0,
                                       weather=_failed_weather(),
                                       min_improvement_mins=10.0)
        self.assertEqual(result["action"], ACTION_SWITCH)


# ---------------------------------------------------------------------------
# TEST 7 — High weather risk with uncertainty explanation
# ---------------------------------------------------------------------------

class TestHighWeatherRisk(unittest.TestCase):
    """
    High weather risk must be reflected in the explanation without altering
    journey times or forcing a SWITCH on its own.
    """

    def test_high_risk_weather_included_in_reasons(self):
        df = _make_df(_make_journey(dep_offset_mins=10))
        result = decide_wait_or_switch(df, selected_index=0,
                                       weather=_good_weather("high"))
        combined = " ".join(result["reasons"]).lower()
        self.assertIn("high", combined)

    def test_high_risk_disclaimer_present_in_context(self):
        df = _make_df(_make_journey(dep_offset_mins=10))
        result = decide_wait_or_switch(df, selected_index=0,
                                       weather=_good_weather("high"))
        disc = result["weather_context"]["risk_disclaimer"].lower()
        self.assertIn("does not indicate bus delays", disc)

    def test_high_risk_alone_does_not_force_switch(self):
        """
        High weather risk must NOT by itself change WAIT to SWITCH.
        Journey schedule determines the action; weather is context only.
        """
        # Single journey, no alternatives.
        df = _make_df(_make_journey(dep_offset_mins=10))
        result = decide_wait_or_switch(df, selected_index=0,
                                       weather=_good_weather("high"))
        self.assertEqual(result["action"], ACTION_WAIT)

    def test_high_risk_does_not_alter_journey_minutes(self):
        """Weather must not modify the journey_minutes in the returned summary."""
        df = _make_df(_make_journey(dep_offset_mins=10, duration_mins=40))
        result = decide_wait_or_switch(df, selected_index=0,
                                       weather=_good_weather("high"))
        reported = result["selected_journey"]["summary"]["journey_minutes"]
        self.assertAlmostEqual(reported, 40.0, places=1)

    def test_high_risk_weather_context_risk_level_is_high(self):
        df = _make_df(_make_journey(dep_offset_mins=10))
        result = decide_wait_or_switch(df, selected_index=0,
                                       weather=_good_weather("high"))
        self.assertEqual(result["weather_context"]["risk_level"], "high")

    def test_moderate_risk_weather_included_in_reasons(self):
        df = _make_df(_make_journey(dep_offset_mins=10))
        result = decide_wait_or_switch(df, selected_index=0,
                                       weather=_good_weather("moderate"))
        combined = " ".join(result["reasons"]).lower()
        self.assertIn("moderate", combined)

    def test_low_risk_weather_not_in_reasons(self):
        """Low-risk weather is not worth mentioning in reasons."""
        df = _make_df(_make_journey(dep_offset_mins=10))
        result = decide_wait_or_switch(df, selected_index=0,
                                       weather=_good_weather("low"))
        combined = " ".join(result["reasons"]).lower()
        # Low risk should not appear as a named concern.
        self.assertNotIn("risk is low", combined)


# ---------------------------------------------------------------------------
# TEST 8 — Invalid or incomplete journey data
# ---------------------------------------------------------------------------

class TestInvalidJourneyData(unittest.TestCase):
    """Malformed or incomplete rows must not raise exceptions."""

    def test_string_instead_of_df_returns_insufficient(self):
        result = decide_wait_or_switch("not a dataframe", selected_index=0)
        self.assertEqual(result["action"], ACTION_INSUFFICIENT)

    def test_dict_instead_of_df_returns_insufficient(self):
        result = decide_wait_or_switch({"key": "value"}, selected_index=0)
        self.assertEqual(result["action"], ACTION_INSUFFICIENT)

    def test_df_with_none_arrival_handled(self):
        """None arrival_datetime is handled without crash."""
        row = _make_journey(dep_offset_mins=10, duration_mins=40)
        row["arrival_datetime"] = None
        df = _make_df(row)
        # May return any valid action; must not raise.
        result = decide_wait_or_switch(df, selected_index=0)
        self.assertIn(result["action"],
                      {ACTION_WAIT, ACTION_SWITCH, ACTION_INSUFFICIENT})

    def test_df_with_none_mins_to_departure_handled(self):
        """None mins_to_departure is handled without crash."""
        row = _make_journey(dep_offset_mins=10)
        row["mins_to_departure"] = None
        df = _make_df(row)
        result = decide_wait_or_switch(df, selected_index=0)
        self.assertIn(result["action"],
                      {ACTION_WAIT, ACTION_SWITCH, ACTION_INSUFFICIENT})

    def test_result_always_has_required_keys(self):
        """Every result dict must contain the documented top-level keys."""
        required_keys = {
            "action", "selected_journey", "best_alternative",
            "reasons", "uncertainty_note", "weather_context",
            "thresholds_used", "data_limitations",
        }
        cases = [
            (None, 0),
            (_make_df(_make_journey(dep_offset_mins=10)), 0),
            (_make_df(_make_journey(dep_offset_mins=10)), 99),
            (pd.DataFrame(columns=ALL_COLS), 0),
        ]
        for df, idx in cases:
            with self.subTest(df=type(df).__name__, idx=idx):
                result = decide_wait_or_switch(df, selected_index=idx)
                self.assertEqual(required_keys, required_keys & set(result.keys()),
                                 msg=f"Missing keys in result: {result.keys()}")

    def test_weather_context_always_present(self):
        """weather_context key is present in all outcomes."""
        result = decide_wait_or_switch(None, selected_index=0,
                                       weather=_failed_weather())
        self.assertIn("weather_context", result)
        self.assertIn("available", result["weather_context"])

    def test_data_limitations_always_present(self):
        """data_limitations is always a list, even on error paths."""
        result = decide_wait_or_switch(None, selected_index=0)
        self.assertIsInstance(result["data_limitations"], list)


# ---------------------------------------------------------------------------
# TEST — Configurable thresholds are respected
# ---------------------------------------------------------------------------

class TestConfigurableThresholds(unittest.TestCase):
    """Engine uses the threshold values passed, not hidden constants."""

    def test_custom_min_improvement_respected(self):
        """With min_improvement_mins=5, a 7-min saving triggers SWITCH."""
        selected = _make_journey(dep_offset_mins=10, duration_mins=50)
        alt      = _make_journey(dep_offset_mins=8,  duration_mins=43)
        # improvement = 50-10 → arr NOW+60 vs 8+43 → arr NOW+51 → 9 min saving
        df = _make_df(selected, alt)
        result_strict = decide_wait_or_switch(df, selected_index=0,
                                              min_improvement_mins=10.0)
        result_loose  = decide_wait_or_switch(df, selected_index=0,
                                              min_improvement_mins=5.0)
        self.assertEqual(result_strict["action"], ACTION_WAIT)
        self.assertEqual(result_loose["action"],  ACTION_SWITCH)

    def test_custom_departed_uncertainty_respected(self):
        """departed_uncertainty_mins=10: dep 15 min ago → INSUFFICIENT."""
        row = _make_journey(dep_offset_mins=-15, duration_mins=40)
        df  = _make_df(row)
        result_tight = decide_wait_or_switch(df, selected_index=0,
                                             departed_uncertainty_mins=10.0)
        result_loose = decide_wait_or_switch(df, selected_index=0,
                                             departed_uncertainty_mins=20.0)
        self.assertEqual(result_tight["action"], ACTION_INSUFFICIENT)
        # 15 min < 20 min threshold → not INSUFFICIENT (WAIT or SWITCH)
        self.assertIn(result_loose["action"], {ACTION_WAIT, ACTION_SWITCH})

    def test_custom_max_wait_respected(self):
        """
        Selected departs in 20 min.  max_wait_mins=15 means 20 > 15 so
        an earlier-departing alternative should trigger SWITCH.
        """
        selected = _make_journey(dep_offset_mins=20, duration_mins=45)
        alt      = _make_journey(dep_offset_mins=5,  duration_mins=30)
        # improvement = (20+45) - (5+30) = 65-35 = 30 min → qualifies
        df = _make_df(selected, alt)
        result = decide_wait_or_switch(df, selected_index=0,
                                       max_wait_mins=15.0,
                                       min_improvement_mins=10.0)
        self.assertEqual(result["action"], ACTION_SWITCH)


# ---------------------------------------------------------------------------

if __name__ == "__main__":
    unittest.main(verbosity=2)
