"""
WaitWise AI – API tests for GET /stops/search
===============================================
Uses FastAPI TestClient so no server is needed.

stop_service.search_stops is patched for every test so the real GTFS
file is never read from disk.

Run with:
    .venv\\Scripts\\python.exe -m pytest test_api_stops.py -v
Or:
    .venv\\Scripts\\python.exe -m unittest test_api_stops -v
"""

import os
import sys
import unittest
from unittest.mock import patch

sys.path.insert(0, os.path.dirname(__file__))

from fastapi.testclient import TestClient
from main import app

client = TestClient(app, raise_server_exceptions=False)

URL = "/stops/search"

# ---------------------------------------------------------------------------
# SHARED MOCK PAYLOADS
# ---------------------------------------------------------------------------

_SAMPLE_RESULTS = [
    {
        "stop_id":   "15",
        "stop_code": "BB1",
        "stop_name": "Rithala Metro Station",
        "stop_lat":  28.7204,
        "stop_lon":  77.1077,
    },
    {
        "stop_id":   "17",
        "stop_code": "BB2",
        "stop_name": "Rohini West Metro Station",
        "stop_lat":  28.7150,
        "stop_lon":  77.1155,
    },
]

def _success(results=None, query="Rohini", limit=10):
    """Return a successful search_stops dict."""
    res = results if results is not None else _SAMPLE_RESULTS
    return {
        "success":   True,
        "query":     query,
        "results":   res,
        "total":     len(res),
        "data_note": "Results are from the static GTFS schedule.",
    }

def _validation_error(detail="query must not be blank."):
    return {
        "success":      False,
        "error_type":   "validation",
        "error_detail": detail,
    }

def _data_unavailable(detail="GTFS stops file not found."):
    return {
        "success":      False,
        "error_type":   "data_unavailable",
        "error_detail": detail,
    }


# ---------------------------------------------------------------------------
# TEST 1 — Successful search
# ---------------------------------------------------------------------------

class TestSuccessfulSearch(unittest.TestCase):

    @patch("main.search_stops", return_value=_success())
    def test_status_200(self, mock_ss):
        resp = client.get(URL, params={"q": "Rohini"})
        self.assertEqual(resp.status_code, 200)

    @patch("main.search_stops", return_value=_success())
    def test_response_contains_stops_list(self, mock_ss):
        resp = client.get(URL, params={"q": "Rohini"})
        body = resp.json()
        self.assertIn("stops", body)
        self.assertIsInstance(body["stops"], list)

    @patch("main.search_stops", return_value=_success())
    def test_total_matches_stops_length(self, mock_ss):
        resp = client.get(URL, params={"q": "Rohini"})
        body = resp.json()
        self.assertEqual(body["total"], len(body["stops"]))

    @patch("main.search_stops", return_value=_success())
    def test_query_echoed(self, mock_ss):
        resp = client.get(URL, params={"q": "Rohini"})
        self.assertEqual(resp.json()["query"], "Rohini")

    @patch("main.search_stops", return_value=_success())
    def test_stop_fields_present(self, mock_ss):
        resp = client.get(URL, params={"q": "Rohini"})
        stops = resp.json()["stops"]
        self.assertGreater(len(stops), 0)
        for stop in stops:
            for field in ("stop_id", "stop_name", "stop_lat", "stop_lon"):
                self.assertIn(field, stop, msg=f"Missing field: {field}")

    @patch("main.search_stops", return_value=_success())
    def test_stop_id_is_string(self, mock_ss):
        resp = client.get(URL, params={"q": "Rohini"})
        for stop in resp.json()["stops"]:
            self.assertIsInstance(stop["stop_id"], str)

    @patch("main.search_stops", return_value=_success())
    def test_data_note_present(self, mock_ss):
        resp = client.get(URL, params={"q": "Rohini"})
        self.assertIn("data_note", resp.json())

    @patch("main.search_stops", return_value=_success())
    def test_limit_parameter_forwarded(self, mock_ss):
        """Verify limit is passed through to search_stops."""
        import main as m
        with patch.object(m, "search_stops", return_value=_success()) as mock:
            client.get(URL, params={"q": "Rohini", "limit": 5})
            mock.assert_called_once()
            _, kwargs = mock.call_args
            # limit may be positional or keyword depending on how FastAPI calls it
            call_args = mock.call_args
            self.assertIn(5, call_args.args + tuple(call_args.kwargs.values()))

    @patch("main.search_stops", return_value=_success())
    def test_coordinates_are_floats_when_present(self, mock_ss):
        resp = client.get(URL, params={"q": "Rohini"})
        for stop in resp.json()["stops"]:
            if stop["stop_lat"] is not None:
                self.assertIsInstance(stop["stop_lat"], float)
            if stop["stop_lon"] is not None:
                self.assertIsInstance(stop["stop_lon"], float)


# ---------------------------------------------------------------------------
# TEST 2 — No matches
# ---------------------------------------------------------------------------

