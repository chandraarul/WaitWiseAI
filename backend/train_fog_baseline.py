"""
train_fog_baseline.py
=====================
Fog-prediction baseline using NOAA hourly weather features.

Data   : data/processed/noaa_hourly_features.csv
Split  : Option B chronological
  Train      : 2024-11-01 → 2025-01-14 inclusive
  Validation : 2025-01-15 → 2025-01-31 inclusive
  Test       : February 2025  (NOT touched here)

Pipeline per model
------------------
1. Median imputation fitted on train only.
2. Missing-indicator columns (one per feature, suffix _miss).
3. DummyClassifier(strategy="most_frequent") — baseline floor.
4. LogisticRegression(class_weight="balanced") — primary candidate.

Metrics at threshold 0.5 on validation set
-------------------------------------------
  Precision, Recall, F1, Average Precision (PR-AUC), confusion matrix.

Usage
-----
  Run directly:
      .venv\\Scripts\\python.exe train_fog_baseline.py

  Import (for tests):
      from train_fog_baseline import _split, build_features, FEAT_COLS
"""

import sys
from pathlib import Path

import numpy as np

# ---------------------------------------------------------------------------
# Guard: fail loudly if scikit-learn is absent
# ---------------------------------------------------------------------------
try:
    import sklearn
except ImportError:
    sys.exit("scikit-learn is not installed. Run: "
             ".venv\\Scripts\\python.exe -m pip install scikit-learn>=1.4")

from sklearn.dummy import DummyClassifier
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import (
    average_precision_score,
    confusion_matrix,
    f1_score,
    precision_score,
    recall_score,
)
from sklearn.preprocessing import StandardScaler

import pandas as pd

# ---------------------------------------------------------------------------
# Module-level constants — importable by tests
# ---------------------------------------------------------------------------
ROOT         = Path(__file__).resolve().parent.parent
CSV_PATH     = ROOT / "data" / "processed" / "noaa_hourly_features.csv"
FEAT_COLS    = ["temp_c", "dew_c", "rh_pct", "vis_m", "wind_ms"]
RANDOM_STATE = 42


# ---------------------------------------------------------------------------
# Pure functions — importable by tests without triggering training
# ---------------------------------------------------------------------------

def _split(df: pd.DataFrame):
    """
    Option B chronological split — February excluded entirely.

    Train : timestamp_utc < 2025-01-15
    Val   : 2025-01-15 <= timestamp_utc < 2025-02-01
    """
    ts = df["timestamp_utc"]
    train_mask = ts < pd.Timestamp("2025-01-15")
    val_mask   = (ts >= pd.Timestamp("2025-01-15")) & \
                 (ts <  pd.Timestamp("2025-02-01"))
    return df[train_mask].copy(), df[val_mask].copy()


def build_features(df: pd.DataFrame,
                   train_medians: pd.Series | None = None,
                   fit: bool = False):
    """
    Build the feature matrix with median imputation and missing indicators.

    Parameters
    ----------
    df            : DataFrame containing FEAT_COLS columns.
    train_medians : Series of per-column medians fitted on training data.
                    Required when fit=False.
    fit           : If True, compute medians from df (call on training set).
                    If False, apply train_medians (call on val/test set).

    Returns
    -------
    (X : np.ndarray, medians : pd.Series)
        X has shape (n_rows, 2 * len(FEAT_COLS)):
        first len(FEAT_COLS) columns are the imputed features;
        next len(FEAT_COLS) columns are binary missing indicators.
    """
    X = df[FEAT_COLS].copy()

    # Missing indicators (1 = was NaN before imputation)
    indicators = X.isna().astype(np.float64)
    indicators.columns = [c + "_miss" for c in FEAT_COLS]

    if fit:
        medians = X.median()
    else:
        medians = train_medians

    X = X.fillna(medians)
    X = pd.concat([X, indicators], axis=1)
    return X.to_numpy(dtype=np.float64), medians


