"""
WaitWise AI – Stop Service Tests
==================================
Tests for backend/stop_service.py.

All tests inject synthetic stop data via the ``_stops_data`` parameter
so they never read from disk or depend on the real GTFS file.

Run with:
    .venv\\Scripts\\python.exe -m pytest test_stop_service.py -v
Or:
    .venv\\Scripts\\python.exe -m unittest test_stop_service -v
"""

import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(__file__))

from stop_service import (
    get_stop_by_id,
    get_stops_nearby,
    reload_stops,
    search_stops,
)


# ---------------------------------------------------------------------------
# SHARED FIXTURE
# ---------------------------------------------------------------------------

# Fourteen synthetic stops covering several search and proximity scenarios.
# Coordinates are real Delhi locations to give meaningful Haversine results.
_SAMPLE_STOPS = [
    # stop_id  stop_code   stop_name                      lat          lon
    {"stop_id": "1",   "stop_code": "AA1", "stop_name": "Rohini Sec 22 Terminal",
     "stop_lat": 28.7180, "stop_lon": 77.0639},
    {"stop_id": "2",   "stop_code": "AA2", "stop_name": "Lakhhi Ram Park",
     "stop_lat": 28.7135, "stop_lon": 77.0603},
    {"stop_id": "15",  "stop_code": "BB1", "stop_name": "Rithala Metro Station",
     "stop_lat": 28.7204, "stop_lon": 77.1077},
    {"stop_id": "17",  "stop_code": "BB2", "stop_name": "Rohini West Metro Station",
     "stop_lat": 28.7150, "stop_lon": 77.1155},
    {"stop_id": "22",  "stop_code": "CC1", "stop_name": "Madhuban Chowk",
     "stop_lat": 28.7052, "stop_lon": 77.1297},
    {"stop_id": "100", "stop_code": "DD1", "stop_name": "Alpana Cinema (Model Town Mtr Stn)",
     "stop_lat": 28.7029, "stop_lon": 77.1938},
    {"stop_id": "206", "stop_code": "EE1", "stop_name": "Malka Ganj Terminal",
     "stop_lat": 28.6784, "stop_lon": 77.2081},
    {"stop_id": "264", "stop_code": "FF1", "stop_name": "IP College",
     "stop_lat": 28.6796, "stop_lon": 77.2239},
    {"stop_id": "319", "stop_code": "GG1", "stop_name": "Narela Terminal",
     "stop_lat": 28.8518, "stop_lon": 77.0880},
    {"stop_id": "500", "stop_code": "HH1", "stop_name": "No Coordinates Stop",
     "stop_lat": None,    "stop_lon": None},
    {"stop_id": "501", "stop_code": "HH2", "stop_name": "Partial Coord Stop",
     "stop_lat": 28.63,   "stop_lon": None},
    {"stop_id": "600", "stop_code": "II1", "stop_name": "Kashmere Gate ISBT",
     "stop_lat": 28.6676, "stop_lon": 77.2284},
    {"stop_id": "601", "stop_code": "II2", "stop_name": "ISBT Kashmere Gate Terminal",
     "stop_lat": 28.6670, "stop_lon": 77.2280},
    {"stop_id": "700", "stop_code": "JJ1", "stop_name": "Rohini Sec 7/8/9 Crossing",
     "stop_lat": 28.7082, "stop_lon": 77.1252},
]


# ---------------------------------------------------------------------------
# TEST 1 — Stop-name search (basic)
# ---------------------------------------------------------------------------

class TestSearchStops(unittest.TestCase):

    def _search(self, query, limit=10):
        return search_stops(query, limit=limit, _stops_data=_SAMPLE_STOPS)

    def test_success_flag_true(self):
        result = self._search("Rohini")
        self.assertTrue(result["success"])

    def test_finds_exact_name_match(self):
        result = self._search("Madhuban Chowk")
        ids = [r["stop_id"] for r in result["results"]]
        self.assertIn("22", ids)

    def test_finds_multiple_matches(self):
        result = self._search("Rohini")
        self.assertGreaterEqual(result["total"], 2)

    def test_total_matches_results_length(self):
        result = self._search("Metro")
        self.assertEqual(result["total"], len(result["results"]))

    def test_query_echoed_in_result(self):
        result = self._search("Terminal")
        self.assertEqual(result["query"], "Terminal")

    def test_data_note_present(self):
        result = self._search("Rohini")
        self.assertIn("data_note", result)
        self.assertIsInstance(result["data_note"], str)

    def test_no_match_returns_empty_list(self):
        result = self._search("ZZZ_NO_SUCH_STOP_XYZ")
        self.assertTrue(result["success"])
        self.assertEqual(result["results"], [])
        self.assertEqual(result["total"], 0)

    def test_all_result_fields_present(self):
        result = self._search("Rohini")
        for stop in result["results"]:
            for field in ("stop_id", "stop_code", "stop_name", "stop_lat", "stop_lon"):
                self.assertIn(field, stop, msg=f"Missing field: {field}")

    def test_stop_id_is_string(self):
        result = self._search("Rohini")
        for stop in result["results"]:
            self.assertIsInstance(stop["stop_id"], str)


