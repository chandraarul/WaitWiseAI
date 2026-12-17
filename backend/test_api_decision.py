"""
WaitWise AI – API tests for POST /decision/evaluate
======================================================
Uses FastAPI TestClient so no real server is needed.

External dependencies mocked:
  - search_journeys  — avoids reading GTFS files from disk.
  - get_current_weather — avoids real HTTP calls to Open-Meteo.

Existing endpoints (/health, /journeys/search) are not retested here.

Run with:
    .venv\\Scripts\\python.exe -m pytest test_api_decision.py -v
Or:
    .venv\\Scripts\\python.exe -m unittest test_api_decision -v
"""

import os
import sys
import unittest
from datetime import datetime, timedelta
from unittest.mock import MagicMock, patch

import pandas as pd

sys.path.insert(0, os.path.dirname(__file__))

from fastapi.testclient import TestClient
from main import app

client = TestClient(app, raise_server_exceptions=False)

URL = "/decision/evaluate"

# ---------------------------------------------------------------------------
# SHARED FIXTURES
# ---------------------------------------------------------------------------

# Fixed "now" so all datetime arithmetic is deterministic.
_NOW = datetime(2026, 12, 17, 9, 0, 0)

# Columns produced by journey_service (RESULT_COLUMNS) + eta_service.
_ALL_COLS = [
    "journey_type", "origin_stop_id", "destination_stop_id",
    "departure_datetime", "arrival_datetime", "journey_minutes",
    "route_details", "transfer_stop", "transfer_wait_minutes",
    "first_trip_id", "second_trip_id",
    "eta_reference_time", "mins_to_departure", "mins_to_arrival",
    "departure_passed", "arrival_passed", "is_feasible", "scheduled_status",
]


def _make_enriched_df(dep_offset_mins: float = 15.0,
                      duration_mins: float = 40.0) -> pd.DataFrame:
    """Return a minimal valid enriched DataFrame with one upcoming journey."""
    dep = _NOW + timedelta(minutes=dep_offset_mins)
    arr = dep + timedelta(minutes=duration_mins)
    row = {
        "journey_type":          "direct",
        "origin_stop_id":        "STOP_A",
        "destination_stop_id":   "STOP_B",
        "departure_datetime":    dep,
        "arrival_datetime":      arr,
        "journey_minutes":       duration_mins,
        "route_details":         "Route 42",
        "transfer_stop":         None,
        "transfer_wait_minutes": 0.0,
        "first_trip_id":         "TRIP_1",
        "second_trip_id":        None,
        "eta_reference_time":    _NOW,
        "mins_to_departure":     float(dep_offset_mins),
        "mins_to_arrival":       float(dep_offset_mins + duration_mins),
        "departure_passed":      dep_offset_mins < 0,
        "arrival_passed":        (dep_offset_mins + duration_mins) < 0,
        "is_feasible":           dep_offset_mins >= 0,
        "scheduled_status":      "upcoming",
    }
    return pd.DataFrame([row], columns=_ALL_COLS)


def _good_weather() -> dict:
    return {
        "success":     True,
        "risk_level":  "low",
        "risk_reasons": [],
        "risk_disclaimer": (
            "Risk level reflects environmental conditions only. "
            "It does not indicate bus delays or service disruptions."
        ),
        "weather": {
            "temperature_c": 18.0, "relative_humidity_pct": 60.0,
            "dew_point_c": 10.0, "visibility_m": 8000.0,
            "wind_speed_kmph": 10.0, "precipitation_mm": 0.0,
            "weather_code": 0, "weather_description": "Clear sky",
        },
        "unavailable_fields": [],
        "observation_time":   "2026-12-17T09:00:00+05:30",
        "fetch_time_utc":     "2026-12-17T03:30:00Z",
        "data_source":        "Open-Meteo (https://open-meteo.com)",
    }


def _failed_weather() -> dict:
    return {
        "success":      False,
        "error_type":   "timeout",
        "error_detail": "Simulated timeout.",
        "fetch_time_utc": "2026-12-17T03:30:00Z",
        "data_source":    "Open-Meteo (https://open-meteo.com)",
    }


