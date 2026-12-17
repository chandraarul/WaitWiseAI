"""
WaitWise AI – API tests for GET /reports/{report_id}/trust-score
=================================================================
Uses FastAPI TestClient; no server or real file storage needed.

get_report_by_id, get_active_reports, and calculate_trust_score are
patched for every test so no JSON store is touched and no scoring
logic is re-tested here (that is covered by test_trust_score.py).

Run with:
    .venv\\Scripts\\python.exe -m pytest test_api_trust_score.py -v
Or:
    .venv\\Scripts\\python.exe -m unittest test_api_trust_score -v
"""

import os
import sys
import unittest
from unittest.mock import patch

sys.path.insert(0, os.path.dirname(__file__))

from fastapi.testclient import TestClient
from main import app

client = TestClient(app, raise_server_exceptions=False)

REPORT_ID = "test-uuid-abcd"
URL       = f"/reports/{REPORT_ID}/trust-score"


# ---------------------------------------------------------------------------
# SHARED MOCK PAYLOADS
# ---------------------------------------------------------------------------

def _report_found(report_id=REPORT_ID):
    """Return a get_report_by_id success dict."""
    return {
        "success":    True,
        "is_expired": False,
        "report": {
            "report_id":   report_id,
            "category":    "BUS_MISSING",
            "route_id":    "DL-1",
            "stop_id":     "1234",
            "description": "Bus did not arrive.",
            "created_at":  "2026-12-17T09:00:00Z",
            "expires_at":  "2026-12-17T10:30:00Z",
            "status":      "active",
            "disclaimer":  "Unverified community observation.",
        },
    }


def _report_not_found(report_id=REPORT_ID):
    return {
        "success":      False,
        "error_type":   "not_found",
        "error_detail": f"No report found with ID '{report_id}'.",
    }


def _report_storage_failure():
    return {
        "success":      False,
        "error_type":   "storage",
        "error_detail": "Could not read report store.",
    }


def _active_reports_success(reports=None):
    if reports is None:
        reports = []
    return {
        "success":      True,
        "reports":      reports,
        "total":        len(reports),
        "filters_used": {"route_id": None, "stop_id": None},
        "disclaimer":   "Reports are unverified community observations.",
    }


def _score_success(report_id=REPORT_ID, corroborating_count=0):
    """Return a calculate_trust_score success dict."""
    return {
        "success":     True,
        "report_id":   report_id,
        "trust_score": 60,
        "trust_level": "moderate",
        "components": {
            "base":          20,
            "freshness":     40,
            "corroboration": 0,
            "completeness":  0,
        },
        "freshness": {
            "age_minutes":  3.0,
            "assessment":   "Very fresh.",
        },
        "corroboration": {
            "corroborating_count": corroborating_count,
            "note":                "No other matching reports found.",
        },
        "completeness": {
            "has_route_id":   True,
            "has_stop_id":    True,
            "missing_fields": [],
        },
        "factors_increased": ["Base score of 20.", "Full freshness (+40)."],
        "factors_reduced":   [],
        "explanation":       "TrustScore: 60/100 (MODERATE). Not a statistically calibrated probability.",
        "limitations": [
            "Reports are anonymous.",
            "Not a statistical probability.",
        ],
    }


def _score_validation_failure():
    return {
        "success":      False,
        "error_type":   "validation",
        "error_detail": "Report is missing 'report_id'.",
    }


# ---------------------------------------------------------------------------
# TEST 1 — Successful TrustScore calculation
# ---------------------------------------------------------------------------

