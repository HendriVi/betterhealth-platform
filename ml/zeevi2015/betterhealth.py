"""Import BetterHealth's own data into the same ``Cohort`` shape as the public datasets.

Two entry points produce identical feature formats:

* ``load_betterhealth(directory)``: file exports (for retraining). Layout::

      <dir>/participants.csv      participant_id, age, sex, bmi | (weight_kg, height_cm)
      <dir>/meals.csv             participant_id, timestamp, timezone, energy_kcal,
                                  carbohydrate_g, protein_g, fat_g, [fiber_g], [sugars_g],
                                  [weight_g]
      <dir>/blood.csv             participant_id, analyte, value, unit, [measured_at]
      <dir>/cgm/<participant_id>__libre.csv    LibreView export, unchanged
      <dir>/cgm/<participant_id>__dexcom.csv   Dexcom Clarity export, unchanged
      <dir>/import.json           optional: {"libre_timestamp_format": "%d-%m-%Y %H:%M",
                                  "dexcom_timestamp_format": ...} when timestamps are not ISO
      <dir>/SYNTHETIC             marker file for generated test data

* ``cohort_from_records(...)``: in-memory records (used by the API from the database).

Units are never guessed. Every lab value must carry a unit from ``LAB_UNITS``; anything else is
rejected and listed in the import report. Glucose is stored internally in mg/dl (as the public
datasets), meal times are converted to UTC with the stated IANA zone and never shifted.
Participant ids are kept as given, prefixed ``betterhealth:``; nobody is linked to a public
dataset.
"""

from __future__ import annotations

import io
import json
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path

import numpy as np
import pandas as pd

from ml.zeevi2015.datasets import MGDL_PER_MMOL, Cohort

NAME = "betterhealth"
LICENCE = "proprietary-customer-data"

# feature -> {accepted unit: converter to the canonical unit used by the public datasets}.
# Factors: glucose 18.0182 mg/dl per mmol/l; triglycerides 88.57; cholesterol 38.67;
# insulin 6.0 pmol/l per uIU/ml; HbA1c IFCC->NGSP master equation (NGSP = 0.09148*IFCC + 2.152).
LAB_UNITS: dict[str, dict[str, float | Callable[[float], float]]] = {
    "hba1c": {"%": 1.0, "mmol/mol": lambda v: 0.09148 * v + 2.152},
    "fasting_glucose": {"mg/dL": 1.0, "mmol/L": MGDL_PER_MMOL},
    "fasting_insulin": {"uIU/mL": 1.0, "mIU/L": 1.0, "pmol/L": 1 / 6.0},
    "triglycerides": {"mg/dL": 1.0, "mmol/L": 88.57},
    "total_cholesterol": {"mg/dL": 1.0, "mmol/L": 38.67},
    "hdl": {"mg/dL": 1.0, "mmol/L": 38.67},
    "ldl": {"mg/dL": 1.0, "mmol/L": 38.67},
}
LAB_ALIASES = {
    "a1c": "hba1c",
    "glucose": "fasting_glucose",
    "insulin": "fasting_insulin",
    "tg": "triglycerides",
    "cholesterol": "total_cholesterol",
    "hdl_cholesterol": "hdl",
    "ldl_cholesterol": "ldl",
}
MEAL_COLUMNS = {
    "energy_kcal": "energy",
    "carbohydrate_g": "carbohydrate",
    "protein_g": "protein",
    "fat_g": "fat",
    "fiber_g": "fiber",
    "sugars_g": "sugars",
    "weight_g": "weight_g",
    # Recorded as context; not a model feature (no training dataset records caffeine).
    "caffeine_mg": "caffeine",
}
REQUIRED_MEAL = ["participant_id", "timestamp", "timezone", "energy_kcal", "carbohydrate_g",
                 "protein_g", "fat_g"]  # fmt: skip
PLAUSIBLE_MGDL = (27.0, 630.0)  # same bounds as the backend importer (1.5-35 mmol/l)


