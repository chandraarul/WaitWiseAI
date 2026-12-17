"""
WaitWise AI – API tests for POST /reports
==========================================
Uses FastAPI TestClient; no server or real file storage needed.

submit_report is patched for every test so the JSON store is never
touched during the test run.

Run with:
    .venv\\Scripts\\python.exe -m pytest test_api_reports.py -v
Or:
    .venv\\Scripts\\python.exe -m unittest test_api_reports -v
"""

import os
import sys
import unittest
from unittest.mock import patch

sys.path.insert(0, os.path.dirname(__file__))

from fastapi.testclient import TestClient
from main import app

client = TestClient(app, raise_server_exceptions=False)

URL = "/reports"

# ---------------------------------------------------------------------------
# SHARED MOCK PAYLOADS
# ---------------------------------------------------------------------------

def _success(
    category="BUS_MISSING",
    route_id="DL-1",
    stop_id="1234",
    description="Bus did not arrive.",
):
    """Return a submit_report success dict."""
    return {
        "success":     True,
        "report_id":   "test-uuid-1234",
        "category":    category,
        "route_id":    route_id,
        "stop_id":     stop_id,
        "description": description,
        "created_at":  "2026-12-17T09:00:00Z",
        "expires_at":  "2026-12-17T10:30:00Z",
        "status":      "active",
        "disclaimer":  "This is an unverified community observation. "
                       "It does not confirm a service disruption.",
    }


def _storage_failure():
    return {
        "success":      False,
        "error_type":   "storage",
        "error_detail": "Could not write to report store.",
    }


def _validation_failure(detail="Invalid category."):
    return {
        "success":      False,
        "error_type":   "validation",
        "error_detail": detail,
    }


VALID_BODY = {
    "category":    "BUS_MISSING",
    "description": "Bus 09:15 did not arrive at Kashmere Gate.",
    "route_id":    "DL-1",
    "stop_id":     "1234",
}


# ---------------------------------------------------------------------------
# TEST 1 — Successful report submission
# ---------------------------------------------------------------------------

class TestSuccessfulSubmission(unittest.TestCase):

    @patch("main.submit_report", return_value=_success())
    def test_status_201(self, mock_sr):
        resp = client.post(URL, json=VALID_BODY)
        self.assertEqual(resp.status_code, 201)

    @patch("main.submit_report", return_value=_success())
    def test_report_id_present(self, mock_sr):
        resp = client.post(URL, json=VALID_BODY)
        body = resp.json()
        self.assertIn("report_id", body)
        self.assertIsInstance(body["report_id"], str)
        self.assertTrue(len(body["report_id"]) > 0)

    @patch("main.submit_report", return_value=_success())
    def test_all_response_fields_present(self, mock_sr):
        resp = client.post(URL, json=VALID_BODY)
        body = resp.json()
        for field in ("report_id", "category", "description",
                      "created_at", "expires_at", "status", "disclaimer"):
            self.assertIn(field, body, msg=f"Missing field: {field}")

    @patch("main.submit_report", return_value=_success())
    def test_category_echoed(self, mock_sr):
        resp = client.post(URL, json=VALID_BODY)
        self.assertEqual(resp.json()["category"], "BUS_MISSING")

    @patch("main.submit_report", return_value=_success())
    def test_route_id_echoed(self, mock_sr):
        resp = client.post(URL, json=VALID_BODY)
        self.assertEqual(resp.json()["route_id"], "DL-1")

    @patch("main.submit_report", return_value=_success())
    def test_stop_id_echoed(self, mock_sr):
        resp = client.post(URL, json=VALID_BODY)
        self.assertEqual(resp.json()["stop_id"], "1234")

    @patch("main.submit_report", return_value=_success())
    def test_status_is_active(self, mock_sr):
        resp = client.post(URL, json=VALID_BODY)
        self.assertEqual(resp.json()["status"], "active")

    @patch("main.submit_report", return_value=_success())
    def test_disclaimer_present(self, mock_sr):
        resp = client.post(URL, json=VALID_BODY)
        disc = resp.json()["disclaimer"].lower()
        self.assertIn("unverified", disc)

    @patch("main.submit_report", return_value=_success())
    def test_created_at_is_utc_string(self, mock_sr):
        resp = client.post(URL, json=VALID_BODY)
        self.assertTrue(resp.json()["created_at"].endswith("Z"))

    @patch("main.submit_report", return_value=_success())
    def test_optional_fields_omitted_accepted(self, mock_sr):
        """route_id and stop_id are optional."""
        body = {"category": "CROWDING", "description": "Very crowded."}
        resp = client.post(URL, json=body)
        self.assertEqual(resp.status_code, 201)

    @patch("main.submit_report", return_value=_success())
    def test_submit_report_called_with_correct_args(self, mock_sr):
        client.post(URL, json=VALID_BODY)
        mock_sr.assert_called_once()
        _, kwargs = mock_sr.call_args
        self.assertEqual(kwargs.get("category") or mock_sr.call_args.args[0], "BUS_MISSING")

    @patch("main.submit_report", return_value=_success())
    def test_all_valid_categories_accepted(self, mock_sr):
        categories = [
            "BUS_MISSING", "STOP_SKIPPED", "CROWDING",
            "ROUTE_DISRUPTION", "POOR_VISIBILITY",
        ]
        for cat in categories:
            mock_sr.return_value = _success(category=cat)
            body = {**VALID_BODY, "category": cat}
            resp = client.post(URL, json=body)
            with self.subTest(category=cat):
                self.assertEqual(resp.status_code, 201)

    @patch("main.submit_report", return_value=_success())
    def test_custom_expiry_forwarded(self, mock_sr):
        """expiry_minutes is accepted in the request body."""
        body = {**VALID_BODY, "expiry_minutes": 30}
        resp = client.post(URL, json=body)
        self.assertEqual(resp.status_code, 201)
        # Verify the value was forwarded to submit_report.
        call_kwargs = mock_sr.call_args.kwargs
        self.assertEqual(call_kwargs.get("expiry_minutes"), 30)


