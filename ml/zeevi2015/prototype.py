"""[PROTOTYPE] Pooled CatBoost glucose-response model with per-person empirical-Bayes calibration.

Internal prototype only. What it is:

* a CatBoost model (Zeevi hyper-parameters, see ``models.catboost_zeevi``) trained on every
  qualifying meal of the pooled sources (CGMacros, Duke BIG IDEAs, BUT and, when supplied,
  BetterHealth customers), target = Zeevi-convention 2-h iAUC in mg/dl*h;
* features = the 28 Zeevi features the public data can supply plus the 5 CGMacros extras
  (``PROTOTYPE_FEATURES``; missing values are left missing, CatBoost routes them natively);
* a per-person offset (``personalization.eb_offset``) that switches on once the person has
  ``CALIBRATION_MIN_MEALS`` scored meals. Variance components come from out-of-fold residuals of
  people the model had not seen, so the shrinkage is not tuned on in-sample fit.

What it is not: validated across sensors or populations (external validation failed in 6/6
directions, ``documentation/zeevi2015/02-results.md`` section 4), clinically evaluated, or
licensed for commercial use when CGMacros (CC BY-NC-SA 4.0) is among the training sources.
The bundle manifest records this and the backend refuses such a bundle in staging/production.

Nothing here pickles Python objects: the model is CatBoost's own ``.cbm`` format and the bundle
metadata is JSON, checked by SHA-256 on load.
"""

from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path

import numpy as np
import pandas as pd

from ml.zeevi2015 import CONVENTION
from ml.zeevi2015.datasets import Cohort
from ml.zeevi2015.features import CGM, CLINICAL, GROUPS, LOG, MEAL, PERSONAL, meal_features
from ml.zeevi2015.models import catboost_zeevi
from ml.zeevi2015.personalization import eb_offset, variance_components

MODEL_ID = "zeevi-prototype-catboost-v1"
CALIBRATION_MIN_MEALS = 10
PROTOTYPE_FEATURES = MEAL + LOG + CGM + CLINICAL + PERSONAL  # 34 columns, see 02-results.md
CONTEXT = [c for c in LOG + CGM if c != "hour"]  # what a not-yet-eaten meal must borrow
HOUR_BINS = [0, 6, 10, 14, 18, 24]

SOURCE_LICENCES = {
    "cgmacros": ("CC-BY-NC-SA-4.0", False),
    "duke": ("ODC-By-1.0", True),
    "but": ("CC-BY-4.0", True),
    "betterhealth": ("proprietary-customer-data", True),
}


def source_of(dataset: str) -> str:
    for key in SOURCE_LICENCES:
        if dataset.startswith(key):
            return key
    return dataset