VALID_BODY = {
    "origin_id":       "STOP_A",
    "destination_id":  "STOP_B",
    "selected_index":  0,
    "current_datetime": "2026-12-17T09:00:00",
}


# ---------------------------------------------------------------------------
# TEST 1 — Successful decision response
# ---------------------------------------------------------------------------

class TestSuccessfulDecisionResponse(unittest.TestCase):

    @patch("main.get_current_weather", return_value=_good_weather())
    @patch("main.search_journeys",     return_value=_make_enriched_df())
    def test_status_200(self, mock_sj, mock_wx):
        resp = client.post(URL, json=VALID_BODY)
        self.assertEqual(resp.status_code, 200)

    @patch("main.get_current_weather", return_value=_good_weather())
    @patch("main.search_journeys",     return_value=_make_enriched_df())
    def test_action_field_present(self, mock_sj, mock_wx):
        resp = client.post(URL, json=VALID_BODY)
        body = resp.json()
        self.assertIn("action", body)
        self.assertIn(body["action"], {"WAIT", "SWITCH", "INSUFFICIENT_DATA"})

    @patch("main.get_current_weather", return_value=_good_weather())
    @patch("main.search_journeys",     return_value=_make_enriched_df())
    def test_all_required_keys_present(self, mock_sj, mock_wx):
        resp = client.post(URL, json=VALID_BODY)
        body = resp.json()
        for key in ("action", "reasons", "weather_context", "thresholds_used",
                    "data_limitations", "origin_id", "destination_id",
                    "selected_index", "reference_time", "journey_count"):
            self.assertIn(key, body, msg=f"Missing key: {key}")

    @patch("main.get_current_weather", return_value=_good_weather())
    @patch("main.search_journeys",     return_value=_make_enriched_df())
    def test_origin_destination_echoed(self, mock_sj, mock_wx):
        resp = client.post(URL, json=VALID_BODY)
        body = resp.json()
        self.assertEqual(body["origin_id"],      "STOP_A")
        self.assertEqual(body["destination_id"], "STOP_B")

    @patch("main.get_current_weather", return_value=_good_weather())
    @patch("main.search_journeys",     return_value=_make_enriched_df())
    def test_selected_index_echoed(self, mock_sj, mock_wx):
        resp = client.post(URL, json=VALID_BODY)
        self.assertEqual(resp.json()["selected_index"], 0)

    @patch("main.get_current_weather", return_value=_good_weather())
    @patch("main.search_journeys",     return_value=_make_enriched_df())
    def test_journey_count_matches_df(self, mock_sj, mock_wx):
        resp = client.post(URL, json=VALID_BODY)
        # _make_enriched_df returns 1-row DataFrame.
        self.assertEqual(resp.json()["journey_count"], 1)

    @patch("main.get_current_weather", return_value=_good_weather())
    @patch("main.search_journeys",     return_value=_make_enriched_df())
    def test_weather_context_available(self, mock_sj, mock_wx):
        resp = client.post(URL, json=VALID_BODY)
        ctx = resp.json()["weather_context"]
        self.assertTrue(ctx["available"])
        self.assertEqual(ctx["risk_level"], "low")

    @patch("main.get_current_weather", return_value=_good_weather())
    @patch("main.search_journeys",     return_value=_make_enriched_df())
    def test_data_limitations_non_empty(self, mock_sj, mock_wx):
        resp = client.post(URL, json=VALID_BODY)
        self.assertGreater(len(resp.json()["data_limitations"]), 0)

    @patch("main.get_current_weather", return_value=_good_weather())
    @patch("main.search_journeys",     return_value=_make_enriched_df())
    def test_custom_max_wait_mins_accepted(self, mock_sj, mock_wx):
        body = {**VALID_BODY, "max_wait_mins": 20.0}
        resp = client.post(URL, json=body)
        self.assertEqual(resp.status_code, 200)
        thresholds = resp.json()["thresholds_used"]
        self.assertEqual(thresholds["max_wait_mins"], 20.0)