# ---------------------------------------------------------------------------
# TEST 2 — Missing required fields
# ---------------------------------------------------------------------------

class TestMissingRequiredFields(unittest.TestCase):

    def test_missing_category_returns_422(self):
        body = {"description": "Bus not here."}
        resp = client.post(URL, json=body)
        self.assertEqual(resp.status_code, 422)

    def test_missing_description_returns_422(self):
        body = {"category": "BUS_MISSING"}
        resp = client.post(URL, json=body)
        self.assertEqual(resp.status_code, 422)

    def test_blank_description_returns_422(self):
        body = {**VALID_BODY, "description": ""}
        resp = client.post(URL, json=body)
        self.assertEqual(resp.status_code, 422)

    def test_whitespace_description_returns_422(self):
        body = {**VALID_BODY, "description": "   "}
        resp = client.post(URL, json=body)
        self.assertEqual(resp.status_code, 422)

    def test_empty_body_returns_422(self):
        resp = client.post(URL, json={})
        self.assertEqual(resp.status_code, 422)

    def test_null_category_returns_422(self):
        body = {**VALID_BODY, "category": None}
        resp = client.post(URL, json=body)
        self.assertEqual(resp.status_code, 422)

    def test_null_description_returns_422(self):
        body = {**VALID_BODY, "description": None}
        resp = client.post(URL, json=body)
        self.assertEqual(resp.status_code, 422)


# ---------------------------------------------------------------------------
# TEST 3 — Invalid category
# ---------------------------------------------------------------------------

class TestInvalidCategory(unittest.TestCase):

    def test_unknown_category_returns_422(self):
        body = {**VALID_BODY, "category": "ALIEN_ABDUCTION"}
        resp = client.post(URL, json=body)
        self.assertEqual(resp.status_code, 422)

    def test_lowercase_category_returns_422(self):
        """Categories are case-sensitive; lowercase must be rejected by Pydantic."""
        body = {**VALID_BODY, "category": "bus_missing"}
        resp = client.post(URL, json=body)
        self.assertEqual(resp.status_code, 422)

    def test_empty_category_returns_422(self):
        body = {**VALID_BODY, "category": ""}
        resp = client.post(URL, json=body)
        self.assertEqual(resp.status_code, 422)

    def test_integer_category_returns_422(self):
        body = {**VALID_BODY, "category": 123}
        resp = client.post(URL, json=body)
        self.assertEqual(resp.status_code, 422)

    def test_error_detail_mentions_category(self):
        body = {**VALID_BODY, "category": "WRONG_CAT"}
        resp = client.post(URL, json=body)
        detail = str(resp.json())
        self.assertIn("WRONG_CAT", detail)


# ---------------------------------------------------------------------------
# TEST 4 — Service / storage errors
# ---------------------------------------------------------------------------

