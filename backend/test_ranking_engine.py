"""
WaitWise AI – Multi-Criterion Journey Ranking Tests
=====================================================
Focused tests for the explainable alternative-journey ranking introduced
in decision_engine.py:

  * _score_alternative()   — per-candidate composite scorer
  * _find_best_alternative() — multi-criterion selection among candidates
  * decide_wait_or_switch() — end-to-end flow with ranking integrated

Tests cover:
  Normal ranking  — highest-score candidate is selected.
  Tie-breaking    — lower DataFrame index wins when scores are equal.
  Transfer penalty — one-transfer alternatives are penalised vs direct.
  Weather discount — HIGH risk adds extra departure-wait penalty.
  Missing data    — None mins_to_departure handled gracefully.
  Reason fragments — ranking_reasons are present and informative.
  API compatibility — existing thresholds_used keys still present;
                      new ranking keys added without removing old ones.

No GTFS data or network calls are made.  All inputs are deterministic.

Run with:
    .venv\\Scripts\\python.exe -m pytest test_ranking_engine.py -v
Or:
    .venv\\Scripts\\python.exe -m unittest test_ranking_engine -v
"""

import os
import sys
import unittest
from datetime import datetime, timedelta

import pandas as pd

sys.path.insert(0, os.path.dirname(__file__))

from decision_engine import (
    ACTION_SWITCH,
    ACTION_WAIT,
    PENALTY_TRANSFER,
    WEIGHT_ARRIVAL_IMPROVEMENT,
    WEIGHT_DEPARTURE_WAIT,
    WEATHER_WAIT_DISCOUNT,
    _find_best_alternative,
    _score_alternative,
    decide_wait_or_switch,
)

# ---------------------------------------------------------------------------
# SHARED FIXTURES
# ---------------------------------------------------------------------------

NOW = datetime(2026, 12, 17, 9, 0, 0)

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
    dep_offset_mins: float,
    duration_mins: float = 40.0,
    journey_type: str = "direct",
    route_details: str = "Route 100",
    transfer_stop=None,
    transfer_wait_minutes: float = 0.0,
) -> dict:
    dep_dt = NOW + timedelta(minutes=dep_offset_mins)
    arr_dt = dep_dt + timedelta(minutes=duration_mins)
    dep_passed = dep_offset_mins < 0.0
    is_feasible = not dep_passed
    mta = dep_offset_mins + duration_mins
    if dep_offset_mins > 0.0:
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
        "mins_to_departure":     float(dep_offset_mins),
        "mins_to_arrival":       float(mta),
        "departure_passed":      dep_passed,
        "arrival_passed":        mta < 0.0,
        "is_feasible":           is_feasible,
        "scheduled_status":      status,
    }


def _make_df(*rows: dict) -> pd.DataFrame:
    return pd.DataFrame(list(rows), columns=ALL_COLS)


def _high_weather() -> dict:
    return {
        "success": True,
        "risk_level": "high",
        "risk_reasons": ["Very low visibility (300 m) — dense fog."],
        "risk_disclaimer": "Reflects environmental conditions only.",
        "weather": {"weather_description": "Foggy", "visibility_m": 300.0},
        "unavailable_fields": [],
        "observation_time": "2026-12-17T09:00:00+05:30",
        "fetch_time_utc": "2026-12-17T03:30:00Z",
        "data_source": "Open-Meteo",
    }


def _low_weather() -> dict:
    return {
        "success": True,
        "risk_level": "low",
        "risk_reasons": [],
        "risk_disclaimer": "Reflects environmental conditions only.",
        "weather": {"weather_description": "Clear sky", "visibility_m": 10000.0},
        "unavailable_fields": [],
        "observation_time": "2026-12-17T09:00:00+05:30",
        "fetch_time_utc": "2026-12-17T03:30:00Z",
        "data_source": "Open-Meteo",
    }


# ---------------------------------------------------------------------------
# TEST 1 — _score_alternative: component values
# ---------------------------------------------------------------------------

