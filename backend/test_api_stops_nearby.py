"""
WaitWise AI – API tests for GET /stops/nearby
===============================================
Uses FastAPI TestClient; no real GTFS files are read.

get_stops_nearby is patched for every test so the stop-data cache and
filesystem are never touched.  The patch target is main.get_stops_nearby
because that is the name bound in main.py at import time.

Run with:
    .venv\\Scripts\\python.exe -m pytest test_api_stops_nearby.py -v
Or:
    .venv\\Scripts\\python.exe -m unittest test_api_stops_nearby -v
"""

import os
import sys
import unittest
from unittest.mock import patch

sys.path.insert(0, os.path.dirname(__file__))

from fastapi.testclient import TestClient
from main import app

client = TestClient(app, raise_server_exceptions=False)

URL = "/stops/nearby"

# ---------------------------------------------------------------------------
# SHARED MOCK PAYLOADS  (mirror the exact structure of get_stops_nearby)
# ---------------------------------------------------------------------------

def _success(stops=None, latitude=28.6139, longitude=77.2090,
             radius_km=2.0):
    if stops is None:
        stops = [
            {
                "stop_id":     "1001",
                "stop_code":   "DL001",
                "stop_name":   "Kashmere Gate",
                "stop_lat":    28.6141,
                "stop_lon":    77.2287,
                "distance_km": 0.1823,
            },
            {
                "stop_id":     "1002",
                "stop_code":   "DL002",
                "stop_name":   "Delhi Gate",
                "stop_lat":    28.6378,
                "stop_lon":    77.2425,
                "distance_km": 0.9541,
            },
        ]
    return {
        "success":   True,
        "latitude":  latitude,
        "longitude": longitude,
        "radius_km": radius_km,
        "results":   stops,
        "total":     len(stops),
        "data_note": (
            "Results are from the static GTFS schedule. "
            "Distances are straight-line (Haversine) approximations."
        ),
    }


def _validation_failure(detail="latitude must be between -90 and 90, got 999.0."):
    return {
        "success":      False,
        "error_type":   "validation",
        "error_detail": detail,
    }


def _data_unavailable():
    return {
        "success":      False,
        "error_type":   "data_unavailable",
        "error_detail": "GTFS stops file not found.",
    }


# Valid Delhi-area coordinates used throughout
VALID_PARAMS = {"latitude": 28.6139, "longitude": 77.2090}


# ---------------------------------------------------------------------------
# TEST 1 — Successful nearby-stop lookup
# ---------------------------------------------------------------------------

