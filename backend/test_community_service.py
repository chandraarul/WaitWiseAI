"""
WaitWise AI – Community Service Tests
=======================================
Tests for backend/community_service.py.

Each test class uses a fresh temporary JSON file so tests are fully
isolated from each other and from any real project data.

Run with:
    .venv\\Scripts\\python.exe -m pytest test_community_service.py -v
Or:
    .venv\\Scripts\\python.exe -m unittest test_community_service -v
"""

import json
import os
import sys
import tempfile
import time
import unittest
from datetime import datetime, timezone, timedelta
from pathlib import Path

sys.path.insert(0, os.path.dirname(__file__))

import community_service as cs
from community_service import (
    DEFAULT_EXPIRY_MINUTES,
    MAX_EXPIRY_MINUTES,
    STATUS_ACTIVE,
    STATUS_EXPIRED,
    VALID_CATEGORIES,
    get_active_reports,
    get_report_by_id,
    get_reports_by_route,
    get_reports_by_stop,
    submit_report,
)


# ---------------------------------------------------------------------------
# BASE TEST CASE — provides a fresh temp store per test method
# ---------------------------------------------------------------------------

class _TempStoreTestCase(unittest.TestCase):
    """
    Base class that creates a fresh temporary directory for each test,
    and exposes self.store_path pointing to a unique JSON file inside it.
    """

    def setUp(self):
        self._tmpdir = tempfile.TemporaryDirectory()
        self.store_path = Path(self._tmpdir.name) / "test_reports.json"

    def tearDown(self):
        self._tmpdir.cleanup()

    # ----- helpers -----

    def _submit(self, **kwargs) -> dict:
        """Submit a report using self.store_path, with sensible defaults."""
        kwargs.setdefault("category",    "BUS_MISSING")
        kwargs.setdefault("description", "Test observation.")
        kwargs.setdefault("store_path",  self.store_path)
        return submit_report(**kwargs)

    def _active(self, **kwargs) -> dict:
        """Get active reports using self.store_path."""
        kwargs.setdefault("store_path", self.store_path)
        return get_active_reports(**kwargs)

    def _by_id(self, report_id: str) -> dict:
        return get_report_by_id(report_id, store_path=self.store_path)

    def _expired_store_entry(self, report_id: str) -> None:
        """Rewrite the store so the given report's expires_at is in the past."""
        with self.store_path.open("r", encoding="utf-8") as fh:
            store = json.load(fh)
        store["reports"][report_id]["expires_at"] = "2000-01-01T00:00:00Z"
        with self.store_path.open("w", encoding="utf-8") as fh:
            json.dump(store, fh)


# ---------------------------------------------------------------------------
# TEST 1 — Successful report submission
# ---------------------------------------------------------------------------

class TestSuccessfulSubmission(_TempStoreTestCase):

    def test_success_flag_true(self):
        result = self._submit()
        self.assertTrue(result["success"])

    def test_report_id_is_uuid_string(self):
        result = self._submit()
        import uuid
        # Must parse as a valid UUID without raising.
        uuid.UUID(result["report_id"])

    def test_all_required_keys_present(self):
        result = self._submit()
        for key in ("report_id", "category", "description",
                    "created_at", "expires_at", "status", "disclaimer"):
            self.assertIn(key, result, msg=f"Missing key: {key}")

    def test_status_is_active(self):
        result = self._submit()
        self.assertEqual(result["status"], STATUS_ACTIVE)

    def test_category_stored_correctly(self):
        result = self._submit(category="CROWDING", description="Very full bus.")
        self.assertEqual(result["category"], "CROWDING")

    def test_route_id_stored(self):
        result = self._submit(route_id="DL-1", description="Bus not here.")
        self.assertEqual(result["route_id"], "DL-1")

    def test_stop_id_stored(self):
        result = self._submit(stop_id="5001", description="Stop skipped.")
        self.assertEqual(result["stop_id"], "5001")

    def test_created_at_is_utc_iso8601(self):
        result = self._submit()
        # Must end with 'Z' and parse without error.
        self.assertTrue(result["created_at"].endswith("Z"))
        dt = datetime.fromisoformat(result["created_at"].replace("Z", "+00:00"))
        self.assertIsInstance(dt, datetime)

    def test_expires_at_is_after_created_at(self):
        result = self._submit()
        created = datetime.fromisoformat(result["created_at"].replace("Z", "+00:00"))
        expires = datetime.fromisoformat(result["expires_at"].replace("Z", "+00:00"))
        self.assertGreater(expires, created)

    def test_disclaimer_present_in_result(self):
        result = self._submit()
        self.assertIn("unverified", result["disclaimer"].lower())

    def test_description_trimmed_to_500_chars(self):
        long_desc = "X" * 600
        result = self._submit(description=long_desc)
        self.assertTrue(result["success"])
        self.assertEqual(len(result["description"]), 500)

    def test_all_valid_categories_accepted(self):
        for cat in VALID_CATEGORIES:
            with self.subTest(category=cat):
                r = self._submit(category=cat, description=f"Test {cat}")
                self.assertTrue(r["success"], msg=f"Failed for category {cat}")

    def test_report_persisted_to_disk(self):
        result = self._submit()
        self.assertTrue(self.store_path.exists())
        with self.store_path.open("r", encoding="utf-8") as fh:
            store = json.load(fh)
        self.assertIn(result["report_id"], store["reports"])


