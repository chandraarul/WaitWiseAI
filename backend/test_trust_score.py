"""
WaitWise AI – TrustScore Tests
================================
Tests for backend/trust_score.py.

All reports are constructed in-memory using the exact field names
produced by community_service.submit_report(). No files are read or
written; no community_service functions are called.

Run with:
    .venv\\Scripts\\python.exe -m pytest test_trust_score.py -v
Or:
    .venv\\Scripts\\python.exe -m unittest test_trust_score -v
"""

import os
import sys
import unittest
import uuid
from datetime import datetime, timezone, timedelta

sys.path.insert(0, os.path.dirname(__file__))

from trust_score import (
    BASE_SCORE,
    COMPLETENESS_BONUS,
    CORROBORATION_MAX_POINTS,
    CORROBORATION_POINTS_PER_REPORT,
    FRESHNESS_FULL_MINUTES,
    FRESHNESS_MAX_POINTS,
    FRESHNESS_STALE_MINUTES,
    HIGH_THRESHOLD,
    LOW_THRESHOLD,
    MAX_SCORE,
    calculate_trust_score,
)


# ---------------------------------------------------------------------------
# HELPERS
# ---------------------------------------------------------------------------

def _fmt(dt: datetime) -> str:
    """Format a timezone-aware datetime to the ISO-8601 'Z' format used
    by community_service."""
    return dt.strftime("%Y-%m-%dT%H:%M:%SZ")


def _make_report(
    age_minutes: float = 5.0,
    category: str = "BUS_MISSING",
    route_id: str = "R1",
    stop_id: str = "S1",
    expiry_minutes: float = 90.0,
    report_id: str = None,
) -> dict:
    """
    Build a report dict identical in structure to community_service output.
    age_minutes controls how old the report appears to be right now.
    expiry_minutes controls when it expires relative to now.
    """
    now        = datetime.now(timezone.utc)
    created_at = now - timedelta(minutes=age_minutes)
    expires_at = now + timedelta(minutes=expiry_minutes - age_minutes)
    return {
        "report_id":   report_id or str(uuid.uuid4()),
        "category":    category,
        "route_id":    route_id,
        "stop_id":     stop_id,
        "description": "Test observation.",
        "created_at":  _fmt(created_at),
        "expires_at":  _fmt(expires_at),
        "status":      "active",
        "disclaimer":  "Unverified community observation.",
    }


def _expired_report(**kwargs) -> dict:
    """Return a report whose expires_at is already in the past."""
    r = _make_report(**kwargs)
    past = datetime.now(timezone.utc) - timedelta(minutes=1)
    r["expires_at"] = _fmt(past)
    return r


# ---------------------------------------------------------------------------
# TEST 1 — Fresh single report
# ---------------------------------------------------------------------------

class TestFreshSingleReport(unittest.TestCase):
    """A very recent report with full location data should score well."""

    def setUp(self):
        self.report = _make_report(age_minutes=2)

    def test_success_flag_true(self):
        result = calculate_trust_score(self.report)
        self.assertTrue(result["success"])

    def test_trust_score_in_range(self):
        result = calculate_trust_score(self.report)
        self.assertGreaterEqual(result["trust_score"], 0)
        self.assertLessEqual(result["trust_score"], MAX_SCORE)

    def test_full_freshness_points_for_very_recent_report(self):
        result = calculate_trust_score(self.report)
        self.assertEqual(result["components"]["freshness"], FRESHNESS_MAX_POINTS)

    def test_base_score_present(self):
        result = calculate_trust_score(self.report)
        self.assertEqual(result["components"]["base"], BASE_SCORE)

    def test_completeness_bonus_full_when_both_ids(self):
        result = calculate_trust_score(self.report)
        self.assertEqual(result["components"]["completeness"], COMPLETENESS_BONUS)

    def test_no_corroboration_without_all_reports(self):
        result = calculate_trust_score(self.report)
        self.assertEqual(result["components"]["corroboration"], 0)
        self.assertEqual(result["corroboration"]["corroborating_count"], 0)

    def test_all_top_level_keys_present(self):
        result = calculate_trust_score(self.report)
        for key in ("trust_score", "trust_level", "components", "freshness",
                    "corroboration", "completeness", "factors_increased",
                    "factors_reduced", "explanation", "limitations"):
            self.assertIn(key, result, msg=f"Missing key: {key}")

    def test_report_id_echoed(self):
        result = calculate_trust_score(self.report)
        self.assertEqual(result["report_id"], self.report["report_id"])

    def test_trust_level_is_valid_string(self):
        result = calculate_trust_score(self.report)
        self.assertIn(result["trust_level"], {"low", "moderate", "high"})

    def test_explanation_is_non_empty_string(self):
        result = calculate_trust_score(self.report)
        self.assertIsInstance(result["explanation"], str)
        self.assertGreater(len(result["explanation"]), 10)

    def test_limitations_list_non_empty(self):
        result = calculate_trust_score(self.report)
        self.assertIsInstance(result["limitations"], list)
        self.assertGreater(len(result["limitations"]), 0)

    def test_explanation_says_not_statistical_probability(self):
        result = calculate_trust_score(self.report)
        self.assertIn("not a statistically", result["explanation"].lower()
                      .replace("statistically\ncalibrated", "statistically calibrated")
                      or result["explanation"])