class TestNearbyStopsSuccess(unittest.TestCase):

    @patch("main.get_stops_nearby", return_value=_success())
    def test_status_200(self, mock_gsn):
        resp = client.get(URL, params=VALID_PARAMS)
        self.assertEqual(resp.status_code, 200)

    @patch("main.get_stops_nearby", return_value=_success())
    def test_response_contains_stops_key(self, mock_gsn):
        resp = client.get(URL, params=VALID_PARAMS)
        self.assertIn("stops", resp.json())

    @patch("main.get_stops_nearby", return_value=_success())
    def test_stops_is_a_list(self, mock_gsn):
        resp = client.get(URL, params=VALID_PARAMS)
        self.assertIsInstance(resp.json()["stops"], list)

    @patch("main.get_stops_nearby", return_value=_success())
    def test_total_matches_stops_length(self, mock_gsn):
        resp = client.get(URL, params=VALID_PARAMS)
        body = resp.json()
        self.assertEqual(body["total"], len(body["stops"]))

    @patch("main.get_stops_nearby", return_value=_success())
    def test_stop_fields_present(self, mock_gsn):
        resp = client.get(URL, params=VALID_PARAMS)
        stop = resp.json()["stops"][0]
        for field in ("stop_id", "stop_name", "stop_lat",
                      "stop_lon", "distance_km"):
            self.assertIn(field, stop, msg=f"Missing field: {field}")

    @patch("main.get_stops_nearby", return_value=_success())
    def test_latitude_echoed(self, mock_gsn):
        resp = client.get(URL, params=VALID_PARAMS)
        self.assertAlmostEqual(resp.json()["latitude"], 28.6139, places=4)

    @patch("main.get_stops_nearby", return_value=_success())
    def test_longitude_echoed(self, mock_gsn):
        resp = client.get(URL, params=VALID_PARAMS)
        self.assertAlmostEqual(resp.json()["longitude"], 77.2090, places=4)

    @patch("main.get_stops_nearby", return_value=_success())
    def test_radius_km_present(self, mock_gsn):
        resp = client.get(URL, params=VALID_PARAMS)
        self.assertIn("radius_km", resp.json())

    @patch("main.get_stops_nearby", return_value=_success())
    def test_data_note_present(self, mock_gsn):
        resp = client.get(URL, params=VALID_PARAMS)
        self.assertIn("data_note", resp.json())

    @patch("main.get_stops_nearby", return_value=_success())
    def test_service_called_with_correct_coords(self, mock_gsn):
        client.get(URL, params=VALID_PARAMS)
        mock_gsn.assert_called_once()
        _, kwargs = mock_gsn.call_args
        self.assertAlmostEqual(kwargs["latitude"],  28.6139, places=4)
        self.assertAlmostEqual(kwargs["longitude"], 77.2090, places=4)

    @patch("main.get_stops_nearby", return_value=_success(
        radius_km=1.0,
        stops=[{
            "stop_id": "1001", "stop_code": "DL001",
            "stop_name": "Kashmere Gate",
            "stop_lat": 28.6141, "stop_lon": 77.2287,
            "distance_km": 0.18,
        }]
    ))
    def test_custom_radius_km_forwarded(self, mock_gsn):
        resp = client.get(URL, params={**VALID_PARAMS, "radius_km": 1.0})
        self.assertEqual(resp.status_code, 200)
        _, kwargs = mock_gsn.call_args
        self.assertAlmostEqual(kwargs["radius_km"], 1.0, places=2)

    @patch("main.get_stops_nearby", return_value=_success(
        stops=[{
            "stop_id": "1001", "stop_code": "DL001",
            "stop_name": "Kashmere Gate",
            "stop_lat": 28.6141, "stop_lon": 77.2287,
            "distance_km": 0.18,
        }]
    ))
    def test_custom_limit_forwarded(self, mock_gsn):
        resp = client.get(URL, params={**VALID_PARAMS, "limit": 5})
        self.assertEqual(resp.status_code, 200)
        _, kwargs = mock_gsn.call_args
        self.assertEqual(kwargs["limit"], 5)

    @patch("main.get_stops_nearby", return_value=_success())
    def test_stops_ordered_by_distance(self, mock_gsn):
        resp = client.get(URL, params=VALID_PARAMS)
        distances = [s["distance_km"] for s in resp.json()["stops"]]
        self.assertEqual(distances, sorted(distances))


# ---------------------------------------------------------------------------
# TEST 2 — No stops within radius
# ---------------------------------------------------------------------------

class TestNoNearbyStops(unittest.TestCase):

    @patch("main.get_stops_nearby", return_value=_success(stops=[]))
    def test_empty_results_returns_200(self, mock_gsn):
        resp = client.get(URL, params=VALID_PARAMS)
        self.assertEqual(resp.status_code, 200)

    @patch("main.get_stops_nearby", return_value=_success(stops=[]))
    def test_empty_stops_list(self, mock_gsn):
        resp = client.get(URL, params=VALID_PARAMS)
        self.assertEqual(resp.json()["stops"], [])

    @patch("main.get_stops_nearby", return_value=_success(stops=[]))
    def test_total_is_zero(self, mock_gsn):
        resp = client.get(URL, params=VALID_PARAMS)
        self.assertEqual(resp.json()["total"], 0)

    @patch("main.get_stops_nearby", return_value=_success(stops=[]))
    def test_coords_still_echoed_on_empty(self, mock_gsn):
        resp = client.get(URL, params=VALID_PARAMS)
        body = resp.json()
        self.assertIn("latitude",  body)
        self.assertIn("longitude", body)
        self.assertIn("radius_km", body)


# ---------------------------------------------------------------------------
# TEST 3 — Missing required parameters
# ---------------------------------------------------------------------------

class TestMissingRequiredParams(unittest.TestCase):

    def test_missing_latitude_returns_422(self):
        resp = client.get(URL, params={"longitude": 77.2090})
        self.assertEqual(resp.status_code, 422)

    def test_missing_longitude_returns_422(self):
        resp = client.get(URL, params={"latitude": 28.6139})
        self.assertEqual(resp.status_code, 422)

    def test_missing_both_returns_422(self):
        resp = client.get(URL)
        self.assertEqual(resp.status_code, 422)


# ---------------------------------------------------------------------------
# TEST 4 — Invalid coordinate values
# ---------------------------------------------------------------------------