# ---------------------------------------------------------------------------
# TEST 2 — Invalid report category
# ---------------------------------------------------------------------------

class TestInvalidCategory(_TempStoreTestCase):

    def test_unknown_category_fails(self):
        result = self._submit(category="ALIEN_ABDUCTION")
        self.assertFalse(result["success"])

    def test_error_type_is_validation(self):
        result = self._submit(category="WRONG")
        self.assertEqual(result["error_type"], "validation")

    def test_error_detail_mentions_category(self):
        result = self._submit(category="WRONG")
        self.assertIn("WRONG", result["error_detail"])

    def test_empty_string_category_fails(self):
        result = self._submit(category="")
        self.assertFalse(result["success"])

    def test_whitespace_only_category_fails(self):
        result = self._submit(category="   ")
        self.assertFalse(result["success"])

    def test_lowercase_category_fails(self):
        """Categories are case-sensitive; lowercase must be rejected."""
        result = self._submit(category="bus_missing")
        self.assertFalse(result["success"])

    def test_invalid_category_not_persisted(self):
        self._submit(category="FAKE_CAT", description="Should not save.")
        # Store file must not exist (nothing valid was saved).
        if self.store_path.exists():
            with self.store_path.open("r", encoding="utf-8") as fh:
                store = json.load(fh)
            self.assertEqual(len(store.get("reports", {})), 0)


# ---------------------------------------------------------------------------
# TEST 3 — Missing required fields
# ---------------------------------------------------------------------------

class TestMissingRequiredFields(_TempStoreTestCase):

    def test_blank_description_fails(self):
        result = self._submit(description="")
        self.assertFalse(result["success"])

    def test_whitespace_description_fails(self):
        result = self._submit(description="   ")
        self.assertFalse(result["success"])

    def test_description_error_type_is_validation(self):
        result = self._submit(description="")
        self.assertEqual(result["error_type"], "validation")

    def test_none_description_fails(self):
        result = submit_report(
            category="BUS_MISSING",
            description=None,
            store_path=self.store_path,
        )
        self.assertFalse(result["success"])

    def test_route_id_is_optional(self):
        """route_id is optional; omitting it must succeed."""
        result = self._submit(description="No route provided.")
        self.assertTrue(result["success"])
        self.assertIsNone(result["route_id"])

    def test_stop_id_is_optional(self):
        result = self._submit(description="No stop provided.")
        self.assertTrue(result["success"])
        self.assertIsNone(result["stop_id"])

    def test_whitespace_route_id_stored_as_none(self):
        result = self._submit(route_id="   ", description="Whitespace route.")
        self.assertTrue(result["success"])
        self.assertIsNone(result["route_id"])

    def test_whitespace_stop_id_stored_as_none(self):
        result = self._submit(stop_id="   ", description="Whitespace stop.")
        self.assertTrue(result["success"])
        self.assertIsNone(result["stop_id"])


# ---------------------------------------------------------------------------
# TEST 4 — Retrieval of active reports
# ---------------------------------------------------------------------------