def _sha256(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def make_model(seed: int = 0, iterations: int | None = None):
    m = catboost_zeevi(seed)
    if iterations:
        m.set_params(iterations=iterations)
    return m


def grouped_oof(
    table: pd.DataFrame, folds: int = 5, seed: int = 0, iterations: int | None = None
) -> tuple[np.ndarray, np.ndarray]:
    """Out-of-fold predictions where each person's meals are predicted by a model that never saw
    that person (GroupKFold on ``subject_id``). Returns (predictions, fold index)."""
    from sklearn.model_selection import GroupKFold

    X = table[PROTOTYPE_FEATURES].to_numpy(float)
    y = table["iauc"].to_numpy(float)
    groups = table["subject_id"].to_numpy()
    n_people = len(np.unique(groups))
    pred = np.full(len(table), np.nan)
    fold_of = np.full(len(table), -1)
    gkf = GroupKFold(n_splits=min(folds, n_people), shuffle=True, random_state=seed)
    for k, (tr, te) in enumerate(gkf.split(X, y, groups)):
        model = make_model(seed, iterations).fit(X[tr], y[tr])
        pred[te] = model.predict(X[te])
        fold_of[te] = k
    return pred, fold_of


def _hour_bin(hour: float) -> str:
    i = int(np.searchsorted(HOUR_BINS, hour % 24, side="right")) - 1
    return f"{HOUR_BINS[i]:02d}-{HOUR_BINS[i + 1]:02d}"


def typical_context(table: pd.DataFrame) -> dict:
    """Median context features per time-of-day bin (population fallback for planned meals)."""
    out: dict[str, dict[str, float | None]] = {}
    bins = table["hour"].map(_hour_bin)
    for b, sub in table.groupby(bins):
        out[str(b)] = {c: _median(sub[c]) for c in CONTEXT}
    return out


def _median(col: pd.Series) -> float | None:
    col = col.dropna()
    return _num(col.median()) if len(col) else None


def _num(v) -> float | None:
    return None if v is None or not np.isfinite(v) else float(v)


def fit_bundle(
    table: pd.DataFrame,
    out_dir: Path,
    oof: np.ndarray | None = None,
    seed: int = 0,
    iterations: int | None = None,
    synthetic_sources: tuple[str, ...] = (),
    evaluation: dict | None = None,
) -> dict:
    """Train on every row of ``table`` and write ``model.cbm`` + ``bundle.json`` to ``out_dir``.

    ``oof`` (person-grouped out-of-fold predictions) provides the residuals for the calibration
    variance components and the interval; it is computed here when not given.
    """
    out_dir = Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    if oof is None:
        oof, _ = grouped_oof(table, seed=seed, iterations=iterations)
    resid = table["iauc"].to_numpy(float) - oof
    tau2, sigma_w2 = variance_components(resid, table["subject_id"].to_numpy())
    model = make_model(seed, iterations).fit(
        table[PROTOTYPE_FEATURES].to_numpy(float), table["iauc"].to_numpy(float)
    )
    model_path = out_dir / "model.cbm"
    model.save_model(str(model_path))
    sources = []
    for src, sub in table.groupby(table["dataset"].map(source_of)):
        licence, commercial = SOURCE_LICENCES.get(str(src), ("unknown", False))
        sources.append(
            {
                "source": str(src),
                "datasets": sorted(sub["dataset"].unique().tolist()),
                "licence": licence,
                "commercial_use_permitted": commercial,
                "synthetic": str(src) in synthetic_sources
                or any("synthetic" in d for d in sub["dataset"].unique()),
                "people": int(sub["subject_id"].nunique()),
                "meals": int(len(sub)),
            }
        )
    non_commercial = [s["source"] for s in sources if not s["commercial_use_permitted"]]
    ids = "\n".join(sorted(table["subject_id"].astype(str).unique()))
    manifest = {
        "model_id": MODEL_ID,
        "created_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "target": {"name": "iauc", "convention": CONVENTION, "unit": "mg/dl*h"},
        "algorithm": "catboost (Zeevi hyper-parameters; models.catboost_zeevi)",
        "iterations": int(model.get_params()["iterations"]),
        "seed": seed,
        "features": PROTOTYPE_FEATURES,
        "feature_groups": {k: v for k, v in GROUPS.items() if k != "cgm_baseline_ext"},
        "source_datasets": sources,
        "dataset_license": "CC-BY-NC-SA-4.0" if "cgmacros" in non_commercial else "composite",
        "non_commercial_sources": non_commercial,
        "commercial_use_permitted": not non_commercial,
        "allowed_uses": ["research", "internal-prototype"],
        # A person must verify the dataset rights (licence terms, attribution, any terms of use
        # beyond the licence) and record it here before staging/production will load the bundle.
        "rights_verification": {"status": "pending", "verified_by": None, "verified_on": None},
        "contains_customer_data": any(s["source"] == "betterhealth" for s in sources),
        "synthetic_data_included": any(s["synthetic"] for s in sources),
        "person_ids_sha256": hashlib.sha256(ids.encode()).hexdigest(),
        "artifact_sha256": _sha256(model_path),
        "not_for": [
            "clinical decisions",
            "patient-facing output",
            "commercial deployment while non-commercial sources are included",
        ],
    }
    lo, hi = np.nanquantile(resid, [0.1, 0.9])
    bundle = {
        "manifest": manifest,
        "calibration": {
            "method": "empirical-Bayes offset (personalization.eb_offset)",
            "min_meals": CALIBRATION_MIN_MEALS,
            "tau2": tau2,
            "sigma_w2": sigma_w2,
            "variance_source": "person-grouped out-of-fold residuals",
        },
        "interval": {
            "level": 0.8,
            "residual_q10": float(lo),
            "residual_q90": float(hi),
            "note": "Pooled out-of-fold residual quantiles; coverage for an individual can be "
            "far lower (worst person 0.26 in the CGMacros reconstruction).",
        },
        "typical_context": typical_context(table),
        "feature_ranges": {
            c: [float(table[c].min()), float(table[c].max())]
            for c in ABSTAIN_IF_OUTSIDE
            if table[c].notna().any()
        },
        "population_context": {c: _median(table[c]) for c in CONTEXT},
        "evaluation": evaluation or {},
    }
    (out_dir / "bundle.json").write_text(json.dumps(bundle, indent=2, default=_json))
    return bundle


def _json(o):
    if isinstance(o, (np.floating, np.integer)):
        return o.item()
    raise TypeError(type(o))


# ---------------------------------------------------------------- inference


@dataclass
class Calibration:
    meals: int
    active: bool
    offset: float
    shrinkage: float
    min_meals: int


class PrototypePredictor:
    """Loads a bundle written by ``fit_bundle`` and predicts the iAUC of proposed meals."""

    def __init__(self, directory: Path):
        from catboost import CatBoostRegressor

        directory = Path(directory)
        self.bundle = json.loads((directory / "bundle.json").read_text())
        self.manifest = self.bundle["manifest"]
        path = directory / "model.cbm"
        if _sha256(path) != self.manifest["artifact_sha256"]:
            raise ValueError("model.cbm does not match the bundle's artifact_sha256")
        self.model = CatBoostRegressor()
        self.model.load_model(str(path))
        self.features: list[str] = self.manifest["features"]
        self.directory = directory

    # --- population model

    def predict_frame(self, frame: pd.DataFrame) -> np.ndarray:
        cols = {c: frame[c] if c in frame else np.nan for c in self.features}
        X = pd.DataFrame(cols, index=frame.index).to_numpy(float)
        return np.asarray(self.model.predict(X), float)

    # --- calibration

    def calibration(self, history: pd.DataFrame) -> Calibration:
        """``history`` = the person's scored meals (``build_table`` rows: features + iauc)."""
        cal = self.bundle["calibration"]
        k = len(history)
        if k < cal["min_meals"]:
            return Calibration(k, False, 0.0, 0.0, cal["min_meals"])
        pop = self.predict_frame(history)
        y = history["iauc"].to_numpy(float)
        _, shrink = eb_offset(pop, y, np.zeros(1), cal["tau2"], cal["sigma_w2"])
        offset = shrink * float(np.mean(y - pop))
        return Calibration(k, True, float(offset), float(shrink), cal["min_meals"])

    # --- proposed meals

    def featurise_proposed(
        self,
        meal: dict,
        cohort: Cohort | None = None,
        subject_id: str | None = None,
        history: pd.DataFrame | None = None,
        subject: dict | None = None,
    ) -> tuple[dict, str]:
        """Features for a meal that has not been eaten.

        ``meal``: nutrient keys (energy, carbohydrate, protein, fat, fiber, sugars), ``hour``
        (local) and optionally ``t_min`` on the cohort's axis for "eat it now" predictions.
        Context (prior intake, pre-meal CGM) source, in order:
        ``measured`` - CGM covers the 4 h before ``t_min``;
        ``typical_personal`` - medians of the person's own meals within 2 h of that hour (>=3);
        ``typical_population`` - training medians for that time-of-day bin.
        """
        row = {c: meal.get(c, np.nan) for c in MEAL if c != "carb_fat_ratio"}
        row["hour"] = float(meal["hour"])
        row["carb_fat_ratio"] = row.get("carbohydrate", np.nan) / (row.get("fat", np.nan) + 1.0)
        source = "typical_population"
        context: dict[str, float] = {}
        t_at = meal.get("t_min")
        if cohort is not None and subject_id in cohort.glucose and t_at is not None:
            t, _ = cohort.glucose[subject_id]
            covered = t[0] <= t_at - 240 and t[-1] >= t_at - 2 * cohort.interval_for(subject_id)
            if covered:
                raw = cohort.meals[cohort.meals.subject_id == subject_id]
                feats = meal_features(cohort, subject_id, raw, {**meal, **row}, float(t[0]))
                context = {c: feats[c] for c in CONTEXT}
                source = "measured"
        if not context and history is not None and len(history):
            d = (history["hour"] - row["hour"]).abs()
            near = history[np.minimum(d, 24 - d) <= 2]
            if len(near) >= 3:
                context = {c: np.nan if (v := _median(near[c])) is None else v for c in CONTEXT}
                source = "typical_personal"
        if not context:
            typ = self.bundle["typical_context"].get(_hour_bin(row["hour"]))
            typ = typ or self.bundle["population_context"]
            context = {c: (np.nan if v is None else v) for c, v in typ.items()}
        row.update(context)
        for c in CLINICAL + PERSONAL:
            v = (subject or {}).get(c)
            row[c] = np.nan if v is None else float(v)
        return row, source

    def predict_proposed(
        self,
        meals: list[dict],
        cohort: Cohort | None = None,
        subject_id: str | None = None,
        history: pd.DataFrame | None = None,
        subject: dict | None = None,
    ) -> dict:
        cal = (
            self.calibration(history)
            if history is not None
            else Calibration(0, False, 0.0, 0.0, CALIBRATION_MIN_MEALS)
        )
        rows, sources = [], []
        for m in meals:
            r, s = self.featurise_proposed(m, cohort, subject_id, history, subject)
            rows.append(r)
            sources.append(s)
        frame = pd.DataFrame(rows)
        pop = self.predict_frame(frame)
        out = [
            self._prediction(m.get("key", i), float(pop[i]), cal, sources[i], rows[i])
            for i, m in enumerate(meals)
        ]
        return {
            "model_id": self.manifest["model_id"],
            "unit": "mg/dl*h (2-h incremental AUC, Zeevi convention)",
            "calibration": cal.__dict__,
            "range_qualification": RANGE_QUALIFICATION,
            "predictions": out,
        }

    def _out_of_range(self, row: dict) -> list[str]:
        """Meal-content features outside the training range (no extrapolation is attempted)."""
        ranges = self.bundle.get("feature_ranges") or {}
        bad = []
        for c in ABSTAIN_IF_OUTSIDE:
            v, r = row.get(c), ranges.get(c)
            if r and v is not None and np.isfinite(v) and not r[0] <= v <= r[1]:
                bad.append(c)
        return bad

    def _prediction(self, key, pop: float, cal: Calibration, source: str, row: dict) -> dict:
        missing = [c for c in self.features if not np.isfinite(row.get(c, np.nan))]
        base = {
            "key": key,
            "context_source": source,
            "missing_features": missing,
            "out_of_range_check": "applied" if self.bundle.get("feature_ranges") else "unavailable",
        }
        reasons = []
        absent = [c for c in REQUIRED_MEAL_FEATURES if c in missing]
        if absent:
            reasons.append("missing meal content: " + ", ".join(absent))
        outside = self._out_of_range(row)
        if outside:
            reasons.append("outside training range: " + ", ".join(outside))
        if not np.isfinite(pop):
            reasons.append("non-finite model output")
        if reasons:
            return base | {"status": "abstained", "abstention_reasons": reasons, "estimate": None}
        est = pop + (cal.offset if cal.active else 0.0)
        return base | {
            "status": "experimental_prediction",
            "population_estimate": round(max(pop, 0.0), 1),
            "estimate": round(max(est, 0.0), 1),
            "pooled_residual_range_80": pooled_range(est, self.bundle["interval"]),
        }


# Pooled ranges are not individual uncertainty: they describe the spread of errors across all
# out-of-fold meals of all people, and coverage for one person can be far lower.
RANGE_QUALIFICATION = (
    "pooled_residual_range_80 = estimate + 10th/90th percentile of out-of-fold residuals pooled "
    "over all training people and meals. It is not a validated individual prediction interval; "
    "in the CGMacros reconstruction, coverage of a nominal 80% pooled range was 0.79 overall but "
    "0.26 for the worst person."
)
REQUIRED_MEAL_FEATURES = ["energy", "carbohydrate", "protein", "fat"]
ABSTAIN_IF_OUTSIDE = ["energy", "carbohydrate", "protein", "fat", "fiber"]


def pooled_range(estimate: float, interval: dict) -> list[float]:
    """Ordered, finite, non-negative [low, high] around ``estimate`` (iAUC cannot be negative)."""
    lo = max(estimate + float(interval["residual_q10"]), 0.0)
    hi = max(estimate + float(interval["residual_q90"]), 0.0)
    point = max(estimate, 0.0)
    lo, hi = min(lo, point), max(hi, point)
    return [round(lo, 1), round(hi, 1)]


def licence_refusal(manifest: dict, environment: str) -> str | None:
    """Reason to refuse a bundle in this environment, or None."""
    if environment in {"staging", "production"}:
        if not manifest.get("commercial_use_permitted", False):
            return (
                "Prototype bundle includes non-commercial sources "
                f"{manifest.get('non_commercial_sources')}; refused outside development/test"
            )
        if manifest.get("synthetic_data_included"):
            return "Prototype bundle includes synthetic data; refused outside development/test"
        rights = manifest.get("rights_verification") or {}
        if rights.get("status") != "verified" or not rights.get("verified_by"):
            return "Dataset rights of the prototype bundle are not verified; refused"
    return None