class TestInvalidCoordinates(unittest.TestCase):

    @patch("main.get_stops_nearby", return_value=_validation_failure(
        "latitude must be between -90 and 90, got 999.0."
    ))
    def test_latitude_out_of_range_returns_422(self, mock_gsn):
        resp = client.get(URL, params={"latitude": 999.0, "longitude": 77.2090})
        self.assertEqual(resp.status_code, 422)

    @patch("main.get_stops_nearby", return_value=_validation_failure(
        "longitude must be between -180 and 180, got 999.0."
    ))
    def test_longitude_out_of_range_returns_422(self, mock_gsn):
        resp = client.get(URL, params={"latitude": 28.6139, "longitude": 999.0})
        self.assertEqual(resp.status_code, 422)

    def test_non_numeric_latitude_returns_422(self):
        """FastAPI rejects non-float path params before reaching the handler."""
        resp = client.get(URL, params={"latitude": "abc", "longitude": 77.2090})
        self.assertEqual(resp.status_code, 422)

    def test_non_numeric_longitude_returns_422(self):
        resp = client.get(URL, params={"latitude": 28.6139, "longitude": "xyz"})
        self.assertEqual(resp.status_code, 422)

    @patch("main.get_stops_nearby", return_value=_validation_failure(
        "latitude and longitude must be numeric."
    ))
    def test_validation_detail_present(self, mock_gsn):
        resp = client.get(URL, params={"latitude": 999.0, "longitude": 77.2090})
        detail = resp.json().get("detail", "")
        self.assertTrue(len(str(detail)) > 0)


# ---------------------------------------------------------------------------
# TEST 5 — GTFS data unavailable
# ---------------------------------------------------------------------------

class TestDataUnavailable(unittest.TestCase):

    @patch("main.get_stops_nearby", return_value=_data_unavailable())
    def test_data_unavailable_returns_503(self, mock_gsn):
        resp = client.get(URL, params=VALID_PARAMS)
        self.assertEqual(resp.status_code, 503)

    @patch("main.get_stops_nearby", return_value=_data_unavailable())
    def test_data_unavailable_detail_present(self, mock_gsn):
        resp = client.get(URL, params=VALID_PARAMS)
        self.assertTrue(len(str(resp.json().get("detail", ""))) > 0)

    @patch("main.get_stops_nearby", side_effect=Exception("GTFS exploded"))
    def test_unexpected_exception_returns_500(self, mock_gsn):
        resp = client.get(URL, params=VALID_PARAMS)
        self.assertIn(resp.status_code, {500, 503})


# ---------------------------------------------------------------------------
# TEST 6 — CORS headers present on this endpoint
# ---------------------------------------------------------------------------

class TestCORSOnNearbyEndpoint(unittest.TestCase):
    """
    Confirms the new endpoint inherits the existing CORS middleware.
    Uses the default allowed origin (http://localhost:5173).
    """

    ORIGIN = "http://localhost:5173"

    @patch("main.get_stops_nearby", return_value=_success())
    def test_cors_header_present_on_success(self, mock_gsn):
        resp = client.get(
            URL,
            params=VALID_PARAMS,
            headers={"Origin": self.ORIGIN},
        )
        self.assertIn("access-control-allow-origin", resp.headers)

    @patch("main.get_stops_nearby", return_value=_success())
    def test_cors_origin_value_correct(self, mock_gsn):
        resp = client.get(
            URL,
            params=VALID_PARAMS,
            headers={"Origin": self.ORIGIN},
        )
        self.assertEqual(
            resp.headers["access-control-allow-origin"],
            self.ORIGIN,
        )

    def test_preflight_returns_200(self):
        resp = client.options(URL, headers={
            "Origin":                        self.ORIGIN,
            "Access-Control-Request-Method": "GET",
        })
        self.assertEqual(resp.status_code, 200)
        self.assertIn("access-control-allow-origin", resp.headers)


# ---------------------------------------------------------------------------
# TEST 7 — Existing endpoints unaffected
# ---------------------------------------------------------------------------

class TestExistingEndpointsUnchanged(unittest.TestCase):

    def test_health_still_200(self):
        resp = client.get("/health")
        self.assertEqual(resp.status_code, 200)
        self.assertEqual(resp.json()["status"], "ok")

    def test_stops_search_still_exists(self):
        resp = client.get("/stops/search", params={"q": "gate"})
        self.assertIn(resp.status_code, {200, 422, 503})

    def test_reports_get_still_exists(self):
        resp = client.get("/reports")
        self.assertIn(resp.status_code, {200, 503})


# ---------------------------------------------------------------------------
# TEST 8 — HTTP-level boundary validation for /stops/nearby
# ---------------------------------------------------------------------------