class TestGetActiveReports(_TempStoreTestCase):

    def test_empty_store_returns_empty_list(self):
        result = self._active()
        self.assertTrue(result["success"])
        self.assertEqual(result["reports"], [])
        self.assertEqual(result["total"], 0)

    def test_submitted_report_appears_in_active(self):
        sub = self._submit()
        active = self._active()
        ids = [r["report_id"] for r in active["reports"]]
        self.assertIn(sub["report_id"], ids)

    def test_multiple_reports_all_returned(self):
        self._submit(description="First")
        self._submit(description="Second")
        self._submit(description="Third")
        result = self._active()
        self.assertEqual(result["total"], 3)

    def test_reports_sorted_newest_first(self):
        self._submit(description="First")
        time.sleep(0.05)
        self._submit(description="Second")
        result = self._active()
        times = [r["created_at"] for r in result["reports"]]
        self.assertEqual(times, sorted(times, reverse=True))

    def test_success_flag_true(self):
        result = self._active()
        self.assertTrue(result["success"])

    def test_disclaimer_present(self):
        result = self._active()
        self.assertIn("unverified", result["disclaimer"].lower())

    def test_filters_used_reported(self):
        result = self._active(route_id="R1", stop_id="S1")
        self.assertEqual(result["filters_used"]["route_id"], "R1")
        self.assertEqual(result["filters_used"]["stop_id"],  "S1")


# ---------------------------------------------------------------------------
# TEST 5 — Expired report exclusion
# ---------------------------------------------------------------------------

class TestExpiredReportExclusion(_TempStoreTestCase):

    def test_expired_report_not_in_active(self):
        sub = self._submit()
        self._expired_store_entry(sub["report_id"])
        active = self._active()
        ids = [r["report_id"] for r in active["reports"]]
        self.assertNotIn(sub["report_id"], ids)

    def test_active_count_excludes_expired(self):
        sub1 = self._submit(description="Active")
        sub2 = self._submit(description="Will expire")
        self._expired_store_entry(sub2["report_id"])
        result = self._active()
        self.assertEqual(result["total"], 1)
        self.assertEqual(result["reports"][0]["report_id"], sub1["report_id"])

    def test_expired_report_still_retrievable_by_id(self):
        """Expired reports must remain on disk and be retrievable by ID."""
        sub = self._submit()
        self._expired_store_entry(sub["report_id"])
        result = self._by_id(sub["report_id"])
        self.assertTrue(result["success"])
        self.assertTrue(result["is_expired"])

    def test_custom_expiry_minutes_respected(self):
        """Very short expiry is clamped to minimum 1 minute — still future."""
        result = self._submit(expiry_minutes=1, description="Short-lived.")
        self.assertTrue(result["success"])
        expires = datetime.fromisoformat(result["expires_at"].replace("Z", "+00:00"))
        now     = datetime.now(timezone.utc)
        # Must still be in the future immediately after submission.
        self.assertGreater(expires, now)

    def test_expiry_clamped_to_max(self):
        result = self._submit(expiry_minutes=99999, description="Long-lived.")
        self.assertTrue(result["success"])
        created = datetime.fromisoformat(result["created_at"].replace("Z", "+00:00"))
        expires = datetime.fromisoformat(result["expires_at"].replace("Z", "+00:00"))
        actual_minutes = (expires - created).total_seconds() / 60.0
        self.assertLessEqual(actual_minutes, MAX_EXPIRY_MINUTES + 1)

    def test_non_integer_expiry_uses_default(self):
        result = self._submit(expiry_minutes="bad", description="Bad expiry.")
        self.assertTrue(result["success"])
        created = datetime.fromisoformat(result["created_at"].replace("Z", "+00:00"))
        expires = datetime.fromisoformat(result["expires_at"].replace("Z", "+00:00"))
        actual_minutes = round((expires - created).total_seconds() / 60.0)
        self.assertEqual(actual_minutes, DEFAULT_EXPIRY_MINUTES)


# ---------------------------------------------------------------------------
# TEST 6 — Filtering by route and stop
# ---------------------------------------------------------------------------