@dataclass
class ImportReport:
    participants: int = 0
    cgm_files: dict[str, dict] = field(default_factory=dict)
    meals_read: int = 0
    meals_rejected: list[dict] = field(default_factory=list)
    labs_read: int = 0
    labs_rejected: list[dict] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)

    def as_dict(self) -> dict:
        return {
            "participants": self.participants,
            "cgm_files": self.cgm_files,
            "meals_read": self.meals_read,
            "meals_rejected": self.meals_rejected[:50],
            "meals_rejected_count": len(self.meals_rejected),
            "labs_read": self.labs_read,
            "labs_rejected": self.labs_rejected[:50],
            "labs_rejected_count": len(self.labs_rejected),
            "warnings": self.warnings,
        }


def _pid(raw: object) -> str:
    return f"{NAME}:{str(raw).strip()}"


# ---------------------------------------------------------------- CGM


def detect_unit(content: str) -> str:
    """LibreView and Dexcom put the unit in the column header; refuse when it is absent or mixed."""
    head = "\n".join(content.lstrip("﻿").splitlines()[:30])
    mg, mmol = "mg/dL" in head, "mmol/L" in head
    if mg == mmol:
        raise ValueError("Glucose unit not identifiable from the export header")
    return "mg/dL" if mg else "mmol/L"


def parse_cgm_export(
    content: str, provider: str, zone: str, unit: str | None = None, fmt: str | None = None
) -> tuple[list[datetime], np.ndarray, dict]:
    """Return UTC times, mg/dl values and the parser report for a LibreView or Dexcom export.

    Reuses the backend parser (``app.glucose.processing.parse_csv``) so the API and the training
    pipeline read files identically.
    """
    from app.glucose.processing import parse_csv

    if provider not in {"libreview", "dexcom"}:
        raise ValueError("provider must be 'libreview' or 'dexcom'")
    unit = unit or detect_unit(content)
    rows, report = parse_csv(content, provider, unit, zone, fmt)
    if not rows and report["rejected"] and not fmt:
        raise ValueError(
            "No reading parsed. Timestamps are not ISO 8601: state the export's format in "
            "import.json (libre_timestamp_format / dexcom_timestamp_format), e.g. %d-%m-%Y %H:%M"
        )
    times = [t for t, _ in rows]
    mgdl = np.array([v * MGDL_PER_MMOL for _, v in rows], float)
    report = {**report, "unit": unit, "readings": len(rows)}
    if provider == "libreview":
        # LibreView mixes 15-min "Historic" with on-demand "Scan" rows. Keep the historic grid
        # where it exists so the sampling interval is regular (scans would add irregular points).
        report["note"] = "historic readings preferred over scans by the backend parser"
    return times, mgdl, report


def detect_interval(minutes: np.ndarray) -> float:
    if len(minutes) < 3:
        return 5.0
    step = float(np.median(np.diff(minutes)))
    return 15.0 if step >= 10 else 5.0


# ---------------------------------------------------------------- meals, labs, people


def read_meal_log(content: str, report: ImportReport) -> pd.DataFrame:
    frame = pd.read_csv(io.StringIO(content), dtype=str)
    frame.columns = [c.strip() for c in frame.columns]
    missing = [c for c in REQUIRED_MEAL if c not in frame]
    if missing:
        raise ValueError(f"meal log is missing columns: {missing}")
    out = []
    for i, r in enumerate(frame.to_dict("records"), start=2):
        try:
            ts = pd.Timestamp(r["timestamp"])
            if ts.tzinfo is None:
                ts = ts.tz_localize(str(r["timezone"]), ambiguous="raise", nonexistent="raise")
            local = ts.tz_convert(str(r["timezone"]))
            row: dict[str, object] = {
                "subject_id": _pid(r["participant_id"]),
                "at": ts.tz_convert("UTC"),
                "hour": local.hour + local.minute / 60,
            }
            for src, dst in MEAL_COLUMNS.items():
                raw = r.get(src)
                row[dst] = float(raw) if raw not in (None, "") and pd.notna(raw) else np.nan
            for c in ("energy", "carbohydrate", "protein", "fat"):
                v = float(row[c])  # type: ignore[arg-type]
                if not np.isfinite(v) or v < 0:
                    raise ValueError(f"{c} missing or negative")
            out.append(row)
        except Exception as exc:  # noqa: BLE001 - every bad row is reported, none is guessed
            report.meals_rejected.append({"line": i, "reason": str(exc)[:120]})
    report.meals_read = len(out)
    return pd.DataFrame(out)