# ---------------------------------------------------------------------------
# TEST 2 — Invalid stop IDs
# ---------------------------------------------------------------------------

class TestInvalidStopIDs(unittest.TestCase):

    @patch("main.search_journeys",
           side_effect=ValueError("Invalid origin stop ID."))
    @patch("main.get_current_weather", return_value=_good_weather())
    def test_invalid_origin_returns_422(self, mock_wx, mock_sj):
        body = {**VALID_BODY, "origin_id": "INVALID"}
        resp = client.post(URL, json=body)
        self.assertEqual(resp.status_code, 422)

    @patch("main.search_journeys",
           side_effect=ValueError("Invalid destination stop ID."))
    @patch("main.get_current_weather", return_value=_good_weather())
    def test_invalid_destination_returns_422(self, mock_wx, mock_sj):
        body = {**VALID_BODY, "destination_id": "INVALID"}
        resp = client.post(URL, json=body)
        self.assertEqual(resp.status_code, 422)

    def test_blank_origin_returns_422(self):
        body = {**VALID_BODY, "origin_id": ""}
        resp = client.post(URL, json=body)
        self.assertEqual(resp.status_code, 422)

    def test_blank_destination_returns_422(self):
        body = {**VALID_BODY, "destination_id": ""}
        resp = client.post(URL, json=body)
        self.assertEqual(resp.status_code, 422)

    def test_negative_selected_index_returns_422(self):
        body = {**VALID_BODY, "selected_index": -1}
        resp = client.post(URL, json=body)
        self.assertEqual(resp.status_code, 422)

    def test_same_origin_destination_returns_422(self):
        """search_journeys raises ValueError for same origin/destination."""
        with patch("main.search_journeys",
                   side_effect=ValueError("Origin and destination cannot be the same.")):
            body = {**VALID_BODY, "origin_id": "X", "destination_id": "X"}
            resp = client.post(URL, json=body)
        self.assertEqual(resp.status_code, 422)

    def test_malformed_datetime_returns_422(self):
        body = {**VALID_BODY, "current_datetime": "not-a-date"}
        resp = client.post(URL, json=body)
        self.assertEqual(resp.status_code, 422)


# ---------------------------------------------------------------------------
# TEST 3 — Empty journey results
# ---------------------------------------------------------------------------

class TestEmptyJourneyResults(unittest.TestCase):

    @patch("main.get_current_weather", return_value=_good_weather())
    @patch("main.search_journeys",
           return_value=pd.DataFrame(columns=[
               "journey_type", "origin_stop_id", "destination_stop_id",
               "departure_datetime", "arrival_datetime", "journey_minutes",
               "route_details", "transfer_stop", "transfer_wait_minutes",
               "first_trip_id", "second_trip_id",
           ]))
    def test_empty_results_returns_200(self, mock_sj, mock_wx):
        """Empty GTFS results should produce 200 with INSUFFICIENT_DATA action."""
        resp = client.post(URL, json=VALID_BODY)
        self.assertEqual(resp.status_code, 200)

    @patch("main.get_current_weather", return_value=_good_weather())
    @patch("main.search_journeys",
           return_value=pd.DataFrame(columns=[
               "journey_type", "origin_stop_id", "destination_stop_id",
               "departure_datetime", "arrival_datetime", "journey_minutes",
               "route_details", "transfer_stop", "transfer_wait_minutes",
               "first_trip_id", "second_trip_id",
           ]))
    def test_empty_results_action_is_insufficient(self, mock_sj, mock_wx):
        resp = client.post(URL, json=VALID_BODY)
        self.assertEqual(resp.json()["action"], "INSUFFICIENT_DATA")

    @patch("main.get_current_weather", return_value=_good_weather())
    @patch("main.search_journeys",
           return_value=pd.DataFrame(columns=[
               "journey_type", "origin_stop_id", "destination_stop_id",
               "departure_datetime", "arrival_datetime", "journey_minutes",
               "route_details", "transfer_stop", "transfer_wait_minutes",
               "first_trip_id", "second_trip_id",
           ]))
    def test_empty_results_journey_count_zero(self, mock_sj, mock_wx):
        resp = client.post(URL, json=VALID_BODY)
        self.assertEqual(resp.json()["journey_count"], 0)

    @patch("main.get_current_weather", return_value=_good_weather())
    @patch("main.search_journeys",
           return_value=pd.DataFrame(columns=[
               "journey_type", "origin_stop_id", "destination_stop_id",
               "departure_datetime", "arrival_datetime", "journey_minutes",
               "route_details", "transfer_stop", "transfer_wait_minutes",
               "first_trip_id", "second_trip_id",
           ]))
    def test_empty_results_has_reasons(self, mock_sj, mock_wx):
        resp = client.post(URL, json=VALID_BODY)
        self.assertGreater(len(resp.json()["reasons"]), 0)