class TestFilterByRouteAndStop(_TempStoreTestCase):

    def setUp(self):
        super().setUp()
        # Populate store with varied reports.
        self._sub_r1_s1 = self._submit(route_id="R1", stop_id="S1",
                                        description="R1 S1 report")
        self._sub_r1_s2 = self._submit(route_id="R1", stop_id="S2",
                                        description="R1 S2 report")
        self._sub_r2_s1 = self._submit(route_id="R2", stop_id="S1",
                                        description="R2 S1 report")
        self._sub_none  = self._submit(description="No route or stop")

    def test_filter_by_route_returns_only_matching(self):
        result = self._active(route_id="R1")
        route_ids = {r["route_id"] for r in result["reports"]}
        self.assertEqual(route_ids, {"R1"})
        self.assertEqual(result["total"], 2)

    def test_filter_by_stop_returns_only_matching(self):
        result = self._active(stop_id="S1")
        stop_ids = {r["stop_id"] for r in result["reports"]}
        self.assertEqual(stop_ids, {"S1"})
        self.assertEqual(result["total"], 2)

    def test_filter_by_route_and_stop_combined(self):
        result = self._active(route_id="R1", stop_id="S1")
        self.assertEqual(result["total"], 1)
        self.assertEqual(result["reports"][0]["route_id"], "R1")
        self.assertEqual(result["reports"][0]["stop_id"],  "S1")

    def test_no_match_returns_empty_list(self):
        result = self._active(route_id="R99")
        self.assertEqual(result["total"], 0)
        self.assertEqual(result["reports"], [])

    def test_no_filter_returns_all_active(self):
        result = self._active()
        self.assertEqual(result["total"], 4)

    def test_get_reports_by_route_wrapper(self):
        result = get_reports_by_route("R2", store_path=self.store_path)
        self.assertTrue(result["success"])
        self.assertEqual(result["total"], 1)
        self.assertEqual(result["reports"][0]["route_id"], "R2")

    def test_get_reports_by_stop_wrapper(self):
        result = get_reports_by_stop("S2", store_path=self.store_path)
        self.assertTrue(result["success"])
        self.assertEqual(result["total"], 1)
        self.assertEqual(result["reports"][0]["stop_id"], "S2")

    def test_blank_route_id_in_wrapper_fails(self):
        result = get_reports_by_route("", store_path=self.store_path)
        self.assertFalse(result["success"])
        self.assertEqual(result["error_type"], "validation")

    def test_blank_stop_id_in_wrapper_fails(self):
        result = get_reports_by_stop("   ", store_path=self.store_path)
        self.assertFalse(result["success"])
        self.assertEqual(result["error_type"], "validation")


# ---------------------------------------------------------------------------
# TEST 7 — Retrieving a report by ID
# ---------------------------------------------------------------------------

class TestGetReportById(_TempStoreTestCase):

    def test_known_id_returns_report(self):
        sub = self._submit()
        result = self._by_id(sub["report_id"])
        self.assertTrue(result["success"])
        self.assertEqual(result["report"]["report_id"], sub["report_id"])

    def test_unknown_id_returns_not_found(self):
        result = self._by_id("00000000-0000-0000-0000-000000000000")
        self.assertFalse(result["success"])
        self.assertEqual(result["error_type"], "not_found")

    def test_is_expired_false_for_active(self):
        sub = self._submit()
        result = self._by_id(sub["report_id"])
        self.assertFalse(result["is_expired"])

    def test_is_expired_true_for_expired(self):
        sub = self._submit()
        self._expired_store_entry(sub["report_id"])
        result = self._by_id(sub["report_id"])
        self.assertTrue(result["is_expired"])

    def test_blank_id_returns_validation_error(self):
        result = get_report_by_id("   ", store_path=self.store_path)
        self.assertFalse(result["success"])
        self.assertEqual(result["error_type"], "validation")

    def test_all_report_fields_present_in_result(self):
        sub = self._submit(route_id="R1", stop_id="S1",
                            description="Detailed observation.")
        result = self._by_id(sub["report_id"])
        report = result["report"]
        for field in ("report_id", "category", "route_id", "stop_id",
                      "description", "created_at", "expires_at",
                      "status", "disclaimer"):
            self.assertIn(field, report, msg=f"Missing field: {field}")


# ---------------------------------------------------------------------------
# TEST 8 — Persistence across service reloads
# ---------------------------------------------------------------------------

