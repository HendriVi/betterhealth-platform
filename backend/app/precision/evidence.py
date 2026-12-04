"""Evidence classes: how a response statement was obtained (observed, estimated, predicted).

Every response-related output names one of these classes so that a reader can tell a measured
fact from an inference. The classes are ordered from most to least direct evidence. Only
`observed_reliable` may drive ordinary (mode B) nutritional planning by default; experimental
predictions stay research-only.
"""

from __future__ import annotations

from typing import Any

from app.glucose.quality import reproducibility_assessment

EVIDENCE_VERSION = "evidence-classes-v1"
RELIABLE_MAX_CV_PERCENT = 35.0

OBSERVED_RELIABLE = "observed_reliable"
OBSERVED_VARIABLE = "observed_variable"
OBSERVED_SINGLE = "observed_single"
ESTIMATED = "estimated_from_own_comparable_meals"
EXPERIMENTAL = "experimental_prediction"
NONE = "no_individual_evidence"

OBSERVED = (OBSERVED_RELIABLE, OBSERVED_VARIABLE, OBSERVED_SINGLE)

DEFINITIONS: dict[str, dict[str, Any]] = {
    OBSERVED_RELIABLE: {
        "tier": "observed",
        "definition": "This patient's measured responses to the identical meal (same items, "
        f"portions and preparation): >= 2 scored repeats with CV <= {RELIABLE_MAX_CV_PERCENT:.0f}%.",
        "use": "May inform clinician-reviewed planning (mode B). Not a prediction.",
        "audience": "clinical",
    },
    OBSERVED_VARIABLE: {
        "tier": "observed",
        "definition": "Measured responses to the identical meal, >= 2 scored repeats, but CV "
        f"> {RELIABLE_MAX_CV_PERCENT:.0f}% (or undefined): the response is not reproducible.",
        "use": "Shown as a range. Excluded from planning unless explicitly included.",
        "audience": "clinical",
    },
    OBSERVED_SINGLE: {
        "tier": "observed",
        "definition": "One scored measurement of the identical meal.",
        "use": "Shown as a single observation. Not used for planning: one replicate did not "
        "rank meals better than population averages (results section 10).",
        "audience": "clinical",
    },
    ESTIMATED: {
        "tier": "estimated",
        "definition": "Descriptive summary of this patient's own related (not identical) "
        "meals. No statistical model; conditions differed and were not controlled.",
        "use": "Context only. Not used for planning.",
        "audience": "clinical",
    },
    EXPERIMENTAL: {
        "tier": "experimental",
        "definition": "Output of a fitted individual model for a meal that may never have been "
        "eaten. Benefits were shown only retrospectively on public datasets; not validated "
        "prospectively.",
        "use": "Research only: needs research consent and a clinical/research role; never shown "
        "to patients; plans using it are non-approvable research drafts.",
        "audience": "research",
    },
    NONE: {
        "tier": "none",
        "definition": "No measured response of this patient informs the statement.",
        "use": "Conventional nutritional guidance applies.",
        "audience": "clinical",
    },
}


def classify_observed(values) -> dict[str, Any]:
    """Evidence class and summary for measured responses to one identical meal."""
    vals = [float(v) for v in values if v is not None]
    if not vals:
        return {"evidence_class": NONE, "n": 0}
    if len(vals) == 1:
        return {"evidence_class": OBSERVED_SINGLE, "n": 1, "mean": vals[0]}
    group = reproducibility_assessment({"g": vals}, RELIABLE_MAX_CV_PERCENT)["groups"]["g"]
    reliable = group["status"] == "reproducible"
    return {
        "evidence_class": OBSERVED_RELIABLE if reliable else OBSERVED_VARIABLE,
        "n": group["n"],
        "mean": group["mean"],
        "cv_percent": group["cv_percent"],
        "range": [min(vals), max(vals)],
    }


def glossary(*classes: str) -> dict[str, Any]:
    keys = classes or tuple(DEFINITIONS)
    return {
        "version": EVIDENCE_VERSION,
        "classes": {k: DEFINITIONS[k] for k in keys if k in DEFINITIONS},
    }