class TestNoMatches(unittest.TestCase):

    @patch("main.search_stops", return_value=_success(results=[], query="ZZZNOMATCH"))
    def test_status_200_on_empty_results(self, mock_ss):
        resp = client.get(URL, params={"q": "ZZZNOMATCH"})
        self.assertEqual(resp.status_code, 200)

    @patch("main.search_stops", return_value=_success(results=[], query="ZZZNOMATCH"))
    def test_stops_is_empty_list(self, mock_ss):
        resp = client.get(URL, params={"q": "ZZZNOMATCH"})
        body = resp.json()
        self.assertEqual(body["stops"], [])

    @patch("main.search_stops", return_value=_success(results=[], query="ZZZNOMATCH"))
    def test_total_is_zero(self, mock_ss):
        resp = client.get(URL, params={"q": "ZZZNOMATCH"})
        self.assertEqual(resp.json()["total"], 0)

    @patch("main.search_stops", return_value=_success(results=[], query="ZZZNOMATCH"))
    def test_query_still_echoed(self, mock_ss):
        resp = client.get(URL, params={"q": "ZZZNOMATCH"})
        self.assertEqual(resp.json()["query"], "ZZZNOMATCH")


# ---------------------------------------------------------------------------
# TEST 3 — Empty query
# ---------------------------------------------------------------------------

class TestEmptyQuery(unittest.TestCase):

    @patch("main.search_stops", return_value=_validation_error())
    def test_empty_q_returns_422(self, mock_ss):
        resp = client.get(URL, params={"q": ""})
        self.assertEqual(resp.status_code, 422)

    @patch("main.search_stops", return_value=_validation_error())
    def test_whitespace_q_returns_422(self, mock_ss):
        """search_stops strips whitespace and treats it as blank."""
        resp = client.get(URL, params={"q": "   "})
        self.assertEqual(resp.status_code, 422)

    @patch("main.search_stops", return_value=_validation_error())
    def test_missing_q_uses_default_empty_string(self, mock_ss):
        """
        q defaults to "" when omitted; search_stops receives "" and
        returns a validation error which the endpoint maps to 422.
        """
        resp = client.get(URL)
        self.assertEqual(resp.status_code, 422)

    @patch("main.search_stops", return_value=_validation_error("query must not be blank."))
    def test_error_detail_is_informative(self, mock_ss):
        resp = client.get(URL, params={"q": ""})
        # FastAPI wraps the HTTPException detail in {"detail": "..."}
        detail = resp.json().get("detail", "")
        self.assertTrue(len(str(detail)) > 0)


# ---------------------------------------------------------------------------
# TEST 4 — Invalid limit
# ---------------------------------------------------------------------------

class TestInvalidLimit(unittest.TestCase):
    """
    With HTTP-level validation (ge=1, le=200) on the limit parameter,
    out-of-range integer values and non-integer strings are rejected by
    FastAPI before reaching search_stops.
    """

    def test_limit_zero_returns_422(self):
        """limit=0 is below the minimum of 1; FastAPI rejects it."""
        resp = client.get(URL, params={"q": "Rohini", "limit": 0})
        self.assertEqual(resp.status_code, 422)

    def test_limit_negative_returns_422(self):
        resp = client.get(URL, params={"q": "Rohini", "limit": -1})
        self.assertEqual(resp.status_code, 422)

    def test_limit_201_returns_422(self):
        """limit=201 exceeds the maximum of 200; FastAPI rejects it."""
        resp = client.get(URL, params={"q": "Rohini", "limit": 201})
        self.assertEqual(resp.status_code, 422)

    def test_limit_very_large_returns_422(self):
        """Large limits are rejected at the HTTP layer."""
        resp = client.get(URL, params={"q": "Rohini", "limit": 9999})
        self.assertEqual(resp.status_code, 422)

    @patch("main.search_stops", return_value=_success())
    def test_limit_1_accepted(self, mock_ss):
        """Boundary minimum limit=1 must be accepted."""
        resp = client.get(URL, params={"q": "Rohini", "limit": 1})
        self.assertEqual(resp.status_code, 200)

    @patch("main.search_stops", return_value=_success())
    def test_limit_200_accepted(self, mock_ss):
        """Boundary maximum limit=200 must be accepted."""
        resp = client.get(URL, params={"q": "Rohini", "limit": 200})
        self.assertEqual(resp.status_code, 200)

    def test_non_integer_limit_returns_422(self):
        """FastAPI validates the query-param type; non-int must be rejected."""
        resp = client.get(URL, params={"q": "Rohini", "limit": "bad"})
        self.assertEqual(resp.status_code, 422)

    def test_float_string_limit_returns_422(self):
        resp = client.get(URL, params={"q": "Rohini", "limit": "3.5"})
        self.assertEqual(resp.status_code, 422)


# ---------------------------------------------------------------------------
# TEST — GTFS data unavailable
# ---------------------------------------------------------------------------

class TestDataUnavailable(unittest.TestCase):

    @patch("main.search_stops", return_value=_data_unavailable())
    def test_unavailable_returns_503(self, mock_ss):
        resp = client.get(URL, params={"q": "Rohini"})
        self.assertEqual(resp.status_code, 503)

    @patch("main.search_stops", return_value=_data_unavailable("GTFS stops file not found."))
    def test_unavailable_detail_forwarded(self, mock_ss):
        resp = client.get(URL, params={"q": "Rohini"})
        detail = resp.json().get("detail", "")
        self.assertIn("not found", detail.lower())


# ---------------------------------------------------------------------------
# TEST — Existing endpoints still work
# ---------------------------------------------------------------------------

class TestExistingEndpointsUnchanged(unittest.TestCase):

    def test_health_still_200(self):
        resp = client.get("/health")
        self.assertEqual(resp.status_code, 200)
        self.assertEqual(resp.json()["status"], "ok")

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