# ---------------------------------------------------------------------------
# TEST 2 — Case-insensitive search
# ---------------------------------------------------------------------------

class TestCaseInsensitiveSearch(unittest.TestCase):

    def test_uppercase_query(self):
        lower = search_stops("rohini", _stops_data=_SAMPLE_STOPS)
        upper = search_stops("ROHINI", _stops_data=_SAMPLE_STOPS)
        self.assertEqual(
            {r["stop_id"] for r in lower["results"]},
            {r["stop_id"] for r in upper["results"]},
        )

    def test_mixed_case_query(self):
        result = search_stops("rOhInI", _stops_data=_SAMPLE_STOPS)
        self.assertTrue(result["success"])
        self.assertGreater(result["total"], 0)

    def test_all_caps_terminal(self):
        result = search_stops("TERMINAL", _stops_data=_SAMPLE_STOPS)
        names = [r["stop_name"] for r in result["results"]]
        # At least "Rohini Sec 22 Terminal" and "Narela Terminal" should match.
        self.assertGreaterEqual(len(names), 1)
        # Confirm they all contain 'terminal' (case-insensitive).
        for name in names:
            self.assertIn("terminal", name.lower())


# ---------------------------------------------------------------------------
# TEST 3 — Partial search
# ---------------------------------------------------------------------------

class TestPartialSearch(unittest.TestCase):

    def test_partial_prefix_match(self):
        result = search_stops("Rith", _stops_data=_SAMPLE_STOPS)
        self.assertTrue(result["success"])
        ids = [r["stop_id"] for r in result["results"]]
        self.assertIn("15", ids)

    def test_partial_substring_match(self):
        # "Metro" appears in multiple names.
        result = search_stops("Metro", _stops_data=_SAMPLE_STOPS)
        self.assertGreaterEqual(result["total"], 1)

    def test_partial_suffix_match(self):
        # "Park" appears in "Lakhhi Ram Park".
        result = search_stops("Ram Park", _stops_data=_SAMPLE_STOPS)
        self.assertGreater(result["total"], 0)

    def test_limit_is_respected(self):
        # There are several stops matching "stop" in their name indirectly;
        # use a broad term and cap at 2.
        result = search_stops("Rohini", limit=2, _stops_data=_SAMPLE_STOPS)
        self.assertLessEqual(result["total"], 2)

    def test_limit_clamped_to_minimum_1(self):
        result = search_stops("Rohini", limit=0, _stops_data=_SAMPLE_STOPS)
        self.assertTrue(result["success"])
        self.assertLessEqual(result["total"], 1)


# ---------------------------------------------------------------------------
# TEST 4 — Stop lookup by ID
# ---------------------------------------------------------------------------

