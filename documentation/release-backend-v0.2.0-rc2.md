# Release candidate `backend-v0.2.0-rc2`: maintenance release of the metabolic-intelligence backend

**Date:** 2026-12-04. **Branch:** `claude/dreamy-galileo-xmbam9`. **Package version:** `0.2.0rc2`.
**Previous candidate:** `backend-v0.2.0-rc1` (commit `c68e5bf`), kept unchanged. Its notes, `documentation/release-backend-v0.2.0-rc1.md`, still describe the functionality.

**Status:** this is a research and pilot-preparation backend. It is **not clinically validated, not production-ready and not regulatory-approved.** Clinical activation is disabled (`clinical_activation: false`). See `documentation/backend-readiness-assessment.md`.

## Changes since rc1

This release is maintenance only. It adds no algorithm, endpoint, migration or scientific result. The API paths, the database schema (Alembic head `067a70208bee`) and all findings are the same as rc1.

| Change | Details |
|---|---|
| Backup script defect fixed | `scripts/make_release_backup.sh` built an empty source archive in rc1, because `git archive TAG:platform` ran inside `platform/`. It now runs from the repository root, and it refuses an archive with 100 or fewer entries. The rc1 backup's git bundle was complete; only its plain source archive was empty. |
| Hardcoded demonstration credentials removed | The new helper `scripts/dev_credentials.py` takes the development password from `BETTERHEALTH_DEV_PASSWORD`. Otherwise it generates one with `secrets` on first use and stores it in the git-ignored `.local/dev-credentials.json` (mode 0600). See the next table for where it is used. |
| Committed demo-account manifests removed | `documentation/phase3-demo-accounts.json` and `documentation/phase4-demo-accounts.json` were deleted. The seed scripts now write the local manifests to `.local/`. The committed `documentation/synthetic-manifest.json` no longer contains a password. |
| Version | `0.2.0rc2` in `pyproject.toml`, `uv.lock`, the FastAPI application and `openapi.json`. |

Where the generated development password is used:

| Component | How |
|---|---|
| `seed_synthetic.py`, `phase3_seed_frontend.py`, `phase4_seed.py` | Use the helper |
| `weizmann_e2e.py` | Uses the helper. Its admin bootstrap is now an upsert, so it rotates an existing synthetic admin to the current password |
| Frontend demonstration buttons | Read `VITE_DEV_DEMO_PASSWORD` at build time. Without it they show a "not configured" message, and production builds embed no password. This is the only frontend change, made because the credentials request required it. |
| Backend tests | Use a password generated per test run (`backend/tests/synthetic_credentials.py`) |
| CI | Generates a masked, throwaway password for the browser job |

**The retired passwords remain in the public Git history and in rc1.** They protected only synthetic local accounts. They no longer work on the preserved development database: all 37 synthetic accounts there were rotated to the generated password, and a login with either retired password returns 401. Never use them anywhere.

## Verification at the release

- **Static checks:** ruff, format and mypy are clean (160 source files). The source secret scan is clean.
- **pytest:**
  - SQLite: 129 passed, 2 skipped.
  - PostgreSQL 16: 130 passed, 1 skipped.
- **Frontend:** build, unit tests (4/4) and Playwright browser tests (3/3), run against a freshly seeded demo database with a generated password.
- **HTTP acceptance:** 56/56. This ran against the rebuilt backend container on the preserved development database (PostgreSQL 17.6), after the admin password rotation.
- **Security:**
  - pip-audit: no known vulnerabilities;
  - bandit: 0 high, 0 medium, 3 low findings.

  No penetration test was performed.
- **Provenance:** `scripts/verify_provenance.py` reports `verified`. Details are in the next section.
- **Backup:** the procedure is in `documentation/phase5-integration-guide.md` §6. The backup is built from this tag, so its checksum and restore results cannot be stated inside the tag. They are recorded in `STATUS.md` on the branch after the tag.

## Licensing and provenance (verified 2026-12-04)

| Dataset or artifact | Licence | Commercial use | Files verified against checksums | In the backup |
|---|---|---|---|---|
| Duke | ODC-By 1.0 | yes | 34 | yes |
| BUT | CC BY 4.0 | yes | 133 | yes |
| Hall 2018 | CC BY 4.0 | yes | 4 | yes |
| CGMacros | CC BY-NC-SA 4.0 | **no (research-only)** | 4 | no |
| Swiss FSVO V7.1 workbook | free use with acknowledgement | yes | checksum matches | no (project policy) |

Notes on the table:
- **CGMacros:** there is no local `LICENSE.txt`; the licence is recorded in the registry.
- **Population prior** (`population-prior-duke-but-v1`):
  - its artifact checksum matches the recorded value;
  - its sources are Duke and BUT only, and CGMacros and Shanghai are recorded as excluded;
  - it is marked research-only, with `clinical_use: false`, and it is not installed.
- **Phase-2 registered models:** they are absent from this environment and not deployed (`clinical_release: false`). They were not reconstructed.

This checks recorded licences and checksums. It is not legal advice.

## Negative findings carried forward

Results §8, ledger items 1–15, are unchanged.

## Known gaps

The gaps listed in rc1 remain. In addition:
- the old passwords cannot be removed from published history without rewriting it, and history was not rewritten;
- the Git tags cannot be pushed from this environment (GitHub refuses tag creation here). The tags exist locally and in the backup's git bundle.