class TestTrustScoreSuccess(unittest.TestCase):

    @patch("main.calculate_trust_score", return_value=_score_success())
    @patch("main.get_active_reports",    return_value=_active_reports_success())
    @patch("main.get_report_by_id",      return_value=_report_found())
    def test_status_200(self, mock_grbi, mock_gar, mock_cts):
        resp = client.get(URL)
        self.assertEqual(resp.status_code, 200)

    @patch("main.calculate_trust_score", return_value=_score_success())
    @patch("main.get_active_reports",    return_value=_active_reports_success())
    @patch("main.get_report_by_id",      return_value=_report_found())
    def test_trust_score_present(self, mock_grbi, mock_gar, mock_cts):
        resp = client.get(URL)
        self.assertIn("trust_score", resp.json())

    @patch("main.calculate_trust_score", return_value=_score_success())
    @patch("main.get_active_reports",    return_value=_active_reports_success())
    @patch("main.get_report_by_id",      return_value=_report_found())
    def test_trust_score_is_integer(self, mock_grbi, mock_gar, mock_cts):
        resp = client.get(URL)
        self.assertIsInstance(resp.json()["trust_score"], int)

    @patch("main.calculate_trust_score", return_value=_score_success())
    @patch("main.get_active_reports",    return_value=_active_reports_success())
    @patch("main.get_report_by_id",      return_value=_report_found())
    def test_trust_level_present(self, mock_grbi, mock_gar, mock_cts):
        resp = client.get(URL)
        self.assertIn(resp.json()["trust_level"], {"low", "moderate", "high"})

    @patch("main.calculate_trust_score", return_value=_score_success())
    @patch("main.get_active_reports",    return_value=_active_reports_success())
    @patch("main.get_report_by_id",      return_value=_report_found())
    def test_all_expected_keys_present(self, mock_grbi, mock_gar, mock_cts):
        resp = client.get(URL)
        body = resp.json()
        for key in ("trust_score", "trust_level", "components", "freshness",
                    "corroboration", "completeness", "factors_increased",
                    "factors_reduced", "explanation", "limitations"):
            self.assertIn(key, body, msg=f"Missing key: {key}")

    @patch("main.calculate_trust_score", return_value=_score_success())
    @patch("main.get_active_reports",    return_value=_active_reports_success())
    @patch("main.get_report_by_id",      return_value=_report_found())
    def test_success_key_stripped_from_response(self, mock_grbi, mock_gar, mock_cts):
        """The internal 'success' control key must not appear in the HTTP body."""
        resp = client.get(URL)
        self.assertNotIn("success", resp.json())

    @patch("main.calculate_trust_score", return_value=_score_success())
    @patch("main.get_active_reports",    return_value=_active_reports_success())
    @patch("main.get_report_by_id",      return_value=_report_found())
    def test_report_id_echoed(self, mock_grbi, mock_gar, mock_cts):
        resp = client.get(URL)
        self.assertEqual(resp.json()["report_id"], REPORT_ID)

    @patch("main.calculate_trust_score", return_value=_score_success())
    @patch("main.get_active_reports",    return_value=_active_reports_success())
    @patch("main.get_report_by_id",      return_value=_report_found())
    def test_get_report_by_id_called_with_correct_id(self, mock_grbi, mock_gar, mock_cts):
        client.get(URL)
        mock_grbi.assert_called_once_with(REPORT_ID)

    @patch("main.calculate_trust_score", return_value=_score_success())
    @patch("main.get_active_reports",    return_value=_active_reports_success())
    @patch("main.get_report_by_id",      return_value=_report_found())
    def test_active_reports_passed_to_calculate(self, mock_grbi, mock_gar, mock_cts):
        """calculate_trust_score must receive all_reports from get_active_reports."""
        client.get(URL)
        _, kwargs = mock_cts.call_args
        self.assertIn("all_reports", kwargs)

    @patch("main.calculate_trust_score", return_value=_score_success())
    @patch("main.get_active_reports",    return_value=_active_reports_success())
    @patch("main.get_report_by_id",      return_value=_report_found())
    def test_components_dict_present(self, mock_grbi, mock_gar, mock_cts):
        resp = client.get(URL)
        c = resp.json()["components"]
        for key in ("base", "freshness", "corroboration", "completeness"):
            self.assertIn(key, c, msg=f"Missing component key: {key}")

    @patch("main.calculate_trust_score", return_value=_score_success())
    @patch("main.get_active_reports",    return_value=_active_reports_success())
    @patch("main.get_report_by_id",      return_value=_report_found())
    def test_limitations_list_present(self, mock_grbi, mock_gar, mock_cts):
        resp = client.get(URL)
        self.assertIsInstance(resp.json()["limitations"], list)
        self.assertGreater(len(resp.json()["limitations"]), 0)


# ---------------------------------------------------------------------------
# TEST 2 — Unknown report ID → 404
# ---------------------------------------------------------------------------

class TestUnknownReportId(unittest.TestCase):

    @patch("main.get_report_by_id", return_value=_report_not_found())
    def test_unknown_id_returns_404(self, mock_grbi):
        resp = client.get(URL)
        self.assertEqual(resp.status_code, 404)

    @patch("main.get_report_by_id", return_value=_report_not_found())
    def test_404_detail_present(self, mock_grbi):
        resp = client.get(URL)
        detail = resp.json().get("detail", "")
        self.assertTrue(len(str(detail)) > 0)

    @patch("main.get_report_by_id", return_value=_report_not_found("other-id"))
    def test_different_id_still_404(self, mock_grbi):
        resp = client.get("/reports/other-id/trust-score")
        self.assertEqual(resp.status_code, 404)


# ---------------------------------------------------------------------------
# TEST 3 — Storage failure fetching the report
# ---------------------------------------------------------------------------