def canonical_lab(analyte: str, value: float, unit: str) -> tuple[str, float]:
    key = analyte.strip().lower().replace(" ", "_")
    key = LAB_ALIASES.get(key, key)
    if key not in LAB_UNITS:
        raise ValueError(f"unknown analyte {analyte!r}")
    conv = LAB_UNITS[key].get(unit.strip())
    if conv is None:
        raise ValueError(f"unit {unit!r} not accepted for {key}; use one of {list(LAB_UNITS[key])}")
    if not np.isfinite(value):
        raise ValueError("non-finite value")
    out = conv(value) if callable(conv) else value * conv
    return key, float(out)


def read_blood_panel(content: str, report: ImportReport) -> pd.DataFrame:
    """Latest value per participant and analyte, in canonical units (one column per analyte)."""
    frame = pd.read_csv(io.StringIO(content), dtype=str)
    frame.columns = [c.strip() for c in frame.columns]
    rows = []
    for i, r in enumerate(frame.to_dict("records"), start=2):
        try:
            key, val = canonical_lab(str(r["analyte"]), float(r["value"]), str(r["unit"]))
            when = pd.Timestamp(r["measured_at"]) if r.get("measured_at") else pd.NaT
            rows.append({"subject_id": _pid(r["participant_id"]), "k": key, "v": val, "w": when})
        except Exception as exc:  # noqa: BLE001
            report.labs_rejected.append({"line": i, "reason": str(exc)[:160]})
    report.labs_read = len(rows)
    if not rows:
        return pd.DataFrame(columns=["subject_id"])
    labs = pd.DataFrame(rows).sort_values("w", na_position="first")
    wide = labs.groupby(["subject_id", "k"])["v"].last().unstack("k").reset_index()
    wide.columns.name = None
    return wide


def read_participants(content: str) -> pd.DataFrame:
    frame = pd.read_csv(io.StringIO(content))
    frame.columns = [c.strip() for c in frame.columns]
    out = pd.DataFrame({"subject_id": frame["participant_id"].map(_pid)})

    def num(c: str) -> pd.Series:
        if c not in frame:
            return pd.Series(np.nan, index=frame.index)
        return pd.to_numeric(pd.Series(frame[c]), errors="coerce")

    out["age"] = num("age")
    sex = frame["sex"] if "sex" in frame else pd.Series("", index=frame.index)
    out["sex_female"] = (
        sex.astype(str)
        .str.strip()
        .str.lower()
        .map({"f": 1.0, "female": 1.0, "m": 0.0, "male": 0.0})
    )
    out["bmi"] = num("bmi").fillna(num("weight_kg") / (num("height_cm") / 100) ** 2)
    return out


# ---------------------------------------------------------------- assembly


