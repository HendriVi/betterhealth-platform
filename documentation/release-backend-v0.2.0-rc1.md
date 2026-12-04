# Release candidate `backend-v0.2.0-rc1`: metabolic-intelligence backend (frozen)

**Date:** 2026-12-03. **Branch:** `claude/dreamy-galileo-xmbam9`. **Package version:** `0.2.0rc1`.

**Status:** this is a research and pilot-preparation backend. It is **not clinically validated, not production-ready and not regulatory-approved.** Clinical activation is disabled (`clinical_activation: false`). See `documentation/backend-readiness-assessment.md`.

## Contents

| Area | Key items | Details |
|---|---|---|
| Measured responses and quality | `iauc-v1` convention (unchanged), harmonised convention, quality-v1 (default) and quality-v2 (opt-in) | results §5, §13 |
| Individual learning (experimental) | `individual-only-v1` learners; research consent and a clinical/research role required | results §4, §14 |
| Calibration | `default` and `recommended` 14-day presets; calibration progress; evidence classes | results §6, §14–16 |
| Meal timing | Start-of-meal confirmations with server receipt time; supervised starts; offline queue; corrections; `meal-timing-v1` | reproduction §6 |
| Planning | Modes A/B/C; mode B uses reliable observed responses only; mode C is a non-approvable research draft | results §16 |
| Prospective study | Study periods; pseudonymised export separating calibration and evaluation meals; per-participant SAP evaluation | protocol draft v0.2 |
| Provenance | `scripts/verify_provenance.py` (status: verified) | data-rights document |

**Database:** Alembic head `067a70208bee`. The migrations since Phase 4 create tables only. **API:** 166 paths, additive relative to Phase 4.

## Verification at the release

- ruff, format and mypy: clean (159 source files).
- pytest, SQLite: 129 passed, 2 skipped.
- pytest, PostgreSQL 16: 130 passed, 1 skipped.
- The full 14-day calibration plus evaluation days, run through the API: `backend/tests/test_calibration_walkthrough.py`.
- HTTP acceptance against the rebuilt container on the preserved development database: 56/56.
- Security:
  - pip-audit: no known vulnerabilities, after `cryptography` was upgraded from 47.0.0 to 50.0.2 for 7 advisories;
  - bandit: 0 high, 0 medium, 3 low findings;
  - source secret scan: clean.

  No penetration test was performed.
- Provenance:
  - Duke: 34 downloaded files verified.
  - BUT: 133 verified.
  - Hall: 4 verified.
  - CGMacros: 4 verified (research-only).
  - The prior's checksum, source licences and exclusions are verified.
  - The Swiss workbook checksum matches.

## Negative findings carried forward

Results §8, ledger items 1–15, unchanged. They include:
- no transferable population model;
- no benefit from timestamp filtering;
- poor within-person reproducibility of standardized meals;
- one-replicate rankings no better than population rankings;
- no prospective evidence for any threshold.

## Known gaps

- Meal photos are not stored. Their metadata is device-supplied and therefore not verified.
- No questionnaire scheduling.
- No commercial CGM integration beyond CSV import and the Nightscout adapter.
- The full Compose stack (Redis, object storage, frontend) was not re-verified.
- The Phase 5 implementation was not available for an integration test (`documentation/phase5-integration-guide.md`).

## Backup

`bash scripts/make_release_backup.sh backend-v0.2.0-rc1 release` builds `release/betterhealth-backend-backend-v0.2.0-rc1.tar.gz`. It contains:
- the source bundle and archive;
- the development database dump (synthetic only);
- the commercially licensed raw datasets;
- the model artifacts and the provenance report;
- `RESTORE.md` and `SHA256SUMS`.

CGMacros and the Swiss FSVO workbook are excluded by licence or policy; `RESTORE.md` says how to obtain them.