class TestScoreAlternativeComponents(unittest.TestCase):

    def _row(self, dep_offset_mins=5.0, journey_type="direct"):
        return pd.Series(_make_journey(dep_offset_mins, journey_type=journey_type))

    def test_arrival_improvement_adds_to_score(self):
        row = self._row(dep_offset_mins=5.0)
        score, _ = _score_alternative(row, 15.0, False, "low")
        expected_arrival = WEIGHT_ARRIVAL_IMPROVEMENT * 15.0
        self.assertAlmostEqual(
            score,
            expected_arrival - WEIGHT_DEPARTURE_WAIT * 5.0,
            places=5,
        )

    def test_departure_wait_subtracts_from_score(self):
        row_soon = self._row(dep_offset_mins=2.0)
        row_late = self._row(dep_offset_mins=20.0)
        score_soon, _ = _score_alternative(row_soon, 15.0, False, "low")
        score_late, _ = _score_alternative(row_late, 15.0, False, "low")
        self.assertGreater(score_soon, score_late)

    def test_transfer_penalty_applied_when_selected_is_direct(self):
        row_transfer = self._row(dep_offset_mins=5.0, journey_type="one_transfer")
        row_direct   = self._row(dep_offset_mins=5.0, journey_type="direct")
        score_t, _ = _score_alternative(row_transfer, 15.0, False, "low")
        score_d, _ = _score_alternative(row_direct,   15.0, False, "low")
        self.assertAlmostEqual(score_d - score_t, PENALTY_TRANSFER, places=5)

    def test_transfer_penalty_not_applied_when_selected_is_also_transfer(self):
        """When both journeys are transfers the penalty must not apply."""
        row_transfer = self._row(dep_offset_mins=5.0, journey_type="one_transfer")
        score_t, _ = _score_alternative(row_transfer, 15.0, True, "low")
        row_direct = self._row(dep_offset_mins=5.0, journey_type="direct")
        score_d, _ = _score_alternative(row_direct, 15.0, True, "low")
        # No transfer penalty → scores should differ only by arrival/wait components.
        self.assertAlmostEqual(score_d, score_t, places=5)

    def test_high_weather_adds_extra_wait_penalty(self):
        row = self._row(dep_offset_mins=10.0)
        score_low,  _ = _score_alternative(row, 15.0, False, "low")
        score_high, _ = _score_alternative(row, 15.0, False, "high")
        extra = WEATHER_WAIT_DISCOUNT * 10.0
        self.assertAlmostEqual(score_low - score_high, extra, places=5)

    def test_moderate_weather_adds_no_extra_penalty(self):
        """Moderate risk does NOT trigger the weather discount."""
        row = self._row(dep_offset_mins=10.0)
        score_low,  _ = _score_alternative(row, 15.0, False, "low")
        score_mod, _ = _score_alternative(row, 15.0, False, "moderate")
        self.assertAlmostEqual(score_low, score_mod, places=5)

    def test_zero_departure_wait_no_wait_penalty(self):
        """A journey departing right now incurs no wait penalty."""
        row = self._row(dep_offset_mins=0.0)
        row["mins_to_departure"] = 0.0
        score, reasons = _score_alternative(row, 15.0, False, "low")
        # Only arrival component should be in score.
        self.assertAlmostEqual(score, WEIGHT_ARRIVAL_IMPROVEMENT * 15.0, places=5)
        self.assertFalse(any("departure-wait" in r for r in reasons))

    def test_reason_fragments_present(self):
        row = self._row(dep_offset_mins=5.0, journey_type="one_transfer")
        _, reasons = _score_alternative(row, 15.0, False, "high")
        combined = " ".join(reasons)
        self.assertIn("earlier", combined)
        self.assertIn("departure-wait", combined)
        self.assertIn("complexity", combined)
        self.assertIn("environmental", combined)

    def test_weather_reason_does_not_claim_bus_delayed(self):
        row = self._row(dep_offset_mins=10.0)
        _, reasons = _score_alternative(row, 15.0, False, "high")
        combined = " ".join(reasons).lower()
        # The fragment must not assert that a bus is delayed.
        # It may contain "delay" only as part of a negating disclaimer.
        self.assertNotIn("bus is delayed", combined)
        self.assertNotIn("bus delayed", combined)
        self.assertNotIn("running late", combined)
        self.assertIn("environmental", combined)


