"""
WaitWise AI – GTFS caching / scan-consolidation tests
=======================================================
Focused equivalence tests for the performance fix to the journey
planning pipeline:

  * transfer_planner.load_data()    — cached small frames, reload hook
  * get_endpoint_stop_rows()        — shared cached endpoint scan
  * find_endpoint_times()           — unchanged row content vs old scan
  * find_direct_journeys_data()     — unchanged journeys vs old scan
  * relevant-times cache            — reused across repeated queries

Equivalence is asserted against reference implementations that replay
the PREVIOUS (uncached, per-consumer) scanning behaviour against small
synthetic GTFS files, so old-vs-new results are compared directly
without depending on the 121 MB production stop_times.txt.

Run with:
    .venv\\Scripts\\python.exe -m pytest test_gtfs_caching.py -v
"""

import tempfile
import unittest
from datetime import date, datetime
from pathlib import Path

import pandas as pd

import transfer_planner as tp
from transfer_planner import (
    get_endpoint_stop_rows,
    find_endpoint_times,
    find_one_transfer_journeys,
    load_data,
    reload_data,
)
from journey_planner import find_direct_journeys_data

SERVICE_DATE = date(2025, 3, 10)          # a Monday inside s1 range
CURRENT_DT   = datetime(2025, 3, 10, 8, 0)

ORIGIN = "O1"
DEST   = "D1"
TRANSFER_STOP = "T1"

STOPS_ROWS = "stop_id,stop_name\nO1,Origin Stop\nD1,Dest Stop\nT1,Transfer Stop\nX1,Other\n"

TRIPS_ROWS = (
    "route_id,service_id,trip_id,trip_headsign\n"
    "r1,s1,t1,Head One\n"
    "r1,s1,t2,Head Two\n"
    "r3,s2,t3,Inactive\n"
    "r1,s1,t4,Past Midnight\n"
)

ROUTES_ROWS = (
    "route_id,route_short_name,route_long_name\n"
    "r1,10A,Alpha Route\n"
    "r2,20B,Beta Route\n"
    "r3,30C,Gamma Route\n"
)

# s1 runs every weekday across 2025; s2 ended in 2024 (inactive).
CAL_HEADER = (
    "service_id,monday,tuesday,wednesday,thursday,friday,"
    "saturday,sunday,start_date,end_date\n"
)
CAL_ROWS = CAL_HEADER + (
    "s1,1,1,1,1,1,0,0,20250101,20251231\n"
    "s2,1,1,1,1,1,0,0,20240101,20240101\n"
)

# stop_times: five columns, file order trip_id..stop_sequence is the
# header order below.  Includes rows for an unrelated stop (X1) that
# every scan must exclude.
ST_HEADER = "trip_id,arrival_time,departure_time,stop_id,stop_sequence\n"
ST_ROWS = ST_HEADER + (
    # t1: O1 -> T1 -> D1 (direct AND transfer legs)
    "t1,,08:00:00,O1,1\n"
    "t1,08:20:00,08:20:00,T1,2\n"
    "t1,08:40:00,,D1,3\n"
    "t1,,08:50:00,X1,4\n"
    # t2: O1 -> D1 direct
    "t2,,08:10:00,O1,1\n"
    "t2,09:00:00,,D1,2\n"
    # t3: inactive service — must never appear
    "t3,,07:00:00,O1,1\n"
    "t3,07:30:00,,D1,2\n"
    # t4: past-midnight departure on the same service date
    "t4,,25:30:00,O1,1\n"
    "t4,26:10:00,,D1,2\n"
)


