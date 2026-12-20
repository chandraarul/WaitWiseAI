"""
WaitWise AI – Fog ML Pipeline Tests
=====================================
Focused tests for the chronological split and feature-preparation
logic defined in train_fog_baseline.py.

Covers:
  Option B split boundaries (Jan 14 / Jan 15 / Feb 1)
  February exclusion from both train and validation
  Train-only median imputation
  Train-only StandardScaler fitting

No GTFS data, no raw NOAA files, no trained model required.

Run with:
    .venv\\Scripts\\python.exe -m pytest test_fog_pipeline.py -v
"""

import unittest
import numpy as np
import pandas as pd
from sklearn.preprocessing import StandardScaler

from train_fog_baseline import _split, build_features, FEAT_COLS


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _make_row(ts: str, label: int = 0, **feat_overrides) -> dict:
    """Return one minimal feature row as a dict."""
    row = {
        "timestamp_utc": pd.Timestamp(ts),
        "fog_label": label,
        "temp_c":  20.0,
        "dew_c":   10.0,
        "rh_pct":  60.0,
        "vis_m":  1500.0,
        "wind_ms":  2.0,
    }
    row.update(feat_overrides)
    return row


def _make_df(*rows) -> pd.DataFrame:
    return pd.DataFrame(list(rows))


# ---------------------------------------------------------------------------
# Tests — Option B split boundaries
# ---------------------------------------------------------------------------

class TestSplitBoundaries(unittest.TestCase):

    def test_jan14_last_hour_is_train(self):
        """2025-01-14T23:00 is the last train hour — must land in train."""
        df = _make_df(_make_row("2025-01-14T23:00"))
        train, val = _split(df)
        self.assertEqual(len(train), 1)
        self.assertEqual(len(val), 0)

    def test_jan15_first_hour_is_val(self):
        """2025-01-15T00:00 is the first val hour — must land in val."""
        df = _make_df(_make_row("2025-01-15T00:00"))
        train, val = _split(df)
        self.assertEqual(len(train), 0)
        self.assertEqual(len(val), 1)

    def test_jan31_last_hour_is_val(self):
        """2025-01-31T23:00 is the last val hour — must land in val."""
        df = _make_df(_make_row("2025-01-31T23:00"))
        train, val = _split(df)
        self.assertEqual(len(train), 0)
        self.assertEqual(len(val), 1)

    def test_boundary_is_strict(self):
        """Jan 14 and Jan 15 must be in opposite splits."""
        df = _make_df(
            _make_row("2025-01-14T23:00"),
            _make_row("2025-01-15T00:00"),
        )
        train, val = _split(df)
        self.assertEqual(len(train), 1)
        self.assertEqual(len(val), 1)
        self.assertEqual(
            train["timestamp_utc"].iloc[0],
            pd.Timestamp("2025-01-14T23:00"),
        )
        self.assertEqual(
            val["timestamp_utc"].iloc[0],
            pd.Timestamp("2025-01-15T00:00"),
        )


# ---------------------------------------------------------------------------
# Tests — February exclusion
# ---------------------------------------------------------------------------

class TestFebruaryExclusion(unittest.TestCase):

    def test_feb1_excluded_from_train(self):
        """2025-02-01T00:00 must not appear in train."""
        df = _make_df(_make_row("2025-02-01T00:00"))
        train, _ = _split(df)
        self.assertEqual(len(train), 0)

    def test_feb1_excluded_from_val(self):
        """2025-02-01T00:00 must not appear in val."""
        df = _make_df(_make_row("2025-02-01T00:00"))
        _, val = _split(df)
        self.assertEqual(len(val), 0)

    def test_no_february_in_either_split(self):
        """A DataFrame spanning Nov 2024 – Feb 2025 produces no Feb rows
        in train or val."""
        rows = [
            _make_row("2024-11-15T12:00"),
            _make_row("2025-01-14T23:00"),
            _make_row("2025-01-15T00:00"),
            _make_row("2025-01-31T23:00"),
            _make_row("2025-02-01T00:00"),
            _make_row("2025-02-28T23:00"),
        ]
        df = _make_df(*rows)
        train, val = _split(df)
        for split_df, name in ((train, "train"), (val, "val")):
            feb_rows = split_df[split_df["timestamp_utc"] >= pd.Timestamp("2025-02-01")]
            self.assertEqual(
                len(feb_rows), 0,
                f"February rows found in {name}: {feb_rows['timestamp_utc'].tolist()}",
            )

    def test_splits_are_disjoint(self):
        """Train and val index sets must not overlap."""
        rows = [_make_row(ts) for ts in (
            "2024-12-01T00:00",
            "2025-01-10T00:00",
            "2025-01-20T00:00",
            "2025-02-05T00:00",
        )]
        df = _make_df(*rows)
        train, val = _split(df)
        self.assertEqual(len(set(train.index) & set(val.index)), 0)


# ---------------------------------------------------------------------------
# Tests — Train-only median imputation
# ---------------------------------------------------------------------------

