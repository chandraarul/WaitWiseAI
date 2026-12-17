"""
WaitWise AI – Weather Service Tests
=====================================
Focused tests for weather_service.py.

All tests mock urllib so they do not depend on internet availability.

Run with:
    .venv\\Scripts\\python.exe -m pytest backend/test_weather_service.py -v

Or from inside the backend directory:
    ../.venv/Scripts/python.exe -m pytest test_weather_service.py -v
"""

import json
import sys
import unittest
import urllib.error
import urllib.request
from unittest.mock import MagicMock, patch

# ---------------------------------------------------------------------------
# Make the backend package importable when running from the repo root.
# ---------------------------------------------------------------------------
import os
sys.path.insert(0, os.path.join(os.path.dirname(__file__)))

import weather_service as ws
from weather_service import (
    _classify_risk,
    _extract_latest_hour,
    _fetch_raw,
    get_current_weather,
)


# ---------------------------------------------------------------------------
# HELPERS
# ---------------------------------------------------------------------------

def _make_hourly_response(
    times=None,
    visibility=None,
    temperature_2m=None,
    relative_humidity_2m=None,
    dew_point_2m=None,
    wind_speed_10m=None,
    precipitation=None,
    weather_code=None,
) -> dict:
    """
    Build a minimal Open-Meteo-style response dict for testing.
    Each variable list must have the same length as *times*.
    """
    if times is None:
        # 24-hour list covering a full day; we use a fixed reference day.
        times = [f"2026-12-17T{h:02d}:00" for h in range(24)]

    n = len(times)

    def _fill(value):
        """Repeat a scalar n times; use as-is if already a list."""
        if value is None:
            return [None] * n
        if isinstance(value, list):
            return value
        return [value] * n

    return {
        "latitude": ws.DELHI_LATITUDE,
        "longitude": ws.DELHI_LONGITUDE,
        "timezone": ws.DELHI_TIMEZONE,
        "hourly": {
            "time":                  times,
            "visibility":            _fill(visibility),
            "temperature_2m":        _fill(temperature_2m),
            "relative_humidity_2m":  _fill(relative_humidity_2m),
            "dew_point_2m":          _fill(dew_point_2m),
            "wind_speed_10m":        _fill(wind_speed_10m),
            "precipitation":         _fill(precipitation),
            "weather_code":          _fill(weather_code),
        },
    }


def _mock_urlopen(response_dict: dict):
    """
    Return a context-manager mock for urllib.request.urlopen that yields
    the given dict as a JSON response body.
    """
    body = json.dumps(response_dict).encode("utf-8")
    mock_resp = MagicMock()
    mock_resp.read.return_value = body
    mock_resp.__enter__ = lambda s: s
    mock_resp.__exit__ = MagicMock(return_value=False)
    return mock_resp


# ---------------------------------------------------------------------------
# TEST 1 — Successful weather response
# ---------------------------------------------------------------------------