class TestNearbyBoundaryValidation(unittest.TestCase):
    """
    FastAPI now rejects out-of-range values before the service is called.
    Tests cover exact boundary values for all four numeric parameters.
    """

    # --- latitude boundaries ---

    @patch("main.get_stops_nearby", return_value=_success())
    def test_latitude_minus_90_accepted(self, mock_gsn):
        resp = client.get(URL, params={"latitude": -90.0, "longitude": 0.0})
        self.assertEqual(resp.status_code, 200)

    @patch("main.get_stops_nearby", return_value=_success())
    def test_latitude_plus_90_accepted(self, mock_gsn):
        resp = client.get(URL, params={"latitude": 90.0, "longitude": 0.0})
        self.assertEqual(resp.status_code, 200)

    def test_latitude_below_minus_90_returns_422(self):
        resp = client.get(URL, params={"latitude": -90.1, "longitude": 0.0})
        self.assertEqual(resp.status_code, 422)

    def test_latitude_above_plus_90_returns_422(self):
        resp = client.get(URL, params={"latitude": 90.1, "longitude": 0.0})
        self.assertEqual(resp.status_code, 422)

    # --- longitude boundaries ---

    @patch("main.get_stops_nearby", return_value=_success())
    def test_longitude_minus_180_accepted(self, mock_gsn):
        resp = client.get(URL, params={"latitude": 0.0, "longitude": -180.0})
        self.assertEqual(resp.status_code, 200)

    @patch("main.get_stops_nearby", return_value=_success())
    def test_longitude_plus_180_accepted(self, mock_gsn):
        resp = client.get(URL, params={"latitude": 0.0, "longitude": 180.0})
        self.assertEqual(resp.status_code, 200)

    def test_longitude_below_minus_180_returns_422(self):
        resp = client.get(URL, params={"latitude": 0.0, "longitude": -180.1})
        self.assertEqual(resp.status_code, 422)

    def test_longitude_above_plus_180_returns_422(self):
        resp = client.get(URL, params={"latitude": 0.0, "longitude": 180.1})
        self.assertEqual(resp.status_code, 422)

    # --- radius_km boundaries ---

    @patch("main.get_stops_nearby", return_value=_success())
    def test_radius_km_minimum_accepted(self, mock_gsn):
        """radius_km must be > 0; 0.01 is the smallest practical value."""
        resp = client.get(URL, params={**VALID_PARAMS, "radius_km": 0.01})
        self.assertEqual(resp.status_code, 200)

    @patch("main.get_stops_nearby", return_value=_success())
    def test_radius_km_50_accepted(self, mock_gsn):
        resp = client.get(URL, params={**VALID_PARAMS, "radius_km": 50.0})
        self.assertEqual(resp.status_code, 200)

    def test_radius_km_zero_returns_422(self):
        resp = client.get(URL, params={**VALID_PARAMS, "radius_km": 0.0})
        self.assertEqual(resp.status_code, 422)

    def test_radius_km_negative_returns_422(self):
        resp = client.get(URL, params={**VALID_PARAMS, "radius_km": -1.0})
        self.assertEqual(resp.status_code, 422)

    def test_radius_km_above_50_returns_422(self):
        resp = client.get(URL, params={**VALID_PARAMS, "radius_km": 50.1})
        self.assertEqual(resp.status_code, 422)

    # --- limit boundaries ---

    @patch("main.get_stops_nearby", return_value=_success())
    def test_limit_1_accepted(self, mock_gsn):
        resp = client.get(URL, params={**VALID_PARAMS, "limit": 1})
        self.assertEqual(resp.status_code, 200)

    @patch("main.get_stops_nearby", return_value=_success())
    def test_limit_200_accepted(self, mock_gsn):
        resp = client.get(URL, params={**VALID_PARAMS, "limit": 200})
        self.assertEqual(resp.status_code, 200)

    def test_limit_zero_returns_422(self):
        resp = client.get(URL, params={**VALID_PARAMS, "limit": 0})
        self.assertEqual(resp.status_code, 422)

    def test_limit_negative_returns_422(self):
        resp = client.get(URL, params={**VALID_PARAMS, "limit": -1})
        self.assertEqual(resp.status_code, 422)

    def test_limit_201_returns_422(self):
        resp = client.get(URL, params={**VALID_PARAMS, "limit": 201})
        self.assertEqual(resp.status_code, 422)

    def test_limit_9999_returns_422(self):
        resp = client.get(URL, params={**VALID_PARAMS, "limit": 9999})
        self.assertEqual(resp.status_code, 422)

    def test_non_integer_limit_returns_422(self):
        resp = client.get(URL, params={**VALID_PARAMS, "limit": "bad"})
        self.assertEqual(resp.status_code, 422)


# ---------------------------------------------------------------------------

if __name__ == "__main__":
    unittest.main(verbosity=2)