class TestGetStopById(unittest.TestCase):

    def test_known_id_returns_success(self):
        result = get_stop_by_id("22", _stops_data=_SAMPLE_STOPS)
        self.assertTrue(result["success"])

    def test_correct_name_returned(self):
        result = get_stop_by_id("22", _stops_data=_SAMPLE_STOPS)
        self.assertEqual(result["stop"]["stop_name"], "Madhuban Chowk")

    def test_stop_id_echoed_as_string(self):
        result = get_stop_by_id("22", _stops_data=_SAMPLE_STOPS)
        self.assertIsInstance(result["stop"]["stop_id"], str)
        self.assertEqual(result["stop"]["stop_id"], "22")

    def test_all_fields_present(self):
        result = get_stop_by_id("15", _stops_data=_SAMPLE_STOPS)
        self.assertTrue(result["success"])
        for field in ("stop_id", "stop_code", "stop_name", "stop_lat", "stop_lon"):
            self.assertIn(field, result["stop"])

    def test_coordinates_are_floats_when_present(self):
        result = get_stop_by_id("22", _stops_data=_SAMPLE_STOPS)
        self.assertIsInstance(result["stop"]["stop_lat"], float)
        self.assertIsInstance(result["stop"]["stop_lon"], float)

    def test_stop_with_missing_coords_returned_as_none(self):
        result = get_stop_by_id("500", _stops_data=_SAMPLE_STOPS)
        self.assertTrue(result["success"])
        self.assertIsNone(result["stop"]["stop_lat"])
        self.assertIsNone(result["stop"]["stop_lon"])

    def test_integer_stop_id_coerced_to_string(self):
        """Passing integer 22 should still match string "22"."""
        result = get_stop_by_id(22, _stops_data=_SAMPLE_STOPS)
        self.assertTrue(result["success"])
        self.assertEqual(result["stop"]["stop_id"], "22")


# ---------------------------------------------------------------------------
# TEST 5 — Unknown stop ID
# ---------------------------------------------------------------------------

class TestUnknownStopId(unittest.TestCase):

    def test_unknown_id_returns_not_found(self):
        result = get_stop_by_id("99999", _stops_data=_SAMPLE_STOPS)
        self.assertFalse(result["success"])
        self.assertEqual(result["error_type"], "not_found")

    def test_blank_id_returns_validation_error(self):
        result = get_stop_by_id("", _stops_data=_SAMPLE_STOPS)
        self.assertFalse(result["success"])
        self.assertEqual(result["error_type"], "validation")

    def test_whitespace_id_returns_validation_error(self):
        result = get_stop_by_id("   ", _stops_data=_SAMPLE_STOPS)
        self.assertFalse(result["success"])
        self.assertEqual(result["error_type"], "validation")

    def test_error_detail_is_string(self):
        result = get_stop_by_id("99999", _stops_data=_SAMPLE_STOPS)
        self.assertIsInstance(result["error_detail"], str)
        self.assertGreater(len(result["error_detail"]), 0)


# ---------------------------------------------------------------------------
# TEST 6 — Nearby stop calculation
# ---------------------------------------------------------------------------

class TestGetStopsNearby(unittest.TestCase):
    """
    Reference point: 28.7204, 77.1077 (Rithala Metro Station area).
    At radius 2 km several Rohini stops should be within range.
    """

    # Rithala Metro Station is at 28.7204, 77.1077.
    REF_LAT = 28.7204
    REF_LON = 77.1077

    def _nearby(self, radius_km=2.0, limit=10):
        return get_stops_nearby(
            self.REF_LAT, self.REF_LON,
            radius_km=radius_km, limit=limit,
            _stops_data=_SAMPLE_STOPS,
        )

    def test_success_flag_true(self):
        result = self._nearby()
        self.assertTrue(result["success"])

    def test_closest_stop_is_rithala_metro(self):
        """The reference point is Rithala Metro Station itself (stop_id=15)."""
        result = self._nearby(radius_km=0.1)
        ids = [r["stop_id"] for r in result["results"]]
        self.assertIn("15", ids)

    def test_results_ordered_by_distance(self):
        result = self._nearby(radius_km=5.0)
        distances = [r["distance_km"] for r in result["results"]]
        self.assertEqual(distances, sorted(distances))

    def test_all_results_within_radius(self):
        radius = 2.0
        result = self._nearby(radius_km=radius)
        for stop in result["results"]:
            self.assertLessEqual(stop["distance_km"], radius)

    def test_distance_km_is_float(self):
        result = self._nearby()
        for stop in result["results"]:
            self.assertIsInstance(stop["distance_km"], float)

    def test_total_matches_results_length(self):
        result = self._nearby()
        self.assertEqual(result["total"], len(result["results"]))

    def test_limit_is_respected(self):
        result = self._nearby(radius_km=50.0, limit=3)
        self.assertLessEqual(result["total"], 3)

    def test_latitude_longitude_echoed(self):
        result = self._nearby()
        self.assertAlmostEqual(result["latitude"],  self.REF_LAT, places=4)
        self.assertAlmostEqual(result["longitude"], self.REF_LON, places=4)

    def test_radius_km_echoed(self):
        result = self._nearby(radius_km=1.5)
        self.assertAlmostEqual(result["radius_km"], 1.5, places=4)

    def test_data_note_present(self):
        result = self._nearby()
        self.assertIn("data_note", result)

    def test_all_result_fields_present(self):
        result = self._nearby(radius_km=50.0)
        for stop in result["results"]:
            for field in ("stop_id", "stop_name", "stop_lat",
                          "stop_lon", "distance_km"):
                self.assertIn(field, stop, msg=f"Missing field: {field}")