class TestSuccessfulResponse(unittest.TestCase):
    """get_current_weather() returns a fully populated success dict."""

    def setUp(self):
        self.api_data = _make_hourly_response(
            visibility=4000,
            temperature_2m=18.5,
            relative_humidity_2m=65.0,
            dew_point_2m=11.9,
            wind_speed_10m=10.0,
            precipitation=0.0,
            weather_code=1,
        )

    @patch("urllib.request.urlopen")
    def test_success_flag_is_true(self, mock_open):
        mock_open.return_value = _mock_urlopen(self.api_data)
        result = get_current_weather()
        self.assertTrue(result["success"])

    @patch("urllib.request.urlopen")
    def test_all_top_level_keys_present(self, mock_open):
        mock_open.return_value = _mock_urlopen(self.api_data)
        result = get_current_weather()
        required_keys = {
            "success", "observation_time", "fetch_time_utc",
            "data_source", "location", "weather", "units",
            "risk_level", "risk_reasons", "unavailable_fields",
            "risk_disclaimer",
        }
        self.assertEqual(required_keys, required_keys & set(result.keys()))

    @patch("urllib.request.urlopen")
    def test_weather_values_are_floats(self, mock_open):
        mock_open.return_value = _mock_urlopen(self.api_data)
        result = get_current_weather()
        w = result["weather"]
        self.assertIsInstance(w["temperature_c"], float)
        self.assertIsInstance(w["relative_humidity_pct"], float)
        self.assertIsInstance(w["visibility_m"], float)
        self.assertIsInstance(w["wind_speed_kmph"], float)

    @patch("urllib.request.urlopen")
    def test_units_dict_present(self, mock_open):
        mock_open.return_value = _mock_urlopen(self.api_data)
        result = get_current_weather()
        u = result["units"]
        self.assertIn("visibility_m", u)
        self.assertEqual(u["visibility_m"], "metres")
        self.assertEqual(u["wind_speed_kmph"], "km/h")

    @patch("urllib.request.urlopen")
    def test_location_is_delhi(self, mock_open):
        mock_open.return_value = _mock_urlopen(self.api_data)
        result = get_current_weather()
        loc = result["location"]
        self.assertAlmostEqual(loc["latitude"],  28.6139, places=4)
        self.assertAlmostEqual(loc["longitude"], 77.2090, places=4)
        self.assertEqual(loc["timezone"], "Asia/Kolkata")

    @patch("urllib.request.urlopen")
    def test_risk_disclaimer_present(self, mock_open):
        mock_open.return_value = _mock_urlopen(self.api_data)
        result = get_current_weather()
        self.assertIn("does not indicate bus delays", result["risk_disclaimer"])

    @patch("urllib.request.urlopen")
    def test_data_source_is_open_meteo(self, mock_open):
        mock_open.return_value = _mock_urlopen(self.api_data)
        result = get_current_weather()
        self.assertIn("open-meteo.com", result["data_source"].lower())

    @patch("urllib.request.urlopen")
    def test_unavailable_fields_is_empty_list(self, mock_open):
        mock_open.return_value = _mock_urlopen(self.api_data)
        result = get_current_weather()
        self.assertEqual(result["unavailable_fields"], [])

    @patch("urllib.request.urlopen")
    def test_risk_level_is_valid_string(self, mock_open):
        mock_open.return_value = _mock_urlopen(self.api_data)
        result = get_current_weather()
        self.assertIn(result["risk_level"], {"low", "moderate", "high"})

    @patch("urllib.request.urlopen")
    def test_weather_description_populated(self, mock_open):
        mock_open.return_value = _mock_urlopen(self.api_data)
        result = get_current_weather()
        self.assertIsNotNone(result["weather"]["weather_description"])


# ---------------------------------------------------------------------------
# TEST 2 — Missing weather values (all None from API)
# ---------------------------------------------------------------------------

class TestMissingWeatherValues(unittest.TestCase):
    """
    When the API returns None for every variable (e.g. partial outage),
    the function must still succeed and report all fields as unavailable.
    """

    def _api_data_all_none(self):
        return _make_hourly_response()  # all variables default to None

    @patch("urllib.request.urlopen")
    def test_success_true_when_all_values_none(self, mock_open):
        mock_open.return_value = _mock_urlopen(self._api_data_all_none())
        result = get_current_weather()
        self.assertTrue(result["success"])

    @patch("urllib.request.urlopen")
    def test_all_weather_fields_none(self, mock_open):
        mock_open.return_value = _mock_urlopen(self._api_data_all_none())
        result = get_current_weather()
        w = result["weather"]
        self.assertIsNone(w["temperature_c"])
        self.assertIsNone(w["visibility_m"])
        self.assertIsNone(w["wind_speed_kmph"])
        self.assertIsNone(w["precipitation_mm"])

    @patch("urllib.request.urlopen")
    def test_unavailable_fields_lists_all_vars(self, mock_open):
        mock_open.return_value = _mock_urlopen(self._api_data_all_none())
        result = get_current_weather()
        # Every variable in _HOURLY_VARS should be reported unavailable.
        for var in ws._HOURLY_VARS:
            self.assertIn(var, result["unavailable_fields"],
                          msg=f"Expected '{var}' in unavailable_fields")

    @patch("urllib.request.urlopen")
    def test_risk_defaults_to_low_when_no_data(self, mock_open):
        """With no data to trigger thresholds, risk must be 'low'."""
        mock_open.return_value = _mock_urlopen(self._api_data_all_none())
        result = get_current_weather()
        self.assertEqual(result["risk_level"], "low")

    @patch("urllib.request.urlopen")
    def test_risk_reasons_empty_when_no_data(self, mock_open):
        mock_open.return_value = _mock_urlopen(self._api_data_all_none())
        result = get_current_weather()
        self.assertEqual(result["risk_reasons"], [])

    @patch("urllib.request.urlopen")
    def test_partial_missing_values_reported(self, mock_open):
        """Only missing fields are listed; available fields are not."""
        data = _make_hourly_response(
            temperature_2m=20.0,
            # visibility, wind, precip, humidity, dew point, weather_code left None
        )
        mock_open.return_value = _mock_urlopen(data)
        result = get_current_weather()
        self.assertNotIn("temperature_2m", result["unavailable_fields"])
        self.assertIn("visibility", result["unavailable_fields"])