# ---------------------------------------------------------------------------
# TEST 4 — Weather API failure
# ---------------------------------------------------------------------------

class TestWeatherAPIFailure(unittest.TestCase):

    @patch("main.get_current_weather", return_value=_failed_weather())
    @patch("main.search_journeys",     return_value=_make_enriched_df())
    def test_weather_failure_still_returns_200(self, mock_sj, mock_wx):
        resp = client.post(URL, json=VALID_BODY)
        self.assertEqual(resp.status_code, 200)

    @patch("main.get_current_weather", return_value=_failed_weather())
    @patch("main.search_journeys",     return_value=_make_enriched_df())
    def test_weather_failure_marks_unavailable(self, mock_sj, mock_wx):
        resp = client.post(URL, json=VALID_BODY)
        ctx = resp.json()["weather_context"]
        self.assertFalse(ctx["available"])

    @patch("main.get_current_weather", return_value=_failed_weather())
    @patch("main.search_journeys",     return_value=_make_enriched_df())
    def test_weather_failure_risk_level_none(self, mock_sj, mock_wx):
        resp = client.post(URL, json=VALID_BODY)
        ctx = resp.json()["weather_context"]
        self.assertIsNone(ctx["risk_level"])

    @patch("main.get_current_weather", return_value=_failed_weather())
    @patch("main.search_journeys",     return_value=_make_enriched_df())
    def test_weather_failure_does_not_affect_action(self, mock_sj, mock_wx):
        """Decision action must still be present even with no weather data."""
        resp = client.post(URL, json=VALID_BODY)
        self.assertIn(resp.json()["action"],
                      {"WAIT", "SWITCH", "INSUFFICIENT_DATA"})

    @patch("main.get_current_weather", side_effect=Exception("Unexpected crash"))
    @patch("main.search_journeys",     return_value=_make_enriched_df())
    def test_weather_exception_handled_gracefully(self, mock_sj, mock_wx):
        """An unexpected exception from get_current_weather must not 500."""
        resp = client.post(URL, json=VALID_BODY)
        self.assertEqual(resp.status_code, 200)
        self.assertIn(resp.json()["action"],
                      {"WAIT", "SWITCH", "INSUFFICIENT_DATA"})

    @patch("main.get_current_weather", return_value=_failed_weather())
    @patch("main.search_journeys",     return_value=_make_enriched_df())
    def test_disclaimer_present_even_on_weather_failure(self, mock_sj, mock_wx):
        resp = client.post(URL, json=VALID_BODY)
        ctx = resp.json()["weather_context"]
        self.assertIn("unavailable", ctx["risk_disclaimer"].lower())


# ---------------------------------------------------------------------------
# COMMUNITY-REPORT FIXTURES
# ---------------------------------------------------------------------------

def _active_reports_success(reports=None):
    if reports is None:
        reports = [
            {
                "report_id":   "uuid-aaa",
                "category":    "BUS_MISSING",
                "route_id":    None,
                "stop_id":     "STOP_A",
                "description": "Bus did not arrive.",
                "created_at":  "2026-12-17T09:00:00Z",
                "expires_at":  "2026-12-17T10:30:00Z",
                "status":      "active",
                "disclaimer":  "Unverified community observation.",
            }
        ]
    return {
        "success":      True,
        "reports":      reports,
        "total":        len(reports),
        "filters_used": {"route_id": None, "stop_id": "STOP_A"},
        "disclaimer":   "Reports are unverified community observations.",
    }


