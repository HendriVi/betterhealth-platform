"""Trusted local artifacts only. Never load a model supplied as an API upload."""

import hashlib
from pathlib import Path
from typing import Protocol

import joblib
import numpy as np
from app.glucose.processing import CONVENTION

from ml.feature_engineering.features import FEATURES, VERSION


class InferenceProvider(Protocol):
    def predict(self, version, features, mode, patient_age, synthetic_patient=False) -> dict: ...


class LocalArtifactProvider:
    def __init__(self, root, clinical_active=False):
        self.root = Path(root).resolve()
        self.clinical_active = clinical_active

    def predict(self, version, features, mode, patient_age, synthetic_patient=False):
        def abstain(reason):
            return {"status": "abstained", "estimate": None, "reason": reason}

        manifest = version.manifest
        if not version.artifact_path:
            return abstain("Missing model artifact")
        if (
            manifest.get("feature_version") != VERSION
            or manifest.get("target_convention") != CONVENTION
        ):
            return abstain("Incompatible feature or target convention")
        if (
            not manifest.get("dataset_license")
            or not manifest.get("allowed_uses")
            or not manifest.get("dataset_hash")
        ):
            return abstain("Dataset rights/provenance incomplete")
        limits = manifest.get("age_range", [])
        if len(limits) != 2 or patient_age is None or not limits[0] <= patient_age <= limits[1]:
            return abstain("Outside documented intended population")
        if mode == "clinical" and (
            not self.clinical_active
            or version.status != "approved"
            or not version.approved_by
            or manifest.get("synthetic", True)
            or not manifest.get("clinical_review_reference")
        ):
            return abstain("Clinical validation and approval gates are closed")
        if manifest.get("synthetic") and not synthetic_patient:
            return abstain("Synthetic artifacts cannot predict real-patient responses")
        path = (self.root / version.artifact_path).resolve()
        if not path.is_relative_to(self.root) or not path.is_file():
            return abstain("Artifact unavailable")
        if hashlib.sha256(path.read_bytes()).hexdigest() != manifest.get("artifact_sha256"):
            return abstain("Artifact integrity check failed")
        # Only an offline trusted curator can place/register hash-verified artifacts in this directory.
        artifact = joblib.load(path)
        if artifact.get("features") != FEATURES or artifact.get("feature_version") != VERSION:
            return abstain("Artifact feature contract mismatch")
        radius = artifact.get("radius")
        if radius is None or not np.isfinite(radius) or radius < 0:
            return abstain("Calibrated interval unavailable")
        estimate = float(
            artifact["model"].predict(np.asarray(features, dtype=float).reshape(1, -1))[0]
        )
        if not np.isfinite(estimate):
            return abstain("Nonfinite inference")
        return {
            "status": "predicted",
            "estimate": estimate,
            "interval": [estimate - radius, estimate + radius],
            "unit": "mmol/L*min",
            "model_version": version.version,
            "mode": mode,
            "synthetic": manifest.get("synthetic", False),
            "target_convention": CONVENTION,
            "limitations": "Intervals rely on calibration exchangeability; predictions and SHAP contributions are not causal mechanisms.",
        }