# ---------------------------------------------------------------------------
# TEST 3 — API timeout
# ---------------------------------------------------------------------------

class TestAPITimeout(unittest.TestCase):
    """When urlopen raises a timeout, the function returns an error dict."""

    def _raise_timeout(self, *args, **kwargs):
        raise urllib.error.URLError("timed out")

    @patch("urllib.request.urlopen", side_effect=urllib.error.URLError("timed out"))
    def test_success_false_on_timeout(self, mock_open):
        result = get_current_weather()
        self.assertFalse(result["success"])

    @patch("urllib.request.urlopen", side_effect=urllib.error.URLError("timed out"))
    def test_error_type_is_timeout(self, mock_open):
        result = get_current_weather()
        self.assertEqual(result["error_type"], "timeout")

    @patch("urllib.request.urlopen", side_effect=urllib.error.URLError("timed out"))
    def test_error_detail_is_string(self, mock_open):
        result = get_current_weather()
        self.assertIsInstance(result["error_detail"], str)
        self.assertTrue(len(result["error_detail"]) > 0)

    @patch("urllib.request.urlopen", side_effect=urllib.error.URLError("timed out"))
    def test_no_weather_key_on_timeout(self, mock_open):
        result = get_current_weather()
        self.assertNotIn("weather", result)

    @patch("urllib.request.urlopen", side_effect=urllib.error.URLError("timed out"))
    def test_fetch_time_utc_present_on_timeout(self, mock_open):
        result = get_current_weather()
        self.assertIn("fetch_time_utc", result)

    @patch("urllib.request.urlopen", side_effect=urllib.error.URLError("timed out"))
    def test_data_source_present_on_timeout(self, mock_open):
        result = get_current_weather()
        self.assertIn("data_source", result)

    @patch("urllib.request.urlopen", side_effect=urllib.error.URLError("Connection refused"))
    def test_connection_error_type(self, mock_open):
        """URLError with a non-timeout reason maps to 'connection'."""
        result = get_current_weather()
        self.assertFalse(result["success"])
        self.assertEqual(result["error_type"], "connection")


# ---------------------------------------------------------------------------
# TEST 4 — Invalid API response
# ---------------------------------------------------------------------------

class TestInvalidAPIResponse(unittest.TestCase):
    """Non-JSON, empty, or structurally wrong responses produce error dicts."""

    def _mock_urlopen_raw(self, body: bytes):
        mock_resp = MagicMock()
        mock_resp.read.return_value = body
        mock_resp.__enter__ = lambda s: s
        mock_resp.__exit__ = MagicMock(return_value=False)
        return mock_resp

    @patch("urllib.request.urlopen")
    def test_non_json_body(self, mock_open):
        mock_open.return_value = self._mock_urlopen_raw(b"<html>error</html>")
        result = get_current_weather()
        self.assertFalse(result["success"])
        self.assertEqual(result["error_type"], "invalid_response")

    @patch("urllib.request.urlopen")
    def test_empty_body(self, mock_open):
        mock_open.return_value = self._mock_urlopen_raw(b"")
        result = get_current_weather()
        self.assertFalse(result["success"])
        self.assertEqual(result["error_type"], "invalid_response")

    @patch("urllib.request.urlopen")
    def test_api_error_reason_field(self, mock_open):
        """Open-Meteo returns {"reason": "..."} on bad params."""
        error_body = json.dumps({"reason": "Bad request: invalid variable"}).encode()
        mock_open.return_value = self._mock_urlopen_raw(error_body)
        result = get_current_weather()
        self.assertFalse(result["success"])
        self.assertEqual(result["error_type"], "invalid_response")

    @patch("urllib.request.urlopen")
    def test_json_array_instead_of_object(self, mock_open):
        mock_open.return_value = self._mock_urlopen_raw(b"[1, 2, 3]")
        result = get_current_weather()
        self.assertFalse(result["success"])
        self.assertEqual(result["error_type"], "invalid_response")

    @patch("urllib.request.urlopen")
    def test_missing_hourly_key_handled_gracefully(self, mock_open):
        """A valid JSON object without 'hourly' still succeeds; all fields None."""
        body = json.dumps({"latitude": 28.6139, "longitude": 77.2090}).encode()
        mock_open.return_value = self._mock_urlopen_raw(body)
        result = get_current_weather()
        # Should succeed but report all variables unavailable.
        self.assertTrue(result["success"])
        self.assertEqual(len(result["unavailable_fields"]), len(ws._HOURLY_VARS))