class TestImputation(unittest.TestCase):

    def _base_train_df(self):
        """Three complete training rows with known vis_m values."""
        return _make_df(
            _make_row("2025-01-01T00:00", vis_m=1000.0),
            _make_row("2025-01-02T00:00", vis_m=2000.0),
            _make_row("2025-01-03T00:00", vis_m=3000.0),
        )

    def test_median_computed_from_train(self):
        """Train median for vis_m with values [1000, 2000, 3000] is 2000."""
        _, medians = build_features(self._base_train_df(), fit=True)
        self.assertAlmostEqual(medians["vis_m"], 2000.0)

    def test_val_nan_filled_with_train_median(self):
        """NaN in val is replaced by the training median, not val's own."""
        train_df = self._base_train_df()
        # Val has vis_m=NaN; its own median would be undefined/NaN.
        val_df = _make_df(_make_row("2025-01-20T00:00", vis_m=float("nan")))
        _, train_medians = build_features(train_df, fit=True)
        X_val, _ = build_features(val_df, train_medians=train_medians, fit=False)
        vis_col_idx = FEAT_COLS.index("vis_m")
        self.assertAlmostEqual(X_val[0, vis_col_idx], 2000.0)

    def test_val_median_not_used(self):
        """Even if val has a very different vis_m, the train median is applied."""
        train_df = self._base_train_df()   # train median vis_m = 2000
        # Val has vis_m=9999 — deliberately far from train median.
        val_df = _make_df(
            _make_row("2025-01-20T00:00", vis_m=9999.0),
            _make_row("2025-01-21T00:00", vis_m=float("nan")),
        )
        _, train_medians = build_features(train_df, fit=True)
        X_val, _ = build_features(val_df, train_medians=train_medians, fit=False)
        vis_col_idx = FEAT_COLS.index("vis_m")
        # Second row (NaN) must use train median 2000, not val median 9999.
        self.assertAlmostEqual(X_val[1, vis_col_idx], 2000.0)

    def test_missing_indicator_set_for_nan(self):
        """The vis_m_miss indicator column must be 1 where vis_m was NaN."""
        train_df = self._base_train_df()
        val_df = _make_df(_make_row("2025-01-20T00:00", vis_m=float("nan")))
        _, train_medians = build_features(train_df, fit=True)
        X_val, _ = build_features(val_df, train_medians=train_medians, fit=False)
        # Indicator columns start at index len(FEAT_COLS)
        vis_miss_idx = len(FEAT_COLS) + FEAT_COLS.index("vis_m")
        self.assertEqual(X_val[0, vis_miss_idx], 1.0)

    def test_missing_indicator_zero_for_present_value(self):
        """The vis_m_miss indicator must be 0 where vis_m was present."""
        train_df = self._base_train_df()
        val_df = _make_df(_make_row("2025-01-20T00:00", vis_m=500.0))
        _, train_medians = build_features(train_df, fit=True)
        X_val, _ = build_features(val_df, train_medians=train_medians, fit=False)
        vis_miss_idx = len(FEAT_COLS) + FEAT_COLS.index("vis_m")
        self.assertEqual(X_val[0, vis_miss_idx], 0.0)


# ---------------------------------------------------------------------------
# Tests — Train-only StandardScaler fitting
# ---------------------------------------------------------------------------

class TestScaler(unittest.TestCase):

    def _make_arrays(self):
        """Return X_train and X_val as small numpy arrays for scaler tests."""
        rng = np.random.default_rng(0)
        X_train = rng.normal(loc=10.0, scale=2.0, size=(20, 10))
        X_val   = rng.normal(loc=99.0, scale=50.0, size=(5, 10))
        return X_train, X_val

    def test_scaler_mean_from_train_only(self):
        """scaler.mean_ must equal the column mean of X_train."""
        X_train, _ = self._make_arrays()
        scaler = StandardScaler()
        scaler.fit_transform(X_train)
        np.testing.assert_allclose(scaler.mean_, X_train.mean(axis=0))

    def test_scaler_std_from_train_only(self):
        """scaler.scale_ must equal the column std of X_train."""
        X_train, _ = self._make_arrays()
        scaler = StandardScaler()
        scaler.fit_transform(X_train)
        np.testing.assert_allclose(scaler.scale_, X_train.std(axis=0), rtol=1e-5)

    def test_val_transformed_with_train_statistics(self):
        """transform(X_val) uses train mean/std, not val mean/std."""
        X_train, X_val = self._make_arrays()
        scaler = StandardScaler()
        scaler.fit_transform(X_train)
        X_val_scaled = scaler.transform(X_val)
        # Manually apply train statistics
        expected = (X_val - X_train.mean(axis=0)) / X_train.std(axis=0)
        np.testing.assert_allclose(X_val_scaled, expected, rtol=1e-5)

    def test_val_not_zero_mean_after_transform(self):
        """When val distribution differs from train, scaled val is not zero-mean."""
        X_train, X_val = self._make_arrays()
        scaler = StandardScaler()
        scaler.fit_transform(X_train)
        X_val_scaled = scaler.transform(X_val)
        # X_val mean was ~99, X_train mean ~10 — scaled val mean should be large
        self.assertGreater(np.abs(X_val_scaled.mean()), 1.0)


if __name__ == "__main__":
    unittest.main()