def _active_reports_failure():
    return {
        "success":      False,
        "error_type":   "storage",
        "error_detail": "Could not read report store.",
    }


# ---------------------------------------------------------------------------
# TEST 5 — Community reports in decision response
# ---------------------------------------------------------------------------

class TestCommunityReportsInDecision(unittest.TestCase):

    @patch("main.get_active_reports",  return_value=_active_reports_success())
    @patch("main.get_current_weather", return_value=_good_weather())
    @patch("main.search_journeys",     return_value=_make_enriched_df())
    def test_community_reports_field_present(self, mock_sj, mock_wx, mock_gar):
        resp = client.post(URL, json=VALID_BODY)
        self.assertEqual(resp.status_code, 200)
        self.assertIn("community_reports", resp.json())

    @patch("main.get_active_reports",  return_value=_active_reports_success())
    @patch("main.get_current_weather", return_value=_good_weather())
    @patch("main.search_journeys",     return_value=_make_enriched_df())
    def test_reports_returned_as_list(self, mock_sj, mock_wx, mock_gar):
        resp = client.post(URL, json=VALID_BODY)
        self.assertIsInstance(resp.json()["community_reports"], list)

    @patch("main.get_active_reports",  return_value=_active_reports_success())
    @patch("main.get_current_weather", return_value=_good_weather())
    @patch("main.search_journeys",     return_value=_make_enriched_df())
    def test_one_active_report_returned(self, mock_sj, mock_wx, mock_gar):
        resp = client.post(URL, json=VALID_BODY)
        self.assertEqual(len(resp.json()["community_reports"]), 1)

    @patch("main.get_active_reports",  return_value=_active_reports_success())
    @patch("main.get_current_weather", return_value=_good_weather())
    @patch("main.search_journeys",     return_value=_make_enriched_df())
    def test_report_category_present(self, mock_sj, mock_wx, mock_gar):
        resp = client.post(URL, json=VALID_BODY)
        report = resp.json()["community_reports"][0]
        self.assertEqual(report["category"], "BUS_MISSING")

    @patch("main.get_active_reports",  return_value=_active_reports_success())
    @patch("main.get_current_weather", return_value=_good_weather())
    @patch("main.search_journeys",     return_value=_make_enriched_df())
    def test_get_active_reports_called_with_origin_stop(self, mock_sj, mock_wx, mock_gar):
        """get_active_reports must be called with stop_id=origin_id."""
        client.post(URL, json=VALID_BODY)
        mock_gar.assert_called_once()
        _, kwargs = mock_gar.call_args
        self.assertEqual(kwargs.get("stop_id"), "STOP_A")

    @patch("main.get_active_reports",  return_value=_active_reports_success())
    @patch("main.get_current_weather", return_value=_good_weather())
    @patch("main.search_journeys",     return_value=_make_enriched_df())
    def test_decision_action_unaffected_by_reports(self, mock_sj, mock_wx, mock_gar):
        """Community reports must not change the WAIT/SWITCH action."""
        resp = client.post(URL, json=VALID_BODY)
        self.assertIn(resp.json()["action"], {"WAIT", "SWITCH", "INSUFFICIENT_DATA"})

    # --- No active reports ---

    @patch("main.get_active_reports",  return_value=_active_reports_success(reports=[]))
    @patch("main.get_current_weather", return_value=_good_weather())
    @patch("main.search_journeys",     return_value=_make_enriched_df())
    def test_no_active_reports_returns_empty_list(self, mock_sj, mock_wx, mock_gar):
        resp = client.post(URL, json=VALID_BODY)
        self.assertEqual(resp.status_code, 200)
        self.assertEqual(resp.json()["community_reports"], [])

    @patch("main.get_active_reports",  return_value=_active_reports_success(reports=[]))
    @patch("main.get_current_weather", return_value=_good_weather())
    @patch("main.search_journeys",     return_value=_make_enriched_df())
    def test_no_reports_does_not_affect_decision(self, mock_sj, mock_wx, mock_gar):
        resp = client.post(URL, json=VALID_BODY)
        self.assertIn(resp.json()["action"], {"WAIT", "SWITCH", "INSUFFICIENT_DATA"})

    # --- Community service returns an error dict ---

    @patch("main.get_active_reports",  return_value=_active_reports_failure())
    @patch("main.get_current_weather", return_value=_good_weather())
    @patch("main.search_journeys",     return_value=_make_enriched_df())
    def test_community_service_error_still_200(self, mock_sj, mock_wx, mock_gar):
        """A storage error from get_active_reports must not affect the response."""
        resp = client.post(URL, json=VALID_BODY)
        self.assertEqual(resp.status_code, 200)

    @patch("main.get_active_reports",  return_value=_active_reports_failure())
    @patch("main.get_current_weather", return_value=_good_weather())
    @patch("main.search_journeys",     return_value=_make_enriched_df())
    def test_community_service_error_gives_empty_list(self, mock_sj, mock_wx, mock_gar):
        resp = client.post(URL, json=VALID_BODY)
        self.assertEqual(resp.json()["community_reports"], [])

    @patch("main.get_active_reports",  return_value=_active_reports_failure())
    @patch("main.get_current_weather", return_value=_good_weather())
    @patch("main.search_journeys",     return_value=_make_enriched_df())
    def test_community_service_error_action_still_valid(self, mock_sj, mock_wx, mock_gar):
        resp = client.post(URL, json=VALID_BODY)
        self.assertIn(resp.json()["action"], {"WAIT", "SWITCH", "INSUFFICIENT_DATA"})

    # --- Unexpected community service exception ---

    @patch("main.get_active_reports",  side_effect=Exception("store exploded"))
    @patch("main.get_current_weather", return_value=_good_weather())
    @patch("main.search_journeys",     return_value=_make_enriched_df())
    def test_community_service_exception_still_200(self, mock_sj, mock_wx, mock_gar):
        resp = client.post(URL, json=VALID_BODY)
        self.assertEqual(resp.status_code, 200)

    @patch("main.get_active_reports",  side_effect=Exception("store exploded"))
    @patch("main.get_current_weather", return_value=_good_weather())
    @patch("main.search_journeys",     return_value=_make_enriched_df())
    def test_community_service_exception_empty_list(self, mock_sj, mock_wx, mock_gar):
        resp = client.post(URL, json=VALID_BODY)
        self.assertEqual(resp.json()["community_reports"], [])

    @patch("main.get_active_reports",  side_effect=Exception("store exploded"))
    @patch("main.get_current_weather", return_value=_good_weather())
    @patch("main.search_journeys",     return_value=_make_enriched_df())
    def test_community_service_exception_action_still_valid(self, mock_sj, mock_wx, mock_gar):
        resp = client.post(URL, json=VALID_BODY)
        self.assertIn(resp.json()["action"], {"WAIT", "SWITCH", "INSUFFICIENT_DATA"})


# ---------------------------------------------------------------------------
# TEST — Existing endpoints still work
# ---------------------------------------------------------------------------

class TestExistingEndpointsUnchanged(unittest.TestCase):
    """Smoke-test that the existing endpoints were not broken."""

    def test_health_still_returns_200(self):
        resp = client.get("/health")
        self.assertEqual(resp.status_code, 200)
        self.assertEqual(resp.json()["status"], "ok")

    def test_journeys_search_still_exists(self):
        """POST /journeys/search must still be reachable (422 on bad IDs is fine)."""
        resp = client.post("/journeys/search", json={
            "origin_id": "", "destination_id": "X"
        })
        # 422 from Pydantic validation confirms route still exists.
        self.assertIn(resp.status_code, {200, 422, 503})


# ---------------------------------------------------------------------------

if __name__ == "__main__":
    unittest.main(verbosity=2)