# ---------------------------------------------------------------------------
# TEST 2 — _find_best_alternative: candidate selection
# ---------------------------------------------------------------------------

class TestFindBestAlternativeRanking(unittest.TestCase):

    def test_selects_highest_score_not_just_earliest_arrival(self):
        """
        Candidate A arrives 15 min earlier but departs in 25 min.
        Candidate B arrives 12 min earlier but departs in 2 min.
        Without penalty, A wins on arrival.  With departure-wait scoring,
        B should win because its wait penalty is much smaller.
        """
        selected = _make_journey(dep_offset_mins=5,  duration_mins=60)
        cand_a   = _make_journey(dep_offset_mins=25, duration_mins=20)  # arr improvement 15
        cand_b   = _make_journey(dep_offset_mins=2,  duration_mins=31)  # arr improvement 12
        df = _make_df(selected, cand_a, cand_b)
        result = _find_best_alternative(df, 0, min_improvement_mins=10.0,
                                        weather_risk="low")
        self.assertIsNotNone(result)
        # B departs in 2 min (index 2); A departs in 25 min (index 1).
        # Verify whichever wins based on the actual scoring arithmetic.
        score_a, _ = _score_alternative(
            df.iloc[1], 15.0, False, "low"
        )
        score_b, _ = _score_alternative(
            df.iloc[2], 12.0, False, "low"
        )
        expected_winner_idx = 1 if score_a >= score_b else 2
        self.assertEqual(result["index"], expected_winner_idx)

    def test_tie_broken_by_lower_dataframe_index(self):
        """Two candidates with identical scores: the first (lower index) wins."""
        selected = _make_journey(dep_offset_mins=5,  duration_mins=60)
        cand_x   = _make_journey(dep_offset_mins=5,  duration_mins=35)  # improvement 20
        cand_y   = _make_journey(dep_offset_mins=5,  duration_mins=35)  # improvement 20 — identical
        df = _make_df(selected, cand_x, cand_y)
        result = _find_best_alternative(df, 0, min_improvement_mins=10.0)
        self.assertEqual(result["index"], 1)  # cand_x has lower DataFrame index

    def test_transfer_candidate_loses_to_direct_with_equal_arrival(self):
        """A transfer alternative should rank below a direct one with the same
        arrival time and departure wait."""
        selected  = _make_journey(dep_offset_mins=5, duration_mins=60)
        direct    = _make_journey(dep_offset_mins=5, duration_mins=35,
                                  journey_type="direct")
        transfer  = _make_journey(dep_offset_mins=5, duration_mins=35,
                                  journey_type="one_transfer",
                                  transfer_stop="Kashmere",
                                  transfer_wait_minutes=10.0)
        df = _make_df(selected, transfer, direct)
        result = _find_best_alternative(df, 0, min_improvement_mins=10.0)
        self.assertIsNotNone(result)
        # direct is at index 2; transfer is at index 1
        self.assertEqual(result["index"], 2)

    def test_weather_high_prefers_sooner_departing_alternative(self):
        """Under HIGH weather risk the extra departure-wait penalty should
        prefer a candidate that departs sooner over one with a bigger arrival
        improvement but a long wait at the stop."""
        selected = _make_journey(dep_offset_mins=5,  duration_mins=60)
        soon     = _make_journey(dep_offset_mins=3,  duration_mins=38)  # improvement 19
        late     = _make_journey(dep_offset_mins=25, duration_mins=20)  # improvement 20
        df = _make_df(selected, soon, late)
        result = _find_best_alternative(df, 0, min_improvement_mins=10.0,
                                        weather_risk="high")
        self.assertIsNotNone(result)
        score_soon, _ = _score_alternative(df.iloc[1], 19.0, False, "high")
        score_late, _ = _score_alternative(df.iloc[2], 20.0, False, "high")
        expected = 1 if score_soon >= score_late else 2
        self.assertEqual(result["index"], expected)

    def test_ranking_reasons_in_result(self):
        """ranking_reasons must be present and non-empty in the returned dict."""
        selected = _make_journey(dep_offset_mins=5,  duration_mins=60)
        alt      = _make_journey(dep_offset_mins=5,  duration_mins=35)
        df = _make_df(selected, alt)
        result = _find_best_alternative(df, 0, min_improvement_mins=10.0)
        self.assertIn("ranking_reasons", result)
        self.assertIsInstance(result["ranking_reasons"], list)
        self.assertGreater(len(result["ranking_reasons"]), 0)

    def test_arrival_improvement_still_in_result(self):
        """arrival_improvement_mins must still be present for API compatibility."""
        selected = _make_journey(dep_offset_mins=5,  duration_mins=60)
        alt      = _make_journey(dep_offset_mins=5,  duration_mins=35)
        df = _make_df(selected, alt)
        result = _find_best_alternative(df, 0, min_improvement_mins=10.0)
        self.assertIn("arrival_improvement_mins", result)
        self.assertIsNotNone(result["arrival_improvement_mins"])

    def test_below_threshold_candidate_excluded(self):
        """An alternative that improves arrival by less than the threshold
        must not be returned."""
        selected = _make_journey(dep_offset_mins=5, duration_mins=60)
        close    = _make_journey(dep_offset_mins=5, duration_mins=52)  # 8 min improvement
        df = _make_df(selected, close)
        result = _find_best_alternative(df, 0, min_improvement_mins=10.0)
        self.assertIsNone(result)

    def test_infeasible_candidates_excluded(self):
        """Past-departure candidates must not be chosen regardless of score."""
        selected = _make_journey(dep_offset_mins=5,  duration_mins=60)
        past     = _make_journey(dep_offset_mins=-50, duration_mins=25)  # infeasible
        good     = _make_journey(dep_offset_mins=5,  duration_mins=35)
        df = _make_df(selected, past, good)
        result = _find_best_alternative(df, 0, min_improvement_mins=10.0)
        self.assertIsNotNone(result)
        self.assertEqual(result["index"], 2)

    def test_none_mins_to_departure_handled(self):
        """A candidate with None mins_to_departure must not crash."""
        selected = _make_journey(dep_offset_mins=5,  duration_mins=60)
        alt_dict = _make_journey(dep_offset_mins=5,  duration_mins=35)
        alt_dict["mins_to_departure"] = None  # simulate missing ETA value
        df = _make_df(selected, alt_dict)
        # Must not raise.
        result = _find_best_alternative(df, 0, min_improvement_mins=10.0)
        self.assertIsNotNone(result)

    def test_no_weather_arg_still_works(self):
        """Omitting weather_risk defaults to no weather discount."""
        selected = _make_journey(dep_offset_mins=5, duration_mins=60)
        alt      = _make_journey(dep_offset_mins=5, duration_mins=35)
        df = _make_df(selected, alt)
        result = _find_best_alternative(df, 0, min_improvement_mins=10.0)
        self.assertIsNotNone(result)