# ---------------------------------------------------------------------------
# TEST 7 — Distance ordering
# ---------------------------------------------------------------------------

class TestDistanceOrdering(unittest.TestCase):
    """
    Use a reference point and verify that the closest stop wins.
    Kashmere Gate ISBT (stop 600) and ISBT Kashmere Gate Terminal (601)
    are both at ~28.667, 77.228. IP College (264) is ~1.3 km away.
    """

    # Near Kashmere Gate.
    LAT = 28.6676
    LON = 77.2284

    def _nearby(self, radius_km=5.0):
        return get_stops_nearby(
            self.LAT, self.LON, radius_km=radius_km,
            _stops_data=_SAMPLE_STOPS,
        )

    def test_nearest_stop_is_kashmere_gate(self):
        result = self._nearby(radius_km=0.5)
        self.assertGreater(result["total"], 0)
        # The first result must be one of the two Kashmere Gate stops.
        nearest_id = result["results"][0]["stop_id"]
        self.assertIn(nearest_id, {"600", "601"})

    def test_distance_increases_monotonically(self):
        result = self._nearby()
        distances = [r["distance_km"] for r in result["results"]]
        for i in range(1, len(distances)):
            self.assertGreaterEqual(distances[i], distances[i - 1])

    def test_farther_stop_has_larger_distance(self):
        result = self._nearby(radius_km=50.0)
        ids = [r["stop_id"] for r in result["results"]]
        # stop 319 (Narela Terminal) is ~20 km away; must come after the near stops.
        if "319" in ids:
            narela_pos = ids.index("319")
            kashmere_pos = min(
                (ids.index(sid) for sid in ("600", "601") if sid in ids),
                default=None,
            )
            if kashmere_pos is not None:
                self.assertGreater(narela_pos, kashmere_pos)


# ---------------------------------------------------------------------------
# TEST 8 — Invalid coordinates
# ---------------------------------------------------------------------------

class TestInvalidCoordinates(unittest.TestCase):

    def test_latitude_out_of_range_high(self):
        result = get_stops_nearby(91.0, 77.0, _stops_data=_SAMPLE_STOPS)
        self.assertFalse(result["success"])
        self.assertEqual(result["error_type"], "validation")

    def test_latitude_out_of_range_low(self):
        result = get_stops_nearby(-91.0, 77.0, _stops_data=_SAMPLE_STOPS)
        self.assertFalse(result["success"])
        self.assertEqual(result["error_type"], "validation")

    def test_longitude_out_of_range_high(self):
        result = get_stops_nearby(28.0, 181.0, _stops_data=_SAMPLE_STOPS)
        self.assertFalse(result["success"])
        self.assertEqual(result["error_type"], "validation")

    def test_longitude_out_of_range_low(self):
        result = get_stops_nearby(28.0, -181.0, _stops_data=_SAMPLE_STOPS)
        self.assertFalse(result["success"])
        self.assertEqual(result["error_type"], "validation")

    def test_string_latitude_returns_validation_error(self):
        result = get_stops_nearby("not_a_number", 77.0, _stops_data=_SAMPLE_STOPS)
        self.assertFalse(result["success"])
        self.assertEqual(result["error_type"], "validation")

    def test_none_latitude_returns_validation_error(self):
        result = get_stops_nearby(None, 77.0, _stops_data=_SAMPLE_STOPS)
        self.assertFalse(result["success"])
        self.assertEqual(result["error_type"], "validation")

    def test_error_detail_is_informative(self):
        result = get_stops_nearby(999.0, 77.0, _stops_data=_SAMPLE_STOPS)
        detail = result["error_detail"].lower()
        self.assertIn("latitude", detail)


# ---------------------------------------------------------------------------
# TEST 9 — Missing coordinates in stop data
# ---------------------------------------------------------------------------

