"""
WaitWise AI – Journey Planner Tests
=====================================
Focused regression tests for backend/journey_planner.py.

Covers the pure time-conversion helpers used by the direct-journey
search path:

  * time_to_seconds()   — GTFS "HH:MM:SS" (hours may exceed 24) → seconds.
  * service_datetime()  — service date + seconds → datetime.

Rationale
---------
These tests exist because a previous defect (a missing ``datetime.time``
import inside journey_planner.service_datetime) raised NameError at
runtime and was invisible to the existing suite: no other test file
imports journey_planner or journey_service directly.  The API tests
patch ``main.search_journeys``, so the planner's real code never
executed under test.

Determinism
-----------
No GTFS files are read, no network calls are made, and no module-level
data loading occurs.  Importing journey_planner only defines DATA_DIR;
file reads happen exclusively inside loader functions that these tests
never call.

Run with:
    .venv\\Scripts\\python.exe -m pytest test_journey_planner.py -v
Or:
    .venv\\Scripts\\python.exe -m unittest test_journey_planner -v
"""

import os
import sys
import unittest
from datetime import date, datetime, timedelta

sys.path.insert(0, os.path.dirname(__file__))

from journey_planner import service_datetime, time_to_seconds


# ---------------------------------------------------------------------------
# TEST 1 — time_to_seconds: normal HH:MM:SS parsing
# ---------------------------------------------------------------------------

class TestTimeToSecondsNormal(unittest.TestCase):

    def test_midnight_is_zero(self):
        self.assertEqual(time_to_seconds("00:00:00"), 0)

    def test_morning_time(self):
        # 06:05:00 = 6*3600 + 5*60
        self.assertEqual(time_to_seconds("06:05:00"), 21900)

    def test_no_leading_zero_hours(self):
        # "1:2:3" parses via int(); single-digit fields are valid GTFS times.
        self.assertEqual(time_to_seconds("1:2:3"), 3723)

    def test_midday_time(self):
        self.assertEqual(time_to_seconds("12:34:56"), 45296)


# ---------------------------------------------------------------------------
# TEST 2 — time_to_seconds: hours above 24 (after-midnight service times)
# ---------------------------------------------------------------------------

class TestTimeToSecondsBeyondMidnight(unittest.TestCase):
    """
    GTFS permits arrival/departure times such as 25:15:00 for trips that
    run past midnight of their service date.  The helper must accept them.
    """

    def test_hour_25(self):
        # 25:15:00 = 25*3600 + 15*60
        self.assertEqual(time_to_seconds("25:15:00"), 90900)

    def test_hour_24_boundary(self):
        # Exactly 24:00:00 is the first second of the next service day.
        self.assertEqual(time_to_seconds("24:00:00"), 86400)

    def test_hour_48_boundary(self):
        # Two days after service-date midnight; GTFS upper bound used by feeds.
        self.assertEqual(time_to_seconds("48:00:00"), 172800)


# ---------------------------------------------------------------------------
# TEST 3 — time_to_seconds: invalid input returns None
# ---------------------------------------------------------------------------

class TestTimeToSecondsInvalid(unittest.TestCase):

    def test_blank_string_returns_none(self):
        self.assertIsNone(time_to_seconds(""))

    def test_whitespace_string_returns_none(self):
        self.assertIsNone(time_to_seconds("   "))

    def test_none_returns_none(self):
        self.assertIsNone(time_to_seconds(None))

    def test_malformed_missing_fields_returns_none(self):
        # "12:34" lacks the seconds field and must not raise.
        self.assertIsNone(time_to_seconds("12:34"))

    def test_non_numeric_returns_none(self):
        self.assertIsNone(time_to_seconds("ab:cd:ef"))


# ---------------------------------------------------------------------------
# TEST 4 — service_datetime: normal within-day conversion
# ---------------------------------------------------------------------------