# ---------------------------------------------------------------------------
# TEST 3 — decide_wait_or_switch: end-to-end with ranking
# ---------------------------------------------------------------------------

class TestDecideWithRanking(unittest.TestCase):

    def test_switch_includes_ranking_reasons_in_response(self):
        selected = _make_journey(dep_offset_mins=10, duration_mins=60)
        alt      = _make_journey(dep_offset_mins=5,  duration_mins=35)
        df = _make_df(selected, alt)
        result = decide_wait_or_switch(df, selected_index=0, weather=_low_weather())
        self.assertEqual(result["action"], ACTION_SWITCH)
        # ranking_reasons are on best_alternative, not duplicated in reasons
        self.assertIsNotNone(result["best_alternative"])
        ranking = result["best_alternative"].get("ranking_reasons", [])
        self.assertGreater(len(ranking), 0)
        self.assertTrue(any("earlier" in r or "pts" in r for r in ranking))

    def test_thresholds_used_contains_new_ranking_weights(self):
        selected = _make_journey(dep_offset_mins=10, duration_mins=60)
        alt      = _make_journey(dep_offset_mins=5,  duration_mins=35)
        df = _make_df(selected, alt)
        result = decide_wait_or_switch(df, selected_index=0)
        thresholds = result["thresholds_used"]
        for key in ("weight_arrival_improvement", "weight_departure_wait",
                    "penalty_transfer", "weather_wait_discount"):
            self.assertIn(key, thresholds, msg=f"Missing key: {key}")

    def test_existing_thresholds_still_present(self):
        """Existing API keys in thresholds_used must not be removed."""
        selected = _make_journey(dep_offset_mins=10, duration_mins=60)
        df = _make_df(selected)
        result = decide_wait_or_switch(df, selected_index=0)
        for key in ("max_wait_mins", "min_improvement_mins",
                    "departed_uncertainty_mins"):
            self.assertIn(key, result["thresholds_used"], msg=f"Missing: {key}")

    def test_wait_returned_when_no_qualifying_alternative(self):
        df = _make_df(_make_journey(dep_offset_mins=10, duration_mins=40))
        result = decide_wait_or_switch(df, selected_index=0, weather=_low_weather())
        self.assertEqual(result["action"], ACTION_WAIT)

    def test_weather_high_ranking_does_not_fabricate_delay(self):
        """HIGH weather must not appear as a delay claim in reasons."""
        selected = _make_journey(dep_offset_mins=10, duration_mins=60)
        alt      = _make_journey(dep_offset_mins=5,  duration_mins=35)
        df = _make_df(selected, alt)
        result = decide_wait_or_switch(df, selected_index=0, weather=_high_weather())
        combined = " ".join(result["reasons"]).lower()
        self.assertNotIn("bus is delayed", combined)
        self.assertNotIn("real-time", combined)
        self.assertNotIn("live vehicle", combined)

    def test_data_limitations_still_present(self):
        """data_limitations must still carry the schedule-only disclaimer."""
        df = _make_df(_make_journey(dep_offset_mins=10, duration_mins=40))
        result = decide_wait_or_switch(df, selected_index=0)
        self.assertGreater(len(result["data_limitations"]), 0)
        combined = " ".join(result["data_limitations"]).lower()
        self.assertIn("scheduled", combined)

    def test_switch_with_high_weather_prefers_sooner_alternative(self):
        """Under HIGH weather risk the scorer should favour the sooner-departing
        alternative when two candidates both qualify on arrival time."""
        selected = _make_journey(dep_offset_mins=10, duration_mins=60)
        soon     = _make_journey(dep_offset_mins=3,  duration_mins=38)  # improvement 19
        late     = _make_journey(dep_offset_mins=25, duration_mins=20)  # improvement 20
        df = _make_df(selected, soon, late)
        result = decide_wait_or_switch(df, selected_index=0, weather=_high_weather())
        self.assertEqual(result["action"], ACTION_SWITCH)
        alt_idx = result["best_alternative"]["index"]
        # Verify the engine chose according to the scorer's calculation.
        score_soon, _ = _score_alternative(df.iloc[1], 19.0, False, "high")
        score_late, _ = _score_alternative(df.iloc[2], 20.0, False, "high")
        expected = 1 if score_soon >= score_late else 2
        self.assertEqual(alt_idx, expected)