class TestMissingCoordinates(unittest.TestCase):

    def test_stops_without_coords_excluded_from_nearby(self):
        """Stops with None lat/lon must not appear in nearby results."""
        result = get_stops_nearby(
            28.63, 77.0, radius_km=50.0,
            _stops_data=_SAMPLE_STOPS,
        )
        self.assertTrue(result["success"])
        ids = {r["stop_id"] for r in result["results"]}
        # stop 500 has no coordinates and must be excluded.
        self.assertNotIn("500", ids)
        # stop 501 has lat but no lon and must also be excluded.
        self.assertNotIn("501", ids)

    def test_stop_with_missing_coords_returned_by_get_stop_by_id(self):
        """get_stop_by_id should still return the stop (None coords are valid)."""
        result = get_stop_by_id("500", _stops_data=_SAMPLE_STOPS)
        self.assertTrue(result["success"])
        self.assertIsNone(result["stop"]["stop_lat"])
        self.assertIsNone(result["stop"]["stop_lon"])

    def test_partial_coord_stop_excluded_from_nearby(self):
        result = get_stops_nearby(
            28.63, 77.0, radius_km=50.0,
            _stops_data=_SAMPLE_STOPS,
        )
        ids = {r["stop_id"] for r in result["results"]}
        self.assertNotIn("501", ids)


# ---------------------------------------------------------------------------
# TEST 10 — Empty search results
# ---------------------------------------------------------------------------

class TestEmptyResults(unittest.TestCase):

    def test_blank_query_returns_validation_error(self):
        result = search_stops("", _stops_data=_SAMPLE_STOPS)
        self.assertFalse(result["success"])
        self.assertEqual(result["error_type"], "validation")

    def test_whitespace_query_returns_validation_error(self):
        result = search_stops("   ", _stops_data=_SAMPLE_STOPS)
        self.assertFalse(result["success"])

    def test_no_match_returns_empty_results_list(self):
        result = search_stops("ZZZZNOSUCHTHING", _stops_data=_SAMPLE_STOPS)
        self.assertTrue(result["success"])
        self.assertEqual(result["results"], [])
        self.assertEqual(result["total"], 0)

    def test_zero_radius_returns_empty_or_exact_match(self):
        """Radius 0 is clamped to something positive; edge case must not crash."""
        result = get_stops_nearby(
            28.72, 77.11, radius_km=0.0,
            _stops_data=_SAMPLE_STOPS,
        )
        # Clamped to positive minimum so it may or may not return stops;
        # it must not raise an exception and must succeed.
        self.assertTrue(result["success"])

    def test_tiny_radius_in_empty_area_returns_empty_list(self):
        """Point in ocean / empty area returns zero results."""
        result = get_stops_nearby(
            0.0, 0.0, radius_km=1.0,
            _stops_data=_SAMPLE_STOPS,
        )
        self.assertTrue(result["success"])
        self.assertEqual(result["total"], 0)

    def test_empty_stops_data_returns_empty_results(self):
        result = search_stops("Rohini", _stops_data=[])
        self.assertTrue(result["success"])
        self.assertEqual(result["total"], 0)

    def test_empty_stops_nearby_returns_empty_results(self):
        result = get_stops_nearby(28.72, 77.11, _stops_data=[])
        self.assertTrue(result["success"])
        self.assertEqual(result["total"], 0)


# ---------------------------------------------------------------------------
# TEST — Haversine sanity check
# ---------------------------------------------------------------------------

class TestHaversineDistance(unittest.TestCase):
    """Verify the Haversine implementation against known distances."""

    def test_distance_to_self_is_zero(self):
        from stop_service import _haversine_km
        d = _haversine_km(28.72, 77.11, 28.72, 77.11)
        self.assertAlmostEqual(d, 0.0, places=6)

    def test_known_distance_delhi_to_rohini(self):
        """
        Rithala Metro (28.7204, 77.1077) to Madhuban Chowk (28.7052, 77.1297).
        Expected straight-line distance ~2.2 km (verified with online tool).
        """
        from stop_service import _haversine_km
        d = _haversine_km(28.7204, 77.1077, 28.7052, 77.1297)
        self.assertGreater(d, 1.5)
        self.assertLess(d, 3.5)

    def test_distance_is_symmetric(self):
        from stop_service import _haversine_km
        d1 = _haversine_km(28.72, 77.11, 28.68, 77.22)
        d2 = _haversine_km(28.68, 77.22, 28.72, 77.11)
        self.assertAlmostEqual(d1, d2, places=6)


# ---------------------------------------------------------------------------

if __name__ == "__main__":
    unittest.main(verbosity=2)