# ---------------------------------------------------------------------------
# TEST 2 — Older report
# ---------------------------------------------------------------------------

class TestOlderReport(unittest.TestCase):
    """A stale report should receive reduced freshness points."""

    def test_stale_report_zero_freshness(self):
        """Report older than FRESHNESS_STALE_MINUTES → 0 freshness points."""
        report = _make_report(age_minutes=FRESHNESS_STALE_MINUTES + 10)
        result = calculate_trust_score(report)
        self.assertEqual(result["components"]["freshness"], 0)

    def test_intermediate_age_partial_freshness(self):
        """Report between full and stale thresholds → partial freshness."""
        midpoint = (FRESHNESS_FULL_MINUTES + FRESHNESS_STALE_MINUTES) / 2
        report = _make_report(age_minutes=midpoint)
        result = calculate_trust_score(report)
        pts = result["components"]["freshness"]
        self.assertGreater(pts, 0)
        self.assertLess(pts, FRESHNESS_MAX_POINTS)

    def test_older_report_scores_less_than_fresh(self):
        fresh_result = calculate_trust_score(_make_report(age_minutes=2))
        stale_result = calculate_trust_score(
            _make_report(age_minutes=FRESHNESS_STALE_MINUTES + 5))
        self.assertGreater(
            fresh_result["trust_score"],
            stale_result["trust_score"],
        )

    def test_stale_report_has_reduced_factor_in_output(self):
        report = _make_report(age_minutes=FRESHNESS_STALE_MINUTES + 10)
        result = calculate_trust_score(report)
        combined = " ".join(result["factors_reduced"]).lower()
        self.assertIn("stale", combined)

    def test_freshness_age_minutes_reported_accurately(self):
        report = _make_report(age_minutes=30)
        result = calculate_trust_score(report)
        age = result["freshness"]["age_minutes"]
        # Allow ±1 minute for execution time.
        self.assertAlmostEqual(age, 30.0, delta=1.0)


# ---------------------------------------------------------------------------
# TEST 3 — Multiple matching reports (corroboration)
# ---------------------------------------------------------------------------

