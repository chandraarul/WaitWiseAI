# Fog Prediction Baseline — WaitWise AI

Heuristic fog-risk classification for Delhi winter commutes using NOAA ISD surface observations. This documents the data, feature pipeline, model, and results as implemented in `build_hourly_labels.py`, `build_hourly_features.py`, and `train_fog_baseline.py`.

---

## Dataset

| Item | Value |
|---|---|
| Source | NOAA ISD station **421810-99999** (Palam, Delhi) |
| Raw files | `data/raw/noaa/421810-99999-{2024,2025}.gz` |
| Processed labels | `data/processed/noaa_hourly_labels.csv` |
| Processed features | `data/processed/noaa_hourly_features.csv` |
| Season | November 2024 – February 2025 |
| Total label rows | 2 726 |
| Fog-positive hours | 186 (6.8%) |
| Non-fog hours | 2 534 |
| Discarded (no QC-passing observations) | 6 |

**Fog labelling rule (from `build_hourly_labels.py`):** a UTC hour is labelled fog (1) if at least one observation in that hour carries a WMO present-weather code 40–49 with a good quality flag (0, 1, or 5). Non-fog (0) if no fog code is present but at least one valid observation exists. Blank if every observation in the hour failed quality control.

---

## Features

Five raw variables are extracted from the NOAA ISD mandatory block and aggregated to hourly means over quality-passing observations (QC flags 0, 1, 5).

| Column | Description | Units |
|---|---|---|
| `temp_c` | Air temperature | °C |
| `dew_c` | Dew-point temperature | °C |
| `rh_pct` | Relative humidity (Magnus formula from temp and dew point) | % |
| `vis_m` | Visibility | metres |
| `wind_ms` | Wind speed | m/s |

Sea-level pressure is omitted — it is absent in the majority of FM-15 (METAR) records at this station.

Each feature produces a companion binary missing indicator column (`*_miss`), giving 10 model input columns in total. 20 of 2 726 rows (0.73%) have all features missing; these rows are retained with imputed values and `*_miss = 1`.

**No-leakage rule:** features for label hour H are derived from observations in the *preceding* hour H−1. The shift `feature_hour = obs_hour + 1h` is applied before the join to `noaa_hourly_labels.csv`. No future observation can enter a feature row.

---

## Chronological Split — Option B

| Split | Date range | Rows | Fog | Non-fog |
|---|---|---|---|---|
| **Train** | 2024-11-01 → 2025-01-14 | 1 665 | 142 (8.5%) | 1 523 |
| **Validation** | 2025-01-15 → 2025-01-31 | 404 | 27 (6.7%) | 377 |
| **Test** | 2025-02-01 → 2025-02-28 | 651 | 17 (2.6%) | 634 |

The splits are mutually exclusive and exhaustive over the labeled rows. February data was held out and evaluated exactly once after all modelling decisions were frozen.

---

## Preprocessing

Both imputation and scaling are fitted exclusively on training data and applied to validation and test via transform only — no val or test statistics enter the pipeline.

| Step | Detail |
|---|---|
| Median imputation | Per-column median computed on train; applied to val and test |
| Missing indicators | Binary column per feature, set before imputation |
| Feature scaling | `StandardScaler` fitted on train; val and test transformed |

---

## Models

### Baseline — DummyClassifier (most_frequent)

Always predicts non-fog. Establishes the floor for any useful classifier.

### Candidate — LogisticRegression

```
class_weight = "balanced"
solver       = "lbfgs"
max_iter     = 1000
random_state = 42
```

`class_weight="balanced"` compensates for the 93:7 non-fog:fog imbalance by weighting the minority class inversely proportional to its frequency.

**Top coefficients (scaled features, sorted by |coef|):**

| Feature | Coefficient |
|---|---|
| `vis_m` | −6.48 |
| `rh_pct` | +2.45 |
| `dew_c` | +1.20 |
| `temp_c` | −0.85 |
| `wind_ms` | −0.09 |
| `*_miss` (all five) | +0.15 each |

Visibility dominates — low visibility is the strongest fog signal. Missing-observation hours carry a small positive fog weight, consistent with the fact that station outages cluster during adverse weather.

---

## Validation Metrics (threshold 0.5)

| Model | Precision | Recall | F1 | PR-AUC |
|---|---|---|---|---|
| DummyClassifier | 0.000 | 0.000 | 0.000 | 0.067 |
| LogisticRegression | 0.491 | 1.000 | 0.659 | 0.931 |

PR-AUC random baseline = fog prevalence ≈ 0.067. The logistic regression achieves 0.931.

### Threshold sweep on validation

| Threshold | Precision | Recall | F1 |
|---|---|---|---|
| 0.3 | 0.397 | 1.000 | 0.568 |
| 0.4 | 0.450 | 1.000 | 0.621 |
| 0.5 | 0.491 | 1.000 | 0.659 |
| **0.6** | **0.562** | **1.000** | **0.720** |
| 0.7 | 0.619 | 0.963 | 0.754 |

Threshold 0.6 was selected: recall stays 1.0 (no fog hours missed) while precision improves relative to 0.5. Threshold 0.7 drops one fog hour from recall (26/27) for a marginal F1 gain.

---

## February Test Results (threshold 0.6, evaluated once)

The model was refit on combined train + validation data before evaluating February. Hyperparameters and threshold are identical to the validation-selected configuration.

| Metric | Value |
|---|---|
| Precision | 0.548 |
| Recall | **1.000** |
| F1 | 0.708 |
| PR-AUC | **0.978** |

**Confusion matrix:**

| | Pred: non-fog | Pred: fog |
|---|---|---|
| **Actual: non-fog** | 620 | 14 |
| **Actual: fog** | 0 | 17 |

All 17 February fog hours were correctly identified. 14 non-fog hours were false alarms (2.2% false alarm rate). PR-AUC on the test set (0.978) exceeds validation (0.931), consistent with the model benefiting from January's dense fog period being included in the final training data.

---

## Limitations

**Single station.** All observations are from Palam (station 421810). Fog distribution elsewhere in Delhi-NCR may differ materially.

**Four months of data.** Training on a single winter season risks overfitting to the specific fog patterns of 2024–25. Generalisation to future seasons is unverified.

**Class imbalance.** 6.8% fog prevalence means precision is structurally low; the 14 false alarms in February (2.2%) are acceptable for a safety-oriented alert but should be monitored.

**No sea-level pressure.** SLP is absent from the majority of observations at this station and was excluded. It is a standard fog predictor and its absence may limit model quality.

**Static features only.** No temporal lag features (e.g. visibility trend over the prior 3 hours) are used. Rolling-window features are likely to improve recall precision trade-off.

**Heuristic labels.** Fog hours are determined by WMO present-weather codes reported by the observer, not by an independent visibility sensor threshold. Observer reporting frequency varies and some fog events may be unlabelled.

**Not integrated into the application.** This model is a standalone baseline. It is not connected to any API endpoint or the WAIT/SWITCH decision engine.

---

## Reproducing the pipeline

```bash
# 1. Build fog labels from raw NOAA ISD files
.venv\Scripts\python.exe build_hourly_labels.py

# 2. Extract hourly features with leakage prevention
.venv\Scripts\python.exe build_hourly_features.py

# 3. Train and evaluate the baseline (Option B split + February test)
.venv\Scripts\python.exe train_fog_baseline.py

# 4. Run pipeline unit tests
.venv\Scripts\python.exe -m pytest test_fog_pipeline.py -v
```

Raw NOAA files must be present at `data/raw/noaa/421810-99999-{2024,2025}.gz` before steps 1–2.