# ---------------------------------------------------------------------------
# TEST 5 — Risk classification for different visibility conditions
# ---------------------------------------------------------------------------

class TestRiskClassification(unittest.TestCase):
    """
    _classify_risk() must map weather values to the correct risk level
    using the documented thresholds.
    """

    # --- visibility: HIGH ---

    def test_high_risk_dense_fog_visibility(self):
        """visibility < 500 m → HIGH"""
        level, reasons = _classify_risk({"visibility": 200.0,
                                          "wind_speed_10m": 5.0,
                                          "precipitation": 0.0,
                                          "weather_code": 0})
        self.assertEqual(level, "high")
        self.assertTrue(any("visibility" in r.lower() for r in reasons))

    def test_high_risk_at_visibility_boundary(self):
        """visibility = 499 m (just under 500 m threshold) → HIGH"""
        level, _ = _classify_risk({"visibility": 499.0,
                                    "wind_speed_10m": 0.0,
                                    "precipitation": 0.0,
                                    "weather_code": 0})
        self.assertEqual(level, "high")

    def test_high_risk_at_exactly_500m_is_not_high(self):
        """visibility = 500 m (exactly at threshold) → not HIGH due to strict <"""
        level, _ = _classify_risk({"visibility": 500.0,
                                    "wind_speed_10m": 0.0,
                                    "precipitation": 0.0,
                                    "weather_code": 0})
        # 500 m is not < 500, so should be moderate (< 1500) or low.
        self.assertIn(level, {"low", "moderate"})

    # --- visibility: MODERATE ---

    def test_moderate_risk_shallow_fog_visibility(self):
        """500 m ≤ visibility < 1500 m → MODERATE"""
        level, reasons = _classify_risk({"visibility": 900.0,
                                          "wind_speed_10m": 5.0,
                                          "precipitation": 0.0,
                                          "weather_code": 0})
        self.assertEqual(level, "moderate")
        self.assertTrue(any("visibility" in r.lower() for r in reasons))

    def test_moderate_risk_at_1499m(self):
        """visibility = 1499 m → MODERATE"""
        level, _ = _classify_risk({"visibility": 1499.0,
                                    "wind_speed_10m": 0.0,
                                    "precipitation": 0.0,
                                    "weather_code": 0})
        self.assertEqual(level, "moderate")

    # --- visibility: LOW ---

    def test_low_risk_clear_visibility(self):
        """visibility ≥ 1500 m + calm conditions → LOW"""
        level, reasons = _classify_risk({"visibility": 10000.0,
                                          "wind_speed_10m": 5.0,
                                          "precipitation": 0.0,
                                          "weather_code": 0})
        self.assertEqual(level, "low")
        self.assertEqual(reasons, [])

    def test_low_risk_at_exactly_1500m(self):
        """visibility = 1500 m (not < 1500) → LOW (assuming other values calm)"""
        level, _ = _classify_risk({"visibility": 1500.0,
                                    "wind_speed_10m": 0.0,
                                    "precipitation": 0.0,
                                    "weather_code": 0})
        self.assertEqual(level, "low")

    # --- WMO weather codes ---

    def test_high_risk_fog_wmo_code_45(self):
        """WMO code 45 (fog) → HIGH regardless of visibility value"""
        level, reasons = _classify_risk({"visibility": 5000.0,
                                          "wind_speed_10m": 5.0,
                                          "precipitation": 0.0,
                                          "weather_code": 45})
        self.assertEqual(level, "high")
        self.assertTrue(any("WMO" in r or "fog" in r.lower() for r in reasons))

    def test_high_risk_thunderstorm_wmo_code_95(self):
        """WMO code 95 (thunderstorm) → HIGH"""
        level, _ = _classify_risk({"visibility": 8000.0,
                                    "wind_speed_10m": 10.0,
                                    "precipitation": 0.0,
                                    "weather_code": 95})
        self.assertEqual(level, "high")

    def test_high_risk_heavy_rain_wmo_code_65(self):
        """WMO code 65 (heavy rain) → HIGH"""
        level, _ = _classify_risk({"visibility": 8000.0,
                                    "wind_speed_10m": 10.0,
                                    "precipitation": 0.0,
                                    "weather_code": 65})
        self.assertEqual(level, "high")

    def test_moderate_risk_overcast_wmo_code_3(self):
        """WMO code 3 (overcast) → MODERATE when no other high trigger"""
        level, _ = _classify_risk({"visibility": 5000.0,
                                    "wind_speed_10m": 5.0,
                                    "precipitation": 0.0,
                                    "weather_code": 3})
        self.assertEqual(level, "moderate")

    def test_low_risk_clear_sky_wmo_code_0(self):
        """WMO code 0 (clear sky) → LOW"""
        level, _ = _classify_risk({"visibility": 10000.0,
                                    "wind_speed_10m": 5.0,
                                    "precipitation": 0.0,
                                    "weather_code": 0})
        self.assertEqual(level, "low")

    # --- wind ---

    def test_high_risk_strong_wind(self):
        """wind ≥ 40 km/h → HIGH"""
        level, reasons = _classify_risk({"visibility": 10000.0,
                                          "wind_speed_10m": 50.0,
                                          "precipitation": 0.0,
                                          "weather_code": 0})
        self.assertEqual(level, "high")
        self.assertTrue(any("wind" in r.lower() for r in reasons))

    def test_moderate_risk_moderate_wind(self):
        """20 ≤ wind < 40 km/h → MODERATE"""
        level, _ = _classify_risk({"visibility": 10000.0,
                                    "wind_speed_10m": 25.0,
                                    "precipitation": 0.0,
                                    "weather_code": 0})
        self.assertEqual(level, "moderate")

    # --- precipitation ---

    def test_high_risk_heavy_precipitation(self):
        """precipitation ≥ 5 mm/h → HIGH"""
        level, reasons = _classify_risk({"visibility": 10000.0,
                                          "wind_speed_10m": 5.0,
                                          "precipitation": 7.5,
                                          "weather_code": 0})
        self.assertEqual(level, "high")
        self.assertTrue(any("precipitation" in r.lower() for r in reasons))

    def test_moderate_risk_light_precipitation(self):
        """1 ≤ precipitation < 5 mm/h → MODERATE"""
        level, _ = _classify_risk({"visibility": 10000.0,
                                    "wind_speed_10m": 5.0,
                                    "precipitation": 2.0,
                                    "weather_code": 0})
        self.assertEqual(level, "moderate")

    # --- combined conditions: highest wins ---

    def test_high_wins_over_moderate(self):
        """When both high and moderate conditions exist, result is HIGH."""
        level, reasons = _classify_risk({"visibility": 400.0,   # HIGH
                                          "wind_speed_10m": 25.0, # MODERATE
                                          "precipitation": 0.0,
                                          "weather_code": 0})
        self.assertEqual(level, "high")
        # Both reasons should be present (high contains visibility reason).
        self.assertTrue(any("visibility" in r.lower() for r in reasons))

    def test_multiple_high_reasons_all_reported(self):
        """Multiple high-risk conditions → all listed in risk_reasons."""
        level, reasons = _classify_risk({"visibility": 100.0,   # HIGH
                                          "wind_speed_10m": 60.0, # HIGH
                                          "precipitation": 10.0,  # HIGH
                                          "weather_code": 95})    # HIGH
        self.assertEqual(level, "high")
        self.assertGreaterEqual(len(reasons), 3)

    # --- None values do not trigger thresholds ---

    def test_none_visibility_does_not_trigger(self):
        """Missing visibility is skipped, not treated as 0."""
        level, _ = _classify_risk({"visibility": None,
                                    "wind_speed_10m": 5.0,
                                    "precipitation": 0.0,
                                    "weather_code": 0})
        self.assertEqual(level, "low")

    def test_all_none_values_low_risk(self):
        """No data at all → LOW (safe default, nothing triggers)."""
        level, reasons = _classify_risk({k: None for k in
                                          ["visibility", "wind_speed_10m",
                                           "precipitation", "weather_code"]})
        self.assertEqual(level, "low")
        self.assertEqual(reasons, [])


