"""Verify licence status and provenance of datasets and model artifacts (read-only).

Checks, for every dataset and artifact the backend may use commercially:
  * licence registry entry and commercial-use flag (`ml/research/cohort_series.LICENSES`);
  * every downloaded raw file against its recorded SHA-256 checksum (the checksum lists are
    the publishers' full lists; files never downloaded are reported, not failed), and the
    presence of a licence file;
  * the committed population prior: file checksum, licences of every source, CGMacros and
    Shanghai excluded, source checksum files unchanged, research-only flags;
  * the Swiss FSVO workbook against the checksum recorded at import (not redistributed);
  * registered phase-2 artifacts (present or absent in this environment).

Writes research/metabolic-intelligence/reports/provenance-verification.json and exits 1 on any
failure. It checks recorded facts; it is not legal advice.

Usage: PYTHONPATH=backend:. uv run python scripts/verify_provenance.py
"""

from __future__ import annotations

import hashlib
import json
import sys
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from ml.research.cohort_series import LICENSES

ROOT = Path(__file__).resolve().parents[1]
RAW = ROOT / "research" / "raw"
PRIOR = ROOT / "research/metabolic-intelligence/artifacts/population-prior-duke-but-v1.json"
OUT = ROOT / "research/metabolic-intelligence/reports/provenance-verification.json"
SWISS_SHA256 = "323bae2eecd639d2c3b3bf3797d30b1426ccb0253fb62810f522778b38089196"
RAW_DIRS = {"duke": "duke", "but": "but", "hall": "hall2018", "cgmacros": "cgmacros"}