class TestReportStorageFailure(unittest.TestCase):

    @patch("main.get_report_by_id", return_value=_report_storage_failure())
    def test_storage_failure_returns_503(self, mock_grbi):
        resp = client.get(URL)
        self.assertEqual(resp.status_code, 503)

    @patch("main.get_report_by_id", return_value=_report_storage_failure())
    def test_storage_failure_detail_present(self, mock_grbi):
        resp = client.get(URL)
        self.assertTrue(len(str(resp.json().get("detail", ""))) > 0)


# ---------------------------------------------------------------------------
# TEST 4 — No corroborating reports
# ---------------------------------------------------------------------------

class TestNoCorroboration(unittest.TestCase):

    @patch("main.calculate_trust_score", return_value=_score_success(corroborating_count=0))
    @patch("main.get_active_reports",    return_value=_active_reports_success(reports=[]))
    @patch("main.get_report_by_id",      return_value=_report_found())
    def test_returns_200_with_empty_active_pool(self, mock_grbi, mock_gar, mock_cts):
        resp = client.get(URL)
        self.assertEqual(resp.status_code, 200)

    @patch("main.calculate_trust_score", return_value=_score_success(corroborating_count=0))
    @patch("main.get_active_reports",    return_value=_active_reports_success(reports=[]))
    @patch("main.get_report_by_id",      return_value=_report_found())
    def test_corroborating_count_is_zero(self, mock_grbi, mock_gar, mock_cts):
        resp = client.get(URL)
        self.assertEqual(
            resp.json()["corroboration"]["corroborating_count"], 0
        )

    @patch("main.calculate_trust_score", return_value=_score_success(corroborating_count=0))
    @patch("main.get_active_reports",    side_effect=Exception("store unavailable"))
    @patch("main.get_report_by_id",      return_value=_report_found())
    def test_active_reports_failure_still_returns_200(self, mock_grbi, mock_gar, mock_cts):
        """If get_active_reports raises, corroboration is skipped but scoring proceeds."""
        resp = client.get(URL)
        self.assertEqual(resp.status_code, 200)


# ---------------------------------------------------------------------------
# TEST 5 — Invalid scoring input → 422
# ---------------------------------------------------------------------------

class TestInvalidScoringInput(unittest.TestCase):

    @patch("main.calculate_trust_score", return_value=_score_validation_failure())
    @patch("main.get_active_reports",    return_value=_active_reports_success())
    @patch("main.get_report_by_id",      return_value=_report_found())
    def test_score_validation_failure_returns_422(self, mock_grbi, mock_gar, mock_cts):
        resp = client.get(URL)
        self.assertEqual(resp.status_code, 422)

    @patch("main.calculate_trust_score", return_value=_score_validation_failure())
    @patch("main.get_active_reports",    return_value=_active_reports_success())
    @patch("main.get_report_by_id",      return_value=_report_found())
    def test_422_detail_present(self, mock_grbi, mock_gar, mock_cts):
        resp = client.get(URL)
        self.assertTrue(len(str(resp.json().get("detail", ""))) > 0)


# ---------------------------------------------------------------------------
# TEST 6 — Unexpected service exceptions
# ---------------------------------------------------------------------------

class TestUnexpectedExceptions(unittest.TestCase):

    @patch("main.get_report_by_id", side_effect=Exception("disk exploded"))
    def test_get_report_by_id_exception_returns_500(self, mock_grbi):
        resp = client.get(URL)
        self.assertEqual(resp.status_code, 500)

    @patch("main.calculate_trust_score", side_effect=Exception("scorer crashed"))
    @patch("main.get_active_reports",    return_value=_active_reports_success())
    @patch("main.get_report_by_id",      return_value=_report_found())
    def test_calculate_trust_score_exception_returns_500(self, mock_grbi, mock_gar, mock_cts):
        resp = client.get(URL)
        self.assertEqual(resp.status_code, 500)

    @patch("main.get_report_by_id", side_effect=Exception("disk exploded"))
    def test_unexpected_exception_detail_present(self, mock_grbi):
        resp = client.get(URL)
        self.assertTrue(len(str(resp.json().get("detail", ""))) > 0)


# ---------------------------------------------------------------------------
# TEST 7 — Existing endpoints still respond
# ---------------------------------------------------------------------------

class TestExistingEndpointsUnchanged(unittest.TestCase):

    def test_health_still_200(self):
        resp = client.get("/health")
        self.assertEqual(resp.status_code, 200)
        self.assertEqual(resp.json()["status"], "ok")

    def test_get_reports_still_exists(self):
        resp = client.get("/reports")
        self.assertIn(resp.status_code, {200, 503})

    def test_stops_search_still_exists(self):
        resp = client.get("/stops/search", params={"q": "test"})
        self.assertIn(resp.status_code, {200, 422, 503})


# ---------------------------------------------------------------------------

if __name__ == "__main__":
    unittest.main(verbosity=2)