class _SyntheticGtfsBase(unittest.TestCase):
    """Shared fixture: temp GTFS dir, patched module paths, cold cache."""

    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        d = Path(self._tmp.name)

        (d / "stop_times.txt").write_text(ST_ROWS, encoding="utf-8")
        (d / "stops.txt").write_text(STOPS_ROWS, encoding="utf-8")
        (d / "trips.txt").write_text(TRIPS_ROWS, encoding="utf-8")
        (d / "routes.txt").write_text(ROUTES_ROWS, encoding="utf-8")
        (d / "calendar.txt").write_text(CAL_ROWS, encoding="utf-8")

        # Patch module-level path constants, then force a cold cache.
        self._orig = {
            "STOP_TIMES_FILE": tp.STOP_TIMES_FILE,
            "STOPS_FILE":     tp.STOPS_FILE,
            "TRIPS_FILE":     tp.TRIPS_FILE,
            "ROUTES_FILE":    tp.ROUTES_FILE,
            "CALENDAR_FILE":  tp.CALENDAR_FILE,
        }
        tp.STOP_TIMES_FILE = d / "stop_times.txt"
        tp.STOPS_FILE      = d / "stops.txt"
        tp.TRIPS_FILE      = d / "trips.txt"
        tp.ROUTES_FILE     = d / "routes.txt"
        tp.CALENDAR_FILE   = d / "calendar.txt"
        reload_data()

        def _restore():
            for k, v in self._orig.items():
                setattr(tp, k, v)
            reload_data()

        self.addCleanup(_restore)

    # ---- helpers -------------------------------------------------

    def _full_stop_times(self):
        """Read the whole synthetic stop_times exactly as the old
        chunked scans did (str dtypes, no default NA coercion)."""
        return pd.read_csv(
            tp.STOP_TIMES_FILE,
            dtype={
                "trip_id": str,
                "stop_id": str,
                "arrival_time": str,
                "departure_time": str,
                # stop_sequence left to inference: the shared loader
                # yields int64, matching the previous transfer scan.
            },
            keep_default_na=False,
        )

    def _active_trip_ids(self):
        stops, trips, routes, calendar = load_data()
        active = tp.get_active_services(calendar, SERVICE_DATE)
        active_trips = trips[trips["service_id"].isin(active)]
        return set(active_trips["trip_id"].astype(str)), trips, routes, calendar


class TestLoadDataCaching(_SyntheticGtfsBase):

    def test_load_data_returns_cached_identity(self):
        first = load_data()
        second = load_data()
        self.assertIs(first, second)
        self.assertIsInstance(first, tuple)
        self.assertEqual(len(first), 4)

    def test_reload_data_returns_fresh_frames(self):
        first = load_data()
        reload_data()
        second = load_data()
        self.assertIsNot(first, second)
        for a, b in zip(first, second):
            pd.testing.assert_frame_equal(a, b)

    def test_reload_data_clears_endpoint_cache(self):
        a = get_endpoint_stop_rows(ORIGIN, DEST)
        reload_data()
        b = get_endpoint_stop_rows(ORIGIN, DEST)
        self.assertIsNot(a, b)
        pd.testing.assert_frame_equal(a, b)


class TestEndpointScanEquivalence(_SyntheticGtfsBase):

    def _reference_old_scan(self, active_ids):
        """Old behaviour: one private full pass per consumer, filtered
        by active trips and the two endpoint stops."""
        full = self._full_stop_times()
        relevant = full[
            full["stop_id"].isin([ORIGIN, DEST])
            & full["trip_id"].isin(active_ids)
        ]
        return relevant.reset_index(drop=True)

    def test_cached_endpoint_rows_match_old_scan(self):
        active_ids, _, _, _ = self._active_trip_ids()
        cached = get_endpoint_stop_rows(ORIGIN, DEST)
        expected = self._reference_old_scan(active_ids)
        filtered = cached[cached["trip_id"].isin(active_ids)].reset_index(drop=True)
        pd.testing.assert_frame_equal(filtered, expected)

    def test_cached_endpoint_rows_exclude_other_stops(self):
        rows = get_endpoint_stop_rows(ORIGIN, DEST)
        self.assertTrue(set(rows["stop_id"]) <= {ORIGIN, DEST})
        self.assertNotIn("X1", set(rows["stop_id"]))

    def test_endpoint_rows_cached_across_calls(self):
        a = get_endpoint_stop_rows(ORIGIN, DEST)
        b = get_endpoint_stop_rows(ORIGIN, DEST)
        self.assertIs(a, b)

    def test_inactive_trip_rows_present_in_cache_but_filtered(self):
        rows = get_endpoint_stop_rows(ORIGIN, DEST)
        self.assertIn("t3", set(rows["trip_id"]))       # cache is trip-agnostic
        active_ids, _, _, _ = self._active_trip_ids()
        filtered = rows[rows["trip_id"].isin(active_ids)]
        self.assertNotIn("t3", set(filtered["trip_id"]))

    def test_find_endpoint_times_matches_reference(self):
        active_ids, _, _, _ = self._active_trip_ids()
        origin_rows, dest_rows = find_endpoint_times(ORIGIN, DEST, active_ids)

        full = self._full_stop_times()
        active = full[full["trip_id"].isin(active_ids)]
        exp_origin = active[active["stop_id"] == ORIGIN].reset_index(drop=True)
        exp_dest   = active[active["stop_id"] == DEST].reset_index(drop=True)

        pd.testing.assert_frame_equal(origin_rows.reset_index(drop=True), exp_origin)
        pd.testing.assert_frame_equal(dest_rows.reset_index(drop=True), exp_dest)

    def test_find_endpoint_times_empty_when_no_trips(self):
        origin_rows, dest_rows = find_endpoint_times(ORIGIN, DEST, set())
        self.assertTrue(origin_rows.empty)
        self.assertTrue(dest_rows.empty)