def sha256(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def check_sums(folder: Path) -> dict[str, Any]:
    sums = folder / "SHA256SUMS.txt"
    if not sums.exists():
        return {"status": "absent", "detail": "no SHA256SUMS.txt"}
    listed = mismatched = missing = 0
    for line in sums.read_text().splitlines():
        if not line.strip():
            continue
        digest, name = line.split(maxsplit=1)
        listed += 1
        path = folder / name.strip().lstrip("*")
        if not path.exists():
            missing += 1
        elif sha256(path) != digest:
            mismatched += 1
    ok = listed > missing and not mismatched
    return {
        "status": "verified" if ok else "failed",
        "files_listed": listed,
        "files_verified": listed - missing - mismatched,
        "listed_not_downloaded": missing,
        "mismatched": mismatched,
        "checksums_file_sha256": sha256(sums),
    }


def datasets() -> dict[str, Any]:
    out = {}
    for key, entry in LICENSES.items():
        folder = RAW / RAW_DIRS[key]
        present = folder.exists()
        out[key] = {
            "license": entry["license"],
            "commercial_use": entry["commercial_use"],
            "commercial_artifacts_allowed": entry["commercial_use"]
            and "-NC" not in str(entry["license"]),
            "raw_present": present,
            "license_file": (folder / "LICENSE.txt").exists() if present else None,
            "checksums": check_sums(folder) if present else {"status": "absent"},
            "redistribution_in_backup": entry["commercial_use"],
        }
    return out


def prior(dataset_report: dict[str, Any]) -> dict[str, Any]:
    recorded = (PRIOR.parent / (PRIOR.name + ".sha256")).read_text().split()[0]
    actual = sha256(PRIOR)
    manifest = json.loads(PRIOR.read_text())["manifest"]
    sources = manifest["source_datasets"]
    problems = []
    if actual != recorded:
        problems.append("artifact checksum differs from the recorded .sha256")
    for s in sources:
        reg = LICENSES.get(s["key"])
        if reg is None or not reg["commercial_use"] or not s.get("commercial_use"):
            problems.append(f"source {s['key']} is not registered as commercially usable")
        elif reg["license"] != s["license"]:
            problems.append(f"source {s['key']} licence differs from the registry")
        current = dataset_report.get(s["key"], {}).get("checksums", {})
        if current.get("checksums_file_sha256") not in (None, s.get("checksums_file_sha256")):
            problems.append(f"source {s['key']} checksum file changed since the artifact was built")
    keys = {s["key"] for s in sources}
    if keys & {"cgmacros", "shanghai"}:
        problems.append("a non-commercial or unlicensed dataset is among the sources")
    excluded = {e["key"] for e in manifest.get("excluded_datasets", [])}
    if not {"cgmacros", "shanghai"} <= excluded:
        problems.append("CGMacros/Shanghai exclusion not recorded")
    if manifest.get("clinical_use") is not False or manifest.get("allowed_uses") != ["research"]:
        problems.append("artifact is not marked research-only")
    return {
        "artifact": manifest["artifact"],
        "sha256": actual,
        "recorded_sha256": recorded,
        "license": manifest["dataset_license"],
        "sources": sorted(keys),
        "excluded": sorted(excluded),
        "allowed_uses": manifest.get("allowed_uses"),
        "clinical_use": manifest.get("clinical_use"),
        "installed": False,
        "status": "verified" if not problems else "failed",
        "problems": problems,
    }


def swiss() -> dict[str, Any]:
    path = RAW / "swiss" / "Swiss_food_composition_database.xlsx"
    present = path.exists()
    actual = sha256(path) if present else None
    return {
        "dataset": "Swiss Food Composition Database V7.1 (FSVO)",
        "terms": "Free commercial and scientific use subject to acknowledgment (THIRD_PARTY.md)",
        "attribution": "Swiss Food Composition Database, Federal Food Safety and Veterinary "
        "Office FSVO",
        "present": present,
        "sha256": actual,
        "status": "verified" if actual == SWISS_SHA256 else ("absent" if not present else "failed"),
        "redistribution_in_backup": False,
        "note": "Project policy: the workbook is not redistributed; re-download from "
        "naehrwertdaten.ch and verify the checksum.",
    }


def registered_artifacts() -> dict[str, Any]:
    manifest = json.loads((ROOT / "research/registry/training-manifest.json").read_text())
    out = {}
    for name, entry in manifest.get("artifacts", {}).items():
        hits = [p for p in ROOT.glob(f"**/{name}") if ".venv" not in p.parts]
        out[name] = {
            "recorded_sha256": entry["sha256"],
            "actual_sha256": sha256(hits[0]) if hits else None,
            "path": str(hits[0].relative_to(ROOT)) if hits else None,
            "present": bool(hits),
            "verified": bool(hits) and sha256(hits[0]) == entry["sha256"],
        }
    return {
        "manifest_version": manifest.get("version"),
        "clinical_release": manifest.get("clinical_release"),
        "artifacts": out,
        "note": "Phase-2 research models; registered but not deployed. Absent artifacts are "
        "reported, not reconstructed.",
    }


def main() -> int:
    ds = datasets()
    report: dict[str, Any] = {
        "generated_at": datetime.now(UTC).isoformat(),
        "datasets": ds,
        "population_prior": prior(ds),
        "swiss_food_composition": swiss(),
        "phase2_registered_artifacts": registered_artifacts(),
        "commercially_usable_datasets": sorted(k for k, v in ds.items() if v["commercial_use"]),
        "non_commercial_datasets": sorted(k for k, v in ds.items() if not v["commercial_use"]),
        "notice": "Verifies recorded licences and checksums; not legal advice. Commercial "
        "deployment needs legal review (documentation/metabolic-intelligence-data-rights.md).",
    }
    failures = [k for k, v in ds.items() if v["checksums"]["status"] == "failed"]
    if report["population_prior"]["status"] != "verified":
        failures.append("population_prior")
    if report["swiss_food_composition"]["status"] == "failed":
        failures.append("swiss_food_composition")
    failures.extend(
        "phase2_artifact:" + name
        for name, result in report["phase2_registered_artifacts"]["artifacts"].items()
        if result["present"] and not result["verified"]
    )
    report["status"] = "verified" if not failures else "failed"
    report["failures"] = failures
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(json.dumps(report, indent=2))
    print(report["status"], failures, "->", OUT.relative_to(ROOT))
    return 0 if not failures else 1


if __name__ == "__main__":
    sys.exit(main())
