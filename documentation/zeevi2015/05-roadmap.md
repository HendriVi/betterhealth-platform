# From reconstruction to a validated BetterHealth predictor — roadmap

This is a proposal, not a validated result. Each stage has a pass/fail gate decided before data
are collected.

## Why the current data cannot finish the job

1. **Size.** Zeevi trained on 800 people and ~16,000 meals; the largest public linked cohort here
   has 45 people and 1,221 meals. Gradient boosting with a 60-meal minimum leaf can only make
   about 20 leaves at this size.
2. **Licence.** That cohort (CGMacros) is non-commercial. The commercially usable cohorts (Duke,
   BUT) have 76 people, no bloodwork and no microbiome.
3. **Transfer.** No model transferred across cohorts (results §5; also the prior audit). A
   population model must be trained on the population, sensor and logging app it will serve.

So the scientifically defensible path is **BetterHealth's own consented, protocol-driven cohort**,
using the existing backend's capture, timing-provenance and research-export features.

## Stage 1 — Data-collection protocol (build on what exists)
- Reuse `calibration-protocol-v1` `recommended` preset: 14 days, 3 repeated low-fat reference
  meals, 25 g and 75 g carbohydrate contrasts, mixed meal, 7 logging days, server-receipt or
  staff-observed meal starts (`meal-timing-v1`).
- Add the Zeevi inputs that are cheap and were predictive or plausibly so: HbA1c, lipid panel,
  fasting glucose and insulin (bloodwork was the strongest person-level group in both audits),
  age, sex, BMI, waist; sleep and exercise times from a wearable; meal weight and sodium where the
  food database has them.
- **Do not collect stool microbiome for prediction** until a stage-3 test shows value: neither this
  reconstruction nor the HPP successor work found a split-by-person benefit, and it is the most
  expensive input.
- One CGM model per cohort; record sensor model and sampling interval with every response.

**Gate 1:** ≥ 85% of reference meals scorable; repeated-reference ICC ≥ 0.6 (the measured
reliability ceiling; Zeevi R = 0.71–0.77, CGMacros identical-macro ICC 0.76).

## Stage 2 — Development cohort
- Target ≥ 150 people for a first model (≈ 4,000 scored meals), ≥ 300 for a model comparable to
  HPP-scale learning curves. Pre-register the analysis.
- Train with `scripts/zeevi_reconstruct.py` adapted to a BetterHealth `Cohort` loader; LOPO for
  development.
- Compare against carbohydrate-only and population mean; report MAE, R, calibration, within-person
  ranking with participant-bootstrap CIs.

**Gate 2:** LOPO R ≥ 0.5 *and* MAE CI excludes the carbohydrate-only model *and* within-person pair
concordance ≥ 0.70.

## Stage 3 — Independent validation and ablation
- New cohort (≥ 100 people) recruited after the model is frozen, as Zeevi did.
- Ablate each input group (bloodwork, CGM state, wearables, optional microbiome sub-study).

**Gate 3:** external R within 0.1 of development; calibration slope 0.8–1.2.

## Stage 4 — Individual adaptation
- Prospective test of the empirical-Bayes offset vs the population model (pre-specified in
  `documentation/prospective-validation-protocol.md`; endpoint exists:
  `/precision/patients/{id}/prospective-evaluation`).

**Gate 4:** paired MAE improvement CI excludes 0 at the planned number of calibration meals.

## Stage 5 — Diet-level outcome trial
- Randomised: planner mode A (conventional) vs mode C (prediction-ordered) under identical hard
  nutritional constraints. Primary outcome: time-in-range or mean PPGR over 2 weeks; secondary:
  adherence, nutrient adequacy, weight. Only then any claim of benefit.
- Requires ethics approval and, depending on claims and market, medical-device assessment
  (see `documentation/security-and-regulatory-readiness.md`).

## Brain-health extension (later, separate)
HRV, sleep, inflammatory markers, cognition, mood, qEEG and others are **separate outcomes**. The
glucose predictor says nothing about them. Each needs its own measurement definition, dataset,
validation and pre-registered hypothesis. The prior NHANES PHQ-9 analysis was null (MAE 2.553 vs
2.556 baseline), which is a reminder that metabolic features do not automatically predict mood.