def cohort_from_records(
    glucose: dict[str, tuple[list[datetime], np.ndarray]],
    meals: pd.DataFrame,
    subjects: pd.DataFrame,
    synthetic: bool = False,
) -> Cohort:
    """Build a Cohort from UTC glucose series (mg/dl) and a meal frame with a UTC ``at`` column.

    Each person's minute axis starts at their first reading, as in the public loaders.
    """
    g_out: dict[str, tuple[np.ndarray, np.ndarray]] = {}
    origin: dict[str, pd.Timestamp] = {}
    intervals: dict[str, float] = {}
    for sid, (times, values) in glucose.items():
        if len(times) < 10:
            continue
        ts = pd.to_datetime(pd.Series(times), utc=True)
        o = ts.iloc[0]
        minutes = ((ts - o).dt.total_seconds() / 60).to_numpy(float)
        v = np.asarray(values, float)
        ok = (v >= PLAUSIBLE_MGDL[0]) & (v <= PLAUSIBLE_MGDL[1])
        g_out[sid], origin[sid] = (minutes[ok], v[ok]), o
        intervals[sid] = detect_interval(minutes[ok])
    m = meals[meals.subject_id.isin(g_out)].copy() if len(meals) else meals
    if len(m):
        m["t_min"] = [(at - origin[s]).total_seconds() / 60 for s, at in zip(m.subject_id, m["at"])]
        m = m.drop(columns=["at"])
    return Cohort(
        f"{NAME}-synthetic" if synthetic else NAME,
        LICENCE,
        "Libre/Dexcom (customer exports)",
        5.0,
        g_out,
        m,
        subjects,
        {},
        origin,
        intervals=intervals,
    )


def load_betterhealth(directory: Path, synthetic: bool | None = None) -> tuple[Cohort, dict]:
    root = Path(directory)
    report = ImportReport()
    config = (
        json.loads((root / "import.json").read_text()) if (root / "import.json").exists() else {}
    )
    zones: dict[str, str] = {}
    meals = pd.DataFrame()
    if (root / "meals.csv").exists():
        raw = (root / "meals.csv").read_text()
        meals = read_meal_log(raw, report)
        log = pd.read_csv(io.StringIO(raw), dtype=str)
        zones = {
            _pid(p): str(z) for p, z in zip(log["participant_id"], log["timezone"], strict=True)
        }
    subjects = (
        read_participants((root / "participants.csv").read_text())
        if (root / "participants.csv").exists()
        else pd.DataFrame(columns=["subject_id"])
    )
    if (root / "blood.csv").exists():
        labs = read_blood_panel((root / "blood.csv").read_text(), report)
        subjects = subjects.merge(labs, on="subject_id", how="outer")
    glucose: dict[str, tuple[list[datetime], np.ndarray]] = {}
    for path in sorted((root / "cgm").glob("*__*.csv")):
        participant, kind = path.stem.rsplit("__", 1)
        provider = {"libre": "libreview", "dexcom": "dexcom"}.get(kind.lower())
        sid = _pid(participant)
        if provider is None:
            report.warnings.append(f"{path.name}: unknown sensor suffix (use __libre or __dexcom)")
            continue
        zone = zones.get(sid, "UTC")
        if sid not in zones:
            report.warnings.append(f"{path.name}: no meals logged; timezone assumed UTC")
        try:
            fmt = config.get(f"{kind.lower()}_timestamp_format")
            times, mgdl, rep = parse_cgm_export(path.read_text(), provider, zone, None, fmt)
        except ValueError as exc:
            report.cgm_files[path.name] = {"error": str(exc)}
            continue
        report.cgm_files[path.name] = {k: v for k, v in rep.items() if k != "rejected"} | {
            "rejected": len(rep["rejected"])
        }
        if sid in glucose:  # two sensors in sequence for one person: concatenate, keep order
            t0, v0 = glucose[sid]
            both = sorted(zip(list(t0) + times, list(v0) + list(mgdl), strict=True))
            glucose[sid] = ([t for t, _ in both], np.array([v for _, v in both]))
        else:
            glucose[sid] = (times, mgdl)
    is_synth = synthetic if synthetic is not None else (root / "SYNTHETIC").exists()
    cohort = cohort_from_records(glucose, meals, subjects, synthetic=is_synth)
    report.participants = len(cohort.glucose)
    return cohort, report.as_dict()