class TestDirectJourneyEquivalence(_SyntheticGtfsBase):

    def test_direct_search_input_matches_old_scan(self):
        active_ids, _, _, _ = self._active_trip_ids()
        cached = get_endpoint_stop_rows(ORIGIN, DEST)
        selected = cached[cached["trip_id"].isin(active_ids)].reset_index(drop=True)
        full = self._full_stop_times()
        expected = full[
            full["stop_id"].isin([ORIGIN, DEST])
            & full["trip_id"].isin(active_ids)
        ].reset_index(drop=True)
        pd.testing.assert_frame_equal(selected, expected)

    def test_direct_journeys_unchanged(self):
        active_ids, trips, routes, calendar = self._active_trip_ids()
        result = find_direct_journeys_data(
            origin_id=ORIGIN,
            destination_id=DEST,
            service_date=SERVICE_DATE,
            current_datetime=CURRENT_DT,
            trips=trips,
            routes=routes,
            calendar=calendar,
        )
        self.assertFalse(result.empty)
        # t1, t2 (today) and t4 (past-midnight) are direct; t3 inactive.
        self.assertEqual(
            set(result["first_trip_id"]),
            {"t1", "t2", "t4"},
        )
        self.assertTrue((result["journey_type"] == "direct").all())
        self.assertTrue((result["route_details"] == "10A").all())
        self.assertEqual(set(result["origin_stop_id"]), {ORIGIN})
        self.assertEqual(set(result["destination_stop_id"]), {DEST})

    def test_direct_journey_datetimes_preserved(self):
        _, trips, routes, calendar = self._active_trip_ids()
        result = find_direct_journeys_data(
            origin_id=ORIGIN,
            destination_id=DEST,
            service_date=SERVICE_DATE,
            current_datetime=CURRENT_DT,
            trips=trips,
            routes=routes,
            calendar=calendar,
        ).set_index("first_trip_id")

        dep_t1 = result.loc["t1", "departure_datetime"]
        arr_t1 = result.loc["t1", "arrival_datetime"]
        self.assertEqual(dep_t1, datetime(2025, 3, 10, 8, 0))
        self.assertEqual(arr_t1, datetime(2025, 3, 10, 8, 40))

        dep_t4 = result.loc["t4", "departure_datetime"]
        arr_t4 = result.loc["t4", "arrival_datetime"]
        self.assertEqual(dep_t4, datetime(2025, 3, 11, 1, 30))  # 25:30
        self.assertEqual(arr_t4, datetime(2025, 3, 11, 2, 10))  # 26:10


class TestRelevantTimesCache(_SyntheticGtfsBase):

    def test_transfer_search_runs_and_caches_per_date_pair(self):
        _, trips, routes, calendar = self._active_trip_ids()
        out = find_one_transfer_journeys(
            origin_id=ORIGIN,
            destination_id=DEST,
            service_date=SERVICE_DATE,
            current_datetime=CURRENT_DT,
            trips=trips,
            calendar=calendar,
        )
        # With this synthetic feed every stop sequence serving both T1
        # and D1 belongs to the same trip, so no transfer is possible.
        self.assertEqual(out, [])

        # Key mirrors production: service_date.isoformat() of the value
        # actually passed in (a date here, as journey_service supplies).
        key = (SERVICE_DATE.isoformat(), ORIGIN, DEST)
        self.assertIn(key, tp._RELEVANT_TIMES_CACHE)
        cached = tp._RELEVANT_TIMES_CACHE[key]
        self.assertFalse(cached.empty)
        # Rows only for trips serving an endpoint, all stops included.
        self.assertTrue(set(cached["trip_id"]) <= {"t1", "t2", "t4"})
        self.assertIn("T1", set(cached["stop_id"]))
        self.assertIn("X1", set(cached["stop_id"]))

        # A repeat call must reuse the cached frame object unchanged.
        find_one_transfer_journeys(
            origin_id=ORIGIN,
            destination_id=DEST,
            service_date=SERVICE_DATE,
            current_datetime=CURRENT_DT,
            trips=trips,
            calendar=calendar,
        )
        self.assertIs(tp._RELEVANT_TIMES_CACHE[key], cached)

    def test_reload_clears_relevant_times_cache(self):
        _, trips, routes, calendar = self._active_trip_ids()
        find_one_transfer_journeys(
            origin_id=ORIGIN,
            destination_id=DEST,
            service_date=SERVICE_DATE,
            current_datetime=CURRENT_DT,
            trips=trips,
            calendar=calendar,
        )
        reload_data()
        self.assertEqual(len(tp._RELEVANT_TIMES_CACHE), 0)


if __name__ == "__main__":
    unittest.main()