class TestServiceDatetimeNormal(unittest.TestCase):

    SERVICE_DATE = date(2026, 12, 17)

    def test_midnight_seconds(self):
        self.assertEqual(
            service_datetime(self.SERVICE_DATE, 0),
            datetime(2026, 12, 17, 0, 0, 0),
        )

    def test_one_hour_one_second(self):
        # The exact input that previously triggered the NameError regression.
        self.assertEqual(
            service_datetime(self.SERVICE_DATE, 3661),
            datetime(2026, 12, 17, 1, 1, 1),
        )

    def test_midday_seconds(self):
        # 12:34:56 = 45296 seconds.
        self.assertEqual(
            service_datetime(self.SERVICE_DATE, 45296),
            datetime(2026, 12, 17, 12, 34, 56),
        )

    def test_returns_naive_datetime(self):
        result = service_datetime(self.SERVICE_DATE, 60)
        self.assertIsInstance(result, datetime)
        self.assertIsNone(result.tzinfo)


# ---------------------------------------------------------------------------
# TEST 5 — service_datetime: midnight rollover behaviour
# ---------------------------------------------------------------------------

class TestServiceDatetimeRollover(unittest.TestCase):
    """
    service_datetime() adds a timedelta to service-date midnight, so any
    seconds count at or above 86400 rolls into the following calendar
    day.  This is the mechanism that turns GTFS times like 25:15:00 into
    a real datetime on the next day, and it is exercised here directly.
    """

    SERVICE_DATE = date(2026, 12, 17)

    def test_exactly_one_day_lands_next_midnight(self):
        self.assertEqual(
            service_datetime(self.SERVICE_DATE, 86400),
            datetime(2026, 12, 18, 0, 0, 0),
        )

    def test_gtfs_25_15_00_is_next_day_01_15(self):
        self.assertEqual(
            service_datetime(self.SERVICE_DATE, 90900),
            datetime(2026, 12, 18, 1, 15, 0),
        )

    def test_month_boundary_rollover(self):
        # 2026-12-31 + 86400s must land on 2027-01-01 midnight.
        self.assertEqual(
            service_datetime(date(2026, 12, 31), 86400),
            datetime(2027, 1, 1, 0, 0, 0),
        )

    def test_negative_seconds_go_before_midnight(self):
        # timedelta supports negative offsets; the helper passes them through,
        # so -1 second is the last second of the previous calendar day.
        self.assertEqual(
            service_datetime(self.SERVICE_DATE, -1),
            datetime(2026, 12, 16, 23, 59, 59),
        )


# ---------------------------------------------------------------------------
# TEST 6 — helper composition used by the direct-journey pipeline
# ---------------------------------------------------------------------------

class TestPipelineComposition(unittest.TestCase):
    """
    find_direct_journeys_data() maps parsed GTFS strings through
    time_to_seconds() and then service_datetime().  Reproduce that exact
    composition with representative after-midnight values so the
    previously broken call path stays covered end to end without
    loading any GTFS data.
    """

    SERVICE_DATE = date(2026, 12, 17)

    def test_string_to_datetime_after_midnight(self):
        seconds = time_to_seconds("25:15:00")
        self.assertEqual(seconds, 90900)
        self.assertEqual(
            service_datetime(self.SERVICE_DATE, seconds),
            datetime(2026, 12, 18, 1, 15, 0),
        )

    def test_string_to_datetime_same_day(self):
        seconds = time_to_seconds("06:05:00")
        self.assertEqual(
            service_datetime(self.SERVICE_DATE, seconds),
            datetime(2026, 12, 17, 6, 5, 0),
        )

    def test_midnight_string_lands_on_service_midnight(self):
        seconds = time_to_seconds("00:00:00")
        self.assertEqual(
            service_datetime(self.SERVICE_DATE, seconds),
            datetime(2026, 12, 17, 0, 0, 0),
        )

    def test_parsing_never_outpaces_conversion(self):
        """Every parsed seconds value maps to midnight + that offset."""
        for gtfs_time in ("00:00:00", "06:05:00", "12:34:56",
                          "24:00:00", "25:15:00", "48:00:00"):
            with self.subTest(gtfs_time=gtfs_time):
                seconds = time_to_seconds(gtfs_time)
                expected = (
                    datetime.combine(self.SERVICE_DATE, datetime.min.time())
                    + timedelta(seconds=seconds)
                )
                self.assertEqual(
                    service_datetime(self.SERVICE_DATE, seconds),
                    expected,
                )


# ---------------------------------------------------------------------------

if __name__ == "__main__":
    unittest.main(verbosity=2)