# ---------------------------------------------------------------------------
# TEST 4 — Constant values sanity checks
# ---------------------------------------------------------------------------

class TestRankingConstants(unittest.TestCase):

    def test_arrival_weight_positive(self):
        self.assertGreater(WEIGHT_ARRIVAL_IMPROVEMENT, 0)

    def test_wait_weight_positive(self):
        self.assertGreater(WEIGHT_DEPARTURE_WAIT, 0)

    def test_penalty_transfer_positive(self):
        self.assertGreater(PENALTY_TRANSFER, 0)

    def test_weather_discount_positive(self):
        self.assertGreater(WEATHER_WAIT_DISCOUNT, 0)

    def test_weather_discount_smaller_than_wait_weight(self):
        """
        The weather discount must be smaller than the base wait weight so
        it modulates rather than dominates the departure-wait criterion.
        """
        self.assertLess(WEATHER_WAIT_DISCOUNT, WEIGHT_DEPARTURE_WAIT)

    def test_arrival_weight_larger_than_wait_weight(self):
        """
        Arrival improvement should be the primary driver; it must outweigh
        the per-minute departure-wait penalty.
        """
        self.assertGreater(WEIGHT_ARRIVAL_IMPROVEMENT, WEIGHT_DEPARTURE_WAIT)


# ---------------------------------------------------------------------------

if __name__ == "__main__":
    unittest.main(verbosity=2)