class TestCorroboration(unittest.TestCase):
    """Corroborating reports with the same category+route/stop increase score."""

    def _make_pool(self, n_extra: int, category="BUS_MISSING",
                   route_id="R1", stop_id="S1") -> list:
        """Return a pool: target + n_extra corroborating reports."""
        return [_make_report(age_minutes=5, category=category,
                             route_id=route_id, stop_id=stop_id)
                for _ in range(n_extra + 1)]

    def test_one_corroborating_report_adds_points(self):
        pool = self._make_pool(1)
        result = calculate_trust_score(pool[0], all_reports=pool)
        self.assertEqual(result["corroboration"]["corroborating_count"], 1)
        self.assertEqual(
            result["components"]["corroboration"],
            CORROBORATION_POINTS_PER_REPORT,
        )

    def test_corroboration_capped_at_max(self):
        """Even with many reports, corroboration is capped."""
        n = (CORROBORATION_MAX_POINTS // CORROBORATION_POINTS_PER_REPORT) + 5
        pool = self._make_pool(n)
        result = calculate_trust_score(pool[0], all_reports=pool)
        self.assertEqual(
            result["components"]["corroboration"],
            CORROBORATION_MAX_POINTS,
        )

    def test_total_score_higher_with_corroboration(self):
        pool = self._make_pool(2)
        without = calculate_trust_score(pool[0])
        with_   = calculate_trust_score(pool[0], all_reports=pool)
        self.assertGreater(with_["trust_score"], without["trust_score"])

    def test_corroboration_count_excludes_target_itself(self):
        """The target report must not count as its own corroborator."""
        report = _make_report()
        result = calculate_trust_score(report, all_reports=[report])
        self.assertEqual(result["corroboration"]["corroborating_count"], 0)

    def test_different_category_does_not_corroborate(self):
        target = _make_report(category="BUS_MISSING")
        other  = _make_report(category="CROWDING")
        result = calculate_trust_score(target, all_reports=[target, other])
        self.assertEqual(result["corroboration"]["corroborating_count"], 0)

    def test_different_route_and_stop_does_not_corroborate(self):
        target = _make_report(route_id="R1", stop_id="S1")
        other  = _make_report(route_id="R2", stop_id="S2")
        result = calculate_trust_score(target, all_reports=[target, other])
        self.assertEqual(result["corroboration"]["corroborating_count"], 0)

    def test_same_route_different_stop_corroborates(self):
        """Matching route is sufficient even if stop differs."""
        target = _make_report(route_id="R1", stop_id="S1")
        other  = _make_report(route_id="R1", stop_id="S9")
        result = calculate_trust_score(target, all_reports=[target, other])
        self.assertEqual(result["corroboration"]["corroborating_count"], 1)

    def test_same_stop_different_route_corroborates(self):
        """Matching stop is sufficient even if route differs."""
        target = _make_report(route_id="R1", stop_id="S1")
        other  = _make_report(route_id="R9", stop_id="S1")
        result = calculate_trust_score(target, all_reports=[target, other])
        self.assertEqual(result["corroboration"]["corroborating_count"], 1)

    def test_note_mentions_multiple_reporters_caveat(self):
        """Explanation must note that reports may come from same person."""
        pool = self._make_pool(2)
        result = calculate_trust_score(pool[0], all_reports=pool)
        note = result["corroboration"]["note"].lower()
        self.assertIn("same person", note)


# ---------------------------------------------------------------------------
# TEST 4 — Expired reports
# ---------------------------------------------------------------------------

class TestExpiredReports(unittest.TestCase):
    """Expired reports in all_reports must not increase corroboration."""

    def test_expired_reports_not_counted_in_corroboration(self):
        target  = _make_report(route_id="R1", stop_id="S1")
        expired = _expired_report(route_id="R1", stop_id="S1")
        result  = calculate_trust_score(target, all_reports=[target, expired])
        self.assertEqual(result["corroboration"]["corroborating_count"], 0)

    def test_mix_of_expired_and_active_counts_only_active(self):
        target   = _make_report(route_id="R1", stop_id="S1")
        active   = _make_report(route_id="R1", stop_id="S1")
        expired1 = _expired_report(route_id="R1", stop_id="S1")
        expired2 = _expired_report(route_id="R1", stop_id="S1")
        result   = calculate_trust_score(
            target, all_reports=[target, active, expired1, expired2])
        self.assertEqual(result["corroboration"]["corroborating_count"], 1)

    def test_expired_target_still_gets_a_score(self):
        """An expired target report should still return success=True with a score."""
        expired = _expired_report()
        result  = calculate_trust_score(expired)
        self.assertTrue(result["success"])
        self.assertIn("trust_score", result)

    def test_expired_target_flagged_in_factors_reduced(self):
        expired = _expired_report()
        result  = calculate_trust_score(expired)
        combined = " ".join(result["factors_reduced"]).lower()
        self.assertIn("expired", combined)

    def test_all_expired_all_reports_gives_zero_corroboration(self):
        target   = _make_report(route_id="R1", stop_id="S1")
        expired1 = _expired_report(route_id="R1", stop_id="S1")
        expired2 = _expired_report(route_id="R1", stop_id="S1")
        result   = calculate_trust_score(
            target, all_reports=[target, expired1, expired2])
        self.assertEqual(result["components"]["corroboration"], 0)


# ---------------------------------------------------------------------------
# TEST 5 — Reports for different routes
# ---------------------------------------------------------------------------

class TestDifferentRoutes(unittest.TestCase):

    def test_different_route_no_corroboration(self):
        target = _make_report(route_id="R1", stop_id=None)
        other  = _make_report(route_id="R2", stop_id=None)
        # Null out stop_id on target so only route matters.
        target["stop_id"] = None
        other["stop_id"]  = None
        result = calculate_trust_score(target, all_reports=[target, other])
        self.assertEqual(result["corroboration"]["corroborating_count"], 0)

    def test_same_route_no_stop_corroborates(self):
        target = _make_report(route_id="R1", stop_id=None)
        other  = _make_report(route_id="R1", stop_id=None)
        target["stop_id"] = None
        other["stop_id"]  = None
        result = calculate_trust_score(target, all_reports=[target, other])
        self.assertEqual(result["corroboration"]["corroborating_count"], 1)

    def test_completeness_half_bonus_route_only(self):
        """Only route_id present → half completeness bonus."""
        report = _make_report(route_id="R1", stop_id=None)
        report["stop_id"] = None
        result = calculate_trust_score(report)
        self.assertEqual(result["components"]["completeness"], COMPLETENESS_BONUS // 2)

    def test_missing_stop_in_completeness_missing_fields(self):
        report = _make_report(route_id="R1", stop_id=None)
        report["stop_id"] = None
        result = calculate_trust_score(report)
        self.assertIn("stop_id", result["completeness"]["missing_fields"])


# ---------------------------------------------------------------------------
# TEST 6 — Reports for different stops
# ---------------------------------------------------------------------------

class TestDifferentStops(unittest.TestCase):

    def test_different_stop_no_corroboration(self):
        target = _make_report(route_id=None, stop_id="S1")
        other  = _make_report(route_id=None, stop_id="S2")
        target["route_id"] = None
        other["route_id"]  = None
        result = calculate_trust_score(target, all_reports=[target, other])
        self.assertEqual(result["corroboration"]["corroborating_count"], 0)

    def test_same_stop_no_route_corroborates(self):
        target = _make_report(route_id=None, stop_id="S1")
        other  = _make_report(route_id=None, stop_id="S1")
        target["route_id"] = None
        other["route_id"]  = None
        result = calculate_trust_score(target, all_reports=[target, other])
        self.assertEqual(result["corroboration"]["corroborating_count"], 1)

    def test_completeness_half_bonus_stop_only(self):
        """Only stop_id present → half completeness bonus."""
        report = _make_report(route_id=None, stop_id="S1")
        report["route_id"] = None
        result = calculate_trust_score(report)
        self.assertEqual(result["components"]["completeness"], COMPLETENESS_BONUS // 2)

    def test_missing_route_in_completeness_missing_fields(self):
        report = _make_report(route_id=None, stop_id="S1")
        report["route_id"] = None
        result = calculate_trust_score(report)
        self.assertIn("route_id", result["completeness"]["missing_fields"])


# ---------------------------------------------------------------------------
# TEST 7 — Missing timestamps and incomplete reports
# ---------------------------------------------------------------------------

class TestMissingAndIncompleteData(unittest.TestCase):

    def test_missing_created_at_gives_zero_freshness(self):
        report = _make_report()
        del report["created_at"]
        result = calculate_trust_score(report)
        self.assertTrue(result["success"])
        self.assertEqual(result["components"]["freshness"], 0)

    def test_missing_created_at_noted_in_factors_reduced(self):
        report = _make_report()
        del report["created_at"]
        result = calculate_trust_score(report)
        combined = " ".join(result["factors_reduced"]).lower()
        self.assertIn("timestamp", combined)

    def test_none_created_at_handled(self):
        report = _make_report()
        report["created_at"] = None
        result = calculate_trust_score(report)
        self.assertTrue(result["success"])
        self.assertIsNone(result["freshness"]["age_minutes"])

    def test_malformed_created_at_handled(self):
        report = _make_report()
        report["created_at"] = "not-a-date"
        result = calculate_trust_score(report)
        self.assertTrue(result["success"])
        self.assertEqual(result["components"]["freshness"], 0)

    def test_no_route_or_stop_gives_zero_corroboration(self):
        report = _make_report()
        report["route_id"] = None
        report["stop_id"]  = None
        others = [_make_report() for _ in range(3)]
        result = calculate_trust_score(report, all_reports=[report] + others)
        self.assertEqual(result["corroboration"]["corroborating_count"], 0)
        self.assertEqual(result["components"]["corroboration"], 0)

    def test_no_route_or_stop_gives_zero_completeness(self):
        report = _make_report()
        report["route_id"] = None
        report["stop_id"]  = None
        result = calculate_trust_score(report)
        self.assertEqual(result["components"]["completeness"], 0)

    def test_both_fields_missing_noted_in_factors_reduced(self):
        report = _make_report()
        report["route_id"] = None
        report["stop_id"]  = None
        result = calculate_trust_score(report)
        combined = " ".join(result["factors_reduced"]).lower()
        self.assertIn("route_id", combined)
        self.assertIn("stop_id", combined)


# ---------------------------------------------------------------------------
# TEST 8 — Empty report collection
# ---------------------------------------------------------------------------

class TestEmptyReportCollection(unittest.TestCase):

    def test_empty_all_reports_gives_zero_corroboration(self):
        report = _make_report()
        result = calculate_trust_score(report, all_reports=[])
        self.assertEqual(result["corroboration"]["corroborating_count"], 0)
        self.assertEqual(result["components"]["corroboration"], 0)

    def test_none_all_reports_treated_as_empty(self):
        report = _make_report()
        result = calculate_trust_score(report, all_reports=None)
        self.assertTrue(result["success"])
        self.assertEqual(result["corroboration"]["corroborating_count"], 0)

    def test_empty_all_reports_still_returns_valid_result(self):
        report = _make_report()
        result = calculate_trust_score(report, all_reports=[])
        self.assertTrue(result["success"])
        self.assertIn("trust_score", result)

    def test_omitting_all_reports_same_as_empty(self):
        report = _make_report()
        with_empty = calculate_trust_score(report, all_reports=[])
        without    = calculate_trust_score(report)
        self.assertEqual(with_empty["trust_score"], without["trust_score"])


# ---------------------------------------------------------------------------
# TEST 9 — Invalid input
# ---------------------------------------------------------------------------

class TestInvalidInput(unittest.TestCase):

    def test_none_report_returns_failure(self):
        result = calculate_trust_score(None)
        self.assertFalse(result["success"])
        self.assertEqual(result["error_type"], "validation")

    def test_string_report_returns_failure(self):
        result = calculate_trust_score("not a dict")
        self.assertFalse(result["success"])
        self.assertEqual(result["error_type"], "validation")

    def test_list_report_returns_failure(self):
        result = calculate_trust_score([1, 2, 3])
        self.assertFalse(result["success"])
        self.assertEqual(result["error_type"], "validation")

    def test_empty_dict_report_returns_failure(self):
        result = calculate_trust_score({})
        self.assertFalse(result["success"])

    def test_missing_report_id_returns_failure(self):
        report = _make_report()
        del report["report_id"]
        result = calculate_trust_score(report)
        self.assertFalse(result["success"])

    def test_error_detail_is_string(self):
        result = calculate_trust_score(None)
        self.assertIsInstance(result["error_detail"], str)

    def test_non_list_all_reports_treated_safely(self):
        """Non-list all_reports must not crash — treated as empty."""
        report = _make_report()
        result = calculate_trust_score(report, all_reports="bad input")
        self.assertTrue(result["success"])

    def test_all_reports_containing_non_dicts_handled(self):
        """Non-dict entries in all_reports must not crash."""
        report = _make_report()
        mixed  = [report, "not a dict", None, 42]
        # Must not raise.
        result = calculate_trust_score(report, all_reports=mixed)
        self.assertTrue(result["success"])


# ---------------------------------------------------------------------------
# TEST 10 — Score boundaries and configurable thresholds
# ---------------------------------------------------------------------------

class TestScoreBoundariesAndThresholds(unittest.TestCase):

    def test_score_never_exceeds_100(self):
        """Maximum possible score must be capped at 100."""
        pool = [_make_report(age_minutes=1) for _ in range(20)]
        result = calculate_trust_score(pool[0], all_reports=pool)
        self.assertLessEqual(result["trust_score"], MAX_SCORE)

    def test_minimum_score_is_base_when_fully_stale_no_location(self):
        """Stale + no route/stop + no corroboration → score = BASE_SCORE only."""
        report = _make_report(age_minutes=FRESHNESS_STALE_MINUTES + 10)
        report["route_id"] = None
        report["stop_id"]  = None
        result = calculate_trust_score(report, all_reports=[])
        self.assertEqual(result["trust_score"], BASE_SCORE)

    def test_trust_level_low_below_low_threshold(self):
        """Score just below LOW_THRESHOLD → "low"."""
        report = _make_report(age_minutes=FRESHNESS_STALE_MINUTES + 10)
        report["route_id"] = None
        report["stop_id"]  = None
        result = calculate_trust_score(report)
        # BASE_SCORE (20) is below LOW_THRESHOLD (40).
        self.assertEqual(result["trust_level"], "low")

    def test_trust_level_high_at_or_above_high_threshold(self):
        """Fresh report with full details + corroboration → "high"."""
        pool = [_make_report(age_minutes=1) for _ in range(5)]
        result = calculate_trust_score(pool[0], all_reports=pool)
        self.assertEqual(result["trust_level"], "high")

    def test_custom_low_threshold_respected(self):
        """Custom low_threshold changes the trust_level classification."""
        report = _make_report(age_minutes=FRESHNESS_STALE_MINUTES + 10)
        report["route_id"] = None
        report["stop_id"]  = None
        # Score = BASE_SCORE = 20.
        # With low_threshold=10, score 20 >= 10 → not "low" (at least moderate).
        result = calculate_trust_score(report, low_threshold=10, high_threshold=50)
        self.assertIn(result["trust_level"], {"moderate", "high"})

    def test_custom_high_threshold_respected(self):
        """Custom high_threshold of 90 means most reports can't reach 'high'."""
        report = _make_report(age_minutes=2)
        result = calculate_trust_score(report, high_threshold=95)
        # Maximum achievable without corroboration:
        # 20 (base) + 40 (freshness) + 10 (completeness) = 70, below 95.
        self.assertNotEqual(result["trust_level"], "high")

    def test_custom_freshness_max_respected(self):
        """Custom freshness_max_points changes freshness component."""
        report = _make_report(age_minutes=1)
        result = calculate_trust_score(report, freshness_max_points=20)
        self.assertEqual(result["components"]["freshness"], 20)

    def test_custom_corroboration_points_per_report_respected(self):
        """Custom corroboration_points_per_report of 5 is used."""
        pool = [_make_report(age_minutes=1) for _ in range(2)]
        result = calculate_trust_score(
            pool[0], all_reports=pool, corroboration_points_per_report=5
        )
        self.assertEqual(result["components"]["corroboration"], 5)

    def test_score_components_sum_to_trust_score(self):
        """Base + freshness + corroboration + completeness == trust_score
        (before capping)."""
        report = _make_report(age_minutes=5)
        result = calculate_trust_score(report, all_reports=[report])
        c = result["components"]
        expected = min(
            c["base"] + c["freshness"] + c["corroboration"] + c["completeness"],
            MAX_SCORE,
        )
        self.assertEqual(result["trust_score"], expected)

    def test_trust_score_is_integer(self):
        result = calculate_trust_score(_make_report())
        self.assertIsInstance(result["trust_score"], int)

    def test_limitations_always_present_regardless_of_score(self):
        """Limitations list is always populated."""
        for age in (1, 30, 100):
            with self.subTest(age_minutes=age):
                result = calculate_trust_score(_make_report(age_minutes=age))
                self.assertGreater(len(result["limitations"]), 0)

    def test_limitations_do_not_claim_statistical_probability(self):
        result = calculate_trust_score(_make_report())
        combined = " ".join(result["limitations"]).lower()
        self.assertIn("not a statistical", combined)

    def test_weather_not_mentioned_as_evidence(self):
        """Weather must not appear as a scoring factor."""
        result = calculate_trust_score(_make_report())
        factors = " ".join(
            result["factors_increased"] + result["factors_reduced"]
        ).lower()
        # Weather may appear in limitations (as a caveat) but not as a
        # scoring factor that raised or lowered the score.
        self.assertNotIn("weather increased", factors)
        self.assertNotIn("weather reduced", factors)


# ---------------------------------------------------------------------------

if __name__ == "__main__":
    unittest.main(verbosity=2)