class TestServiceErrors(unittest.TestCase):

    @patch("main.submit_report", return_value=_storage_failure())
    def test_storage_failure_returns_503(self, mock_sr):
        resp = client.post(URL, json=VALID_BODY)
        self.assertEqual(resp.status_code, 503)

    @patch("main.submit_report", return_value=_storage_failure())
    def test_storage_failure_detail_present(self, mock_sr):
        resp = client.post(URL, json=VALID_BODY)
        detail = resp.json().get("detail", "")
        self.assertTrue(len(str(detail)) > 0)

    @patch("main.submit_report", return_value=_validation_failure("category invalid"))
    def test_service_validation_failure_returns_422(self, mock_sr):
        """
        If submit_report itself returns a validation error (e.g. because
        the category slipped past Pydantic), the endpoint maps it to 422.
        """
        # Use a valid Pydantic body so it reaches submit_report.
        resp = client.post(URL, json=VALID_BODY)
        self.assertEqual(resp.status_code, 422)

    @patch("main.submit_report", side_effect=Exception("Unexpected crash"))
    def test_unexpected_exception_returns_500(self, mock_sr):
        resp = client.post(URL, json=VALID_BODY)
        self.assertIn(resp.status_code, {500, 503})


# ---------------------------------------------------------------------------
# GET /reports — shared helpers
# ---------------------------------------------------------------------------

GET_URL = "/reports"

def _active_reports_success(reports=None):
    """Return a get_active_reports success dict."""
    if reports is None:
        reports = [
            {
                "report_id":   "uuid-aaa",
                "category":    "BUS_MISSING",
                "route_id":    "DL-1",
                "stop_id":     "1234",
                "description": "Bus did not arrive.",
                "created_at":  "2026-12-17T09:00:00Z",
                "expires_at":  "2026-12-17T10:30:00Z",
                "status":      "active",
                "disclaimer":  "This is an unverified community observation. "
                               "It does not confirm a service disruption.",
            }
        ]
    return {
        "success":      True,
        "reports":      reports,
        "total":        len(reports),
        "filters_used": {"route_id": None, "stop_id": None},
        "disclaimer":   (
            "Reports are unverified community observations. "
            "Multiple independent reports increase confidence but do not "
            "constitute confirmed service information."
        ),
    }


def _active_reports_storage_failure():
    return {
        "success":      False,
        "error_type":   "storage",
        "error_detail": "Could not read report store.",
    }


# ---------------------------------------------------------------------------
# TEST 5 — GET /reports — successful retrieval
# ---------------------------------------------------------------------------

class TestGetReportsSuccess(unittest.TestCase):

    @patch("main.get_active_reports", return_value=_active_reports_success())
    def test_status_200(self, mock_gar):
        resp = client.get(GET_URL)
        self.assertEqual(resp.status_code, 200)

    @patch("main.get_active_reports", return_value=_active_reports_success())
    def test_response_contains_reports_key(self, mock_gar):
        resp = client.get(GET_URL)
        self.assertIn("reports", resp.json())

    @patch("main.get_active_reports", return_value=_active_reports_success())
    def test_reports_is_a_list(self, mock_gar):
        resp = client.get(GET_URL)
        self.assertIsInstance(resp.json()["reports"], list)

    @patch("main.get_active_reports", return_value=_active_reports_success())
    def test_total_matches_reports_length(self, mock_gar):
        resp = client.get(GET_URL)
        body = resp.json()
        self.assertEqual(body["total"], len(body["reports"]))

    @patch("main.get_active_reports", return_value=_active_reports_success())
    def test_report_fields_present(self, mock_gar):
        resp = client.get(GET_URL)
        report = resp.json()["reports"][0]
        for field in ("report_id", "category", "description",
                      "created_at", "expires_at", "status"):
            self.assertIn(field, report, msg=f"Missing field: {field}")

    @patch("main.get_active_reports", return_value=_active_reports_success())
    def test_disclaimer_present(self, mock_gar):
        resp = client.get(GET_URL)
        self.assertIn("disclaimer", resp.json())

    @patch("main.get_active_reports", return_value=_active_reports_success())
    def test_filters_used_present(self, mock_gar):
        resp = client.get(GET_URL)
        self.assertIn("filters_used", resp.json())


# ---------------------------------------------------------------------------
# TEST 6 — GET /reports — empty results
# ---------------------------------------------------------------------------