class TestPersistenceAcrossReloads(_TempStoreTestCase):

    def test_report_survives_reload(self):
        """Submit a report, then read the store from disk again — it must exist."""
        sub = self._submit()
        report_id = sub["report_id"]

        # Simulate reload: call get_active_reports pointing at same file.
        result = get_active_reports(store_path=self.store_path)
        ids = [r["report_id"] for r in result["reports"]]
        self.assertIn(report_id, ids)

    def test_multiple_reports_survive_reload(self):
        ids = set()
        for i in range(5):
            r = self._submit(description=f"Report {i}")
            ids.add(r["report_id"])

        result = get_active_reports(store_path=self.store_path)
        returned_ids = {r["report_id"] for r in result["reports"]}
        self.assertEqual(ids, returned_ids)

    def test_store_file_is_valid_json(self):
        self._submit(description="Persist check")
        with self.store_path.open("r", encoding="utf-8") as fh:
            data = json.load(fh)   # must not raise
        self.assertIn("reports", data)

    def test_corrupt_store_handled_gracefully(self):
        """A corrupt store file must not crash the service."""
        self.store_path.write_text("<<<not json>>>", encoding="utf-8")
        result = get_active_reports(store_path=self.store_path)
        self.assertTrue(result["success"])
        self.assertEqual(result["total"], 0)

    def test_missing_store_handled_gracefully(self):
        """A missing store file returns an empty active list without crashing."""
        result = get_active_reports(store_path=self.store_path)
        self.assertTrue(result["success"])
        self.assertEqual(result["total"], 0)

    def test_new_submission_to_existing_store_adds_entry(self):
        self._submit(description="First submission")
        self._submit(description="Second submission")
        result = get_active_reports(store_path=self.store_path)
        self.assertEqual(result["total"], 2)


# ---------------------------------------------------------------------------
# TEST 9 — Duplicate and malformed submissions
# ---------------------------------------------------------------------------

class TestDuplicateAndMalformedSubmissions(_TempStoreTestCase):

    def test_duplicate_submission_produces_distinct_ids(self):
        """Identical inputs submitted twice must produce two distinct report IDs."""
        r1 = self._submit(category="BUS_MISSING",
                          route_id="R1", stop_id="S1",
                          description="Bus missing again.")
        r2 = self._submit(category="BUS_MISSING",
                          route_id="R1", stop_id="S1",
                          description="Bus missing again.")
        self.assertNotEqual(r1["report_id"], r2["report_id"])

    def test_both_duplicates_appear_in_active(self):
        r1 = self._submit(description="Dup 1")
        r2 = self._submit(description="Dup 2")
        result = self._active()
        ids = {r["report_id"] for r in result["reports"]}
        self.assertIn(r1["report_id"], ids)
        self.assertIn(r2["report_id"], ids)

    def test_malformed_category_integer_fails(self):
        result = submit_report(
            category=12345,
            description="Bad category type.",
            store_path=self.store_path,
        )
        self.assertFalse(result["success"])

    def test_malformed_category_none_fails(self):
        result = submit_report(
            category=None,
            description="None category.",
            store_path=self.store_path,
        )
        self.assertFalse(result["success"])

    def test_description_with_special_characters_accepted(self):
        result = self._submit(description="Bus #42 wasn't at stop — 09:30! ₹ ✓")
        self.assertTrue(result["success"])

    def test_very_long_route_id_accepted(self):
        result = self._submit(route_id="R" * 100, description="Long route ID.")
        self.assertTrue(result["success"])

    def test_zero_expiry_clamped_to_one_minute(self):
        result = self._submit(expiry_minutes=0, description="Zero expiry.")
        self.assertTrue(result["success"])
        created = datetime.fromisoformat(result["created_at"].replace("Z", "+00:00"))
        expires = datetime.fromisoformat(result["expires_at"].replace("Z", "+00:00"))
        actual = (expires - created).total_seconds() / 60.0
        self.assertGreaterEqual(actual, 1.0)

    def test_negative_expiry_clamped_to_one_minute(self):
        result = self._submit(expiry_minutes=-999, description="Negative expiry.")
        self.assertTrue(result["success"])
        created = datetime.fromisoformat(result["created_at"].replace("Z", "+00:00"))
        expires = datetime.fromisoformat(result["expires_at"].replace("Z", "+00:00"))
        actual = (expires - created).total_seconds() / 60.0
        self.assertGreaterEqual(actual, 1.0)

    def test_failed_submission_does_not_add_entry(self):
        self._submit(category="INVALID_CAT", description="Should not save.")
        # Only valid reports must be in the store.
        result = self._active()
        self.assertEqual(result["total"], 0)


# ---------------------------------------------------------------------------

if __name__ == "__main__":
    unittest.main(verbosity=2)