# ---------------------------------------------------------------------------
# TEST — _fetch_raw unit tests (internal helper)
# ---------------------------------------------------------------------------

class TestFetchRaw(unittest.TestCase):
    """Unit tests for the _fetch_raw() helper function."""

    def _mock_urlopen_raw(self, body: bytes):
        mock_resp = MagicMock()
        mock_resp.read.return_value = body
        mock_resp.__enter__ = lambda s: s
        mock_resp.__exit__ = MagicMock(return_value=False)
        return mock_resp

    @patch("urllib.request.urlopen")
    def test_valid_json_returns_dict(self, mock_open):
        body = json.dumps({"hourly": {"time": []}}).encode()
        mock_open.return_value = self._mock_urlopen_raw(body)
        result = _fetch_raw("https://example.com")
        self.assertIsInstance(result, dict)

    @patch("urllib.request.urlopen", side_effect=urllib.error.URLError("timed out"))
    def test_timeout_raises_timeout_error(self, mock_open):
        with self.assertRaises(TimeoutError):
            _fetch_raw("https://example.com")

    @patch("urllib.request.urlopen", side_effect=urllib.error.URLError("Name resolution failed"))
    def test_connection_error_raises_connection_error(self, mock_open):
        with self.assertRaises(ConnectionError):
            _fetch_raw("https://example.com")

    @patch("urllib.request.urlopen")
    def test_non_json_raises_value_error(self, mock_open):
        mock_open.return_value = self._mock_urlopen_raw(b"not json")
        with self.assertRaises(ValueError):
            _fetch_raw("https://example.com")

    @patch("urllib.request.urlopen")
    def test_api_error_reason_raises_value_error(self, mock_open):
        body = json.dumps({"reason": "Invalid parameter"}).encode()
        mock_open.return_value = self._mock_urlopen_raw(body)
        with self.assertRaises(ValueError):
            _fetch_raw("https://example.com")