class TestGetReportsEmpty(unittest.TestCase):

    @patch("main.get_active_reports", return_value=_active_reports_success(reports=[]))
    def test_empty_reports_returns_200(self, mock_gar):
        resp = client.get(GET_URL)
        self.assertEqual(resp.status_code, 200)

    @patch("main.get_active_reports", return_value=_active_reports_success(reports=[]))
    def test_empty_reports_list(self, mock_gar):
        resp = client.get(GET_URL)
        self.assertEqual(resp.json()["reports"], [])

    @patch("main.get_active_reports", return_value=_active_reports_success(reports=[]))
    def test_empty_total_is_zero(self, mock_gar):
        resp = client.get(GET_URL)
        self.assertEqual(resp.json()["total"], 0)


# ---------------------------------------------------------------------------
# TEST 7 — GET /reports — filtering by route_id and stop_id
# ---------------------------------------------------------------------------

class TestGetReportsFiltering(unittest.TestCase):

    @patch("main.get_active_reports")
    def test_route_id_forwarded_to_service(self, mock_gar):
        mock_gar.return_value = _active_reports_success()
        client.get(GET_URL, params={"route_id": "DL-1"})
        mock_gar.assert_called_once()
        _, kwargs = mock_gar.call_args
        self.assertEqual(kwargs.get("route_id"), "DL-1")

    @patch("main.get_active_reports")
    def test_stop_id_forwarded_to_service(self, mock_gar):
        mock_gar.return_value = _active_reports_success()
        client.get(GET_URL, params={"stop_id": "1234"})
        mock_gar.assert_called_once()
        _, kwargs = mock_gar.call_args
        self.assertEqual(kwargs.get("stop_id"), "1234")

    @patch("main.get_active_reports")
    def test_both_filters_forwarded(self, mock_gar):
        mock_gar.return_value = _active_reports_success()
        client.get(GET_URL, params={"route_id": "DL-2", "stop_id": "5678"})
        mock_gar.assert_called_once()
        _, kwargs = mock_gar.call_args
        self.assertEqual(kwargs.get("route_id"), "DL-2")
        self.assertEqual(kwargs.get("stop_id"), "5678")

    @patch("main.get_active_reports")
    def test_no_filters_passes_none(self, mock_gar):
        mock_gar.return_value = _active_reports_success()
        client.get(GET_URL)
        mock_gar.assert_called_once()
        _, kwargs = mock_gar.call_args
        self.assertIsNone(kwargs.get("route_id"))
        self.assertIsNone(kwargs.get("stop_id"))

    @patch("main.get_active_reports", return_value=_active_reports_success(reports=[]))
    def test_filter_no_match_returns_empty_list(self, mock_gar):
        resp = client.get(GET_URL, params={"route_id": "NONEXISTENT"})
        self.assertEqual(resp.status_code, 200)
        self.assertEqual(resp.json()["reports"], [])


# ---------------------------------------------------------------------------
# TEST 8 — GET /reports — service errors
# ---------------------------------------------------------------------------

class TestGetReportsServiceErrors(unittest.TestCase):

    @patch("main.get_active_reports", return_value=_active_reports_storage_failure())
    def test_storage_failure_returns_503(self, mock_gar):
        resp = client.get(GET_URL)
        self.assertEqual(resp.status_code, 503)

    @patch("main.get_active_reports", return_value=_active_reports_storage_failure())
    def test_storage_failure_detail_present(self, mock_gar):
        resp = client.get(GET_URL)
        detail = resp.json().get("detail", "")
        self.assertTrue(len(str(detail)) > 0)

    @patch("main.get_active_reports", side_effect=Exception("Unexpected crash"))
    def test_unexpected_exception_returns_500(self, mock_gar):
        resp = client.get(GET_URL)
        self.assertIn(resp.status_code, {500, 503})


# ---------------------------------------------------------------------------
# TEST — Existing endpoints still work
# ---------------------------------------------------------------------------

class TestExistingEndpointsUnchanged(unittest.TestCase):

    def test_health_still_200(self):
        resp = client.get("/health")
        self.assertEqual(resp.status_code, 200)
        self.assertEqual(resp.json()["status"], "ok")

    def test_stops_search_still_exists(self):
        resp = client.get("/stops/search", params={"q": ""})
        self.assertIn(resp.status_code, {200, 422, 503})

    def test_journeys_search_still_exists(self):
        resp = client.post("/journeys/search", json={
            "origin_id": "", "destination_id": "X"
        })
        self.assertIn(resp.status_code, {200, 422, 503})

    def test_decision_evaluate_still_exists(self):
        resp = client.post("/decision/evaluate", json={
            "origin_id": "", "destination_id": "X"
        })
        self.assertIn(resp.status_code, {200, 422, 503})


# ---------------------------------------------------------------------------

if __name__ == "__main__":
    unittest.main(verbosity=2)