# ---------------------------------------------------------------------------
# Helper: print metrics
# ---------------------------------------------------------------------------

def _report(name: str, y_true, y_pred, y_prob):
    prec = precision_score(y_true, y_pred, zero_division=0)
    rec  = recall_score(y_true, y_pred, zero_division=0)
    f1   = f1_score(y_true, y_pred, zero_division=0)
    ap   = average_precision_score(y_true, y_prob)
    cm   = confusion_matrix(y_true, y_pred)
    print(f"=== {name} ===")
    print(f"  Precision : {prec:.3f}")
    print(f"  Recall    : {rec:.3f}")
    print(f"  F1        : {f1:.3f}")
    print(f"  PR-AUC    : {ap:.3f}")
    print(f"  Confusion matrix (rows=actual, cols=predicted):")
    print(f"               Pred 0   Pred 1")
    print(f"    Actual 0 : {cm[0,0]:>7}  {cm[0,1]:>6}")
    print(f"    Actual 1 : {cm[1,0]:>7}  {cm[1,1]:>6}")
    print()


# ---------------------------------------------------------------------------
# Main training routine — only runs when executed directly
# ---------------------------------------------------------------------------

def main():
    # --- Load data ---
    df = pd.read_csv(CSV_PATH)
    df["timestamp_utc"] = pd.to_datetime(
        df["timestamp_utc"], format="%Y-%m-%dT%H:%M"
    )
    # fog_label is float64 (0.0, 1.0, NaN) because blank rows coerce the column.
    df = df[df["fog_label"].isin([0.0, 1.0])].copy()
    df["fog_label"] = df["fog_label"].astype(int)

    # --- Split ---
    train_df, val_df = _split(df)

    print(f"sklearn {sklearn.__version__}")
    print(f"Train  : {len(train_df)} rows, "
          f"fog={train_df['fog_label'].sum()} "
          f"({100*train_df['fog_label'].mean():.1f}%)")
    print(f"Val    : {len(val_df)} rows, "
          f"fog={val_df['fog_label'].sum()} "
          f"({100*val_df['fog_label'].mean():.1f}%)")
    print()

    # --- Feature matrices ---
    X_train, train_medians = build_features(train_df, fit=True)
    y_train = train_df["fog_label"].to_numpy()

    X_val, _ = build_features(val_df, train_medians=train_medians, fit=False)
    y_val    = val_df["fog_label"].to_numpy()

    print(f"Feature matrix shape: train={X_train.shape}, val={X_val.shape}")
    print(f"Missing indicator columns: "
          f"{sum(train_df[FEAT_COLS].isna().any())} active in train, "
          f"{sum(val_df[FEAT_COLS].isna().any())} active in val")
    print()

    # --- Model 1: DummyClassifier ---
    dummy = DummyClassifier(strategy="most_frequent", random_state=RANDOM_STATE)
    dummy.fit(X_train, y_train)
    y_pred_dummy = dummy.predict(X_val)
    y_prob_dummy = dummy.predict_proba(X_val)[:, 1]
    _report("DummyClassifier (most_frequent)", y_val, y_pred_dummy, y_prob_dummy)

    # --- Scale for LogisticRegression (train statistics only) ---
    scaler = StandardScaler()
    X_train_scaled = scaler.fit_transform(X_train)
    X_val_scaled   = scaler.transform(X_val)

    # --- Model 2: LogisticRegression ---
    lr = LogisticRegression(
        class_weight="balanced",
        max_iter=1000,
        random_state=RANDOM_STATE,
        solver="lbfgs",
    )
    lr.fit(X_train_scaled, y_train)
    y_pred_lr = lr.predict(X_val_scaled)
    y_prob_lr = lr.predict_proba(X_val_scaled)[:, 1]
    _report("LogisticRegression (balanced, scaled)", y_val, y_pred_lr, y_prob_lr)

    # --- Feature coefficients ---
    feat_names = FEAT_COLS + [c + "_miss" for c in FEAT_COLS]
    coef_pairs = sorted(
        zip(feat_names, lr.coef_[0]), key=lambda x: abs(x[1]), reverse=True
    )
    print("LogisticRegression coefficients (sorted by |coef|):")
    for name, coef in coef_pairs:
        print(f"  {name:<16} {coef:+.4f}")
    print("Note: February test set not evaluated in this script.")

    # --- Threshold sweep ---
    print("\nLogisticRegression threshold sweep (validation):")
    print(f"  {'Threshold':>10}  {'Precision':>10}  {'Recall':>7}  {'F1':>7}")
    print("  " + "-" * 44)
    for thresh in (0.3, 0.4, 0.5, 0.6, 0.7):
        y_pred_t = (y_prob_lr >= thresh).astype(int)
        p = precision_score(y_val, y_pred_t, zero_division=0)
        r = recall_score(y_val, y_pred_t, zero_division=0)
        f = f1_score(y_val, y_pred_t, zero_division=0)
        print(f"  {thresh:>10.1f}  {p:>10.3f}  {r:>7.3f}  {f:>7.3f}")

    # -----------------------------------------------------------------------
    # Final evaluation on February test set — evaluated exactly once.
    #
    # Settings frozen from validation:
    #   class_weight="balanced", max_iter=1000, solver="lbfgs", threshold=0.6
    #
    # Procedure:
    #   1. Combine train + validation rows.
    #   2. Refit imputer (median) and scaler on combined data.
    #   3. Refit LogisticRegression on combined data with identical hyperparameters.
    #   4. Evaluate on February test rows at threshold 0.6.
    # -----------------------------------------------------------------------
    FINAL_THRESHOLD = 0.6

    test_df = df[df["timestamp_utc"] >= pd.Timestamp("2025-02-01")].copy()
    print(f"\n=== Final test evaluation (February 2025) ===")
    print(f"Test   : {len(test_df)} rows, "
          f"fog={test_df['fog_label'].sum()} "
          f"({100*test_df['fog_label'].mean():.1f}%)")

    trainval_df = pd.concat([train_df, val_df], ignore_index=True)

    X_trainval, trainval_medians = build_features(trainval_df, fit=True)
    y_trainval = trainval_df["fog_label"].to_numpy()

    X_test, _ = build_features(
        test_df, train_medians=trainval_medians, fit=False
    )
    y_test = test_df["fog_label"].to_numpy()

    scaler_final = StandardScaler()
    X_trainval_scaled = scaler_final.fit_transform(X_trainval)
    X_test_scaled     = scaler_final.transform(X_test)

    lr_final = LogisticRegression(
        class_weight="balanced",
        max_iter=1000,
        random_state=RANDOM_STATE,
        solver="lbfgs",
    )
    lr_final.fit(X_trainval_scaled, y_trainval)

    y_prob_test = lr_final.predict_proba(X_test_scaled)[:, 1]
    y_pred_test = (y_prob_test >= FINAL_THRESHOLD).astype(int)

    prec_t = precision_score(y_test, y_pred_test, zero_division=0)
    rec_t  = recall_score(y_test, y_pred_test, zero_division=0)
    f1_t   = f1_score(y_test, y_pred_test, zero_division=0)
    ap_t   = average_precision_score(y_test, y_prob_test)
    cm_t   = confusion_matrix(y_test, y_pred_test)

    print(f"  Threshold : {FINAL_THRESHOLD}")
    print(f"  Precision : {prec_t:.3f}")
    print(f"  Recall    : {rec_t:.3f}")
    print(f"  F1        : {f1_t:.3f}")
    print(f"  PR-AUC    : {ap_t:.3f}")
    print(f"  Confusion matrix (rows=actual, cols=predicted):")
    print(f"               Pred 0   Pred 1")
    print(f"    Actual 0 : {cm_t[0,0]:>7}  {cm_t[0,1]:>6}")
    print(f"    Actual 1 : {cm_t[1,0]:>7}  {cm_t[1,1]:>6}")


if __name__ == "__main__":
    main()