# ---------------------------------------------------------------------------
# TEST — _extract_latest_hour unit tests
# ---------------------------------------------------------------------------

class TestExtractLatestHour(unittest.TestCase):
    """Unit tests for _extract_latest_hour()."""

    def test_returns_dict_with_all_vars(self):
        data = _make_hourly_response(temperature_2m=22.0, visibility=5000.0)
        values = _extract_latest_hour(data)
        for var in ws._HOURLY_VARS:
            self.assertIn(var, values)

    def test_returns_all_none_when_hourly_missing(self):
        data = {"latitude": 28.6, "longitude": 77.2}
        values = _extract_latest_hour(data)
        for var in ws._HOURLY_VARS:
            self.assertIsNone(values[var])

    def test_returns_all_none_when_times_empty(self):
        data = {"hourly": {"time": []}}
        values = _extract_latest_hour(data)
        for var in ws._HOURLY_VARS:
            self.assertIsNone(values[var])

    def test_values_are_floats_when_present(self):
        data = _make_hourly_response(temperature_2m=25, visibility=3000)
        values = _extract_latest_hour(data)
        # temperature_2m was supplied as int 25; should be cast to float.
        self.assertIsInstance(values["temperature_2m"], float)
        self.assertIsInstance(values["visibility"], float)


# ---------------------------------------------------------------------------

if __name__ == "__main__":
    unittest.main(verbosity=2)
