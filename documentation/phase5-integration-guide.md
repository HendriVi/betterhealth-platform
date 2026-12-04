# Integration guide: metabolic-intelligence backend with Phase 5

**Release candidate:** `backend-v0.2.0-rc2` (branch `claude/dreamy-galileo-xmbam9`). It supersedes `backend-v0.2.0-rc1` (commit `c68e5bf`, kept unchanged); the API, the schema and the scientific content are identical. rc2 is maintenance only: the backup fix, generated development credentials and the removed demo-account files (`documentation/release-backend-v0.2.0-rc2.md`).
**Integrate from the rc2 tag.**
**Baseline:** the Phase 4 source archive imported in commit `80cf859` (`BASELINE.md`). Its original Git history, reported as Phase 4 commit `04e31db`, was not recovered.

**The Phase 5 implementation is not in this repository.** This repository's `main` holds only the public website, and no other branch contains Phase 5. This guide therefore describes exactly what this backend changed relative to the Phase 4 baseline, and gives a merge procedure. It does not record an attempted merge, and conflicts with Phase 5 cannot be listed from here. Repeat the checks in §5 once both trees are side by side.

## 1. Scope of changes since the Phase 4 baseline

- **Frontend:** a single change, in `frontend/src/Auth.tsx`. Its demonstration buttons read `VITE_DEV_DEMO_PASSWORD` at build time instead of a hardcoded password; there is no other frontend change since `80cf859`. If Phase 5 rewrote `Auth.tsx`, keep its version but never reintroduce a literal password.
- **API:** additive only.
  - Paths grew from 136 to 166; no Phase 4 path or method was removed.
  - Existing response bodies are unchanged except `GET /api/v1/export` (see §2.3).
- **Database:** two new Alembic revisions, which **only create new tables**. No Phase 4 table or column is altered or dropped.
- **New code** (no Phase 4 equivalent):
  - `backend/app/precision/` — routes, study routes, models, schemas, service, memory, individual, progress, evidence, timing;
  - `backend/app/glucose/quality.py`;
  - `ml/individual/`;
  - research scripts under `scripts/`.

## 2. Shared files modified (the likely conflict points)

| File | Change | Merge rule |
|---|---|---|
| `backend/app/main.py` | Two `include_router` lines (`precision_router`, `study_router`, both with prefix `/api/v1`) and their imports | Keep both sides' routers. Check that Phase 5 does not register another router with prefix `/api/v1/precision` |
| `backend/migrations/env.py` | `from app.precision import models as precision_models` so autogenerate sees the new tables | Keep, alongside any Phase 5 model imports |
| `backend/app/api/routes.py` (`export`) | `prospective_meal_analyses` and `individual_calibrations` added to the list of experimental records withheld from clinical exports | Keep. If Phase 5 rewrote the export, re-apply the withholding: experimental outputs must never appear in clinical exports |
| `backend/app/glucose/processing.py` | Additive: `responses-v2` engine, named conventions (`CONVENTIONS`), harmonised and Zeevi-style conventions. The v1 functions and `CONVENTION` are byte-compatible | If Phase 5 changed v1 response maths, stop and reconcile: `iauc-v1-premeal15min-positive-linear-maxgap15` must remain byte-compatible |
| `backend/app/product/evidence-ledger.json` | Weizmann-review access statuses and records W1–W3 | Union of records; keep the honest access statuses |
| `pyproject.toml`, `uv.lock` | `cryptography` raised to `>=50,<51` (security advisories in 47.x); version `0.2.0rc2` | Take the higher `cryptography`; regenerate `uv.lock` with `uv lock` after merging, never by hand |
| `documentation/openapi.json`, `documentation/database-erd.md` | Regenerated | Never merge by hand: regenerate with `uv run python scripts/generate_artifacts.py` after the code merge |
| `.github/workflows/ci.yml` (`platform/`) | The frontend job generates a masked throwaway password into `BETTERHEALTH_DEV_PASSWORD` and `VITE_DEV_DEMO_PASSWORD` before building and seeding | Keep the step if Phase 5 keeps the browser job |
| `scripts/seed_synthetic.py`, `phase3_seed_frontend.py`, `phase4_seed.py`, `phase3_compose_smoke.py`, `.gitignore` | Development password from `scripts/dev_credentials.py`; local manifests in the git-ignored `.local/` | Keep. Never commit a password or a manifest containing one |
| `documentation/phase3-demo-accounts.json`, `documentation/phase4-demo-accounts.json` | Deleted (they contained the development password) | If Phase 5 still has them, delete them in the merge |
| `backend/tests/conftest.py` and four test modules | Synthetic test password generated per run (`backend/tests/synthetic_credentials.py`) | Phase 5 tests that use the old literal can import `TEST_PASSWORD` instead |

### 2.1 Behaviour changes that Phase 5 clients may notice

- **Plan mode B** now admits only `observed_reliable` measured responses (≥ 2 repeats, CV ≤ 35%). Before, any whole-recipe response measured at least twice was admitted. `include_variable_observed_responses: true` restores the old behaviour.
- **Plan mode C** falls back to reliable measured responses where the experimental model abstains. It remains a non-approvable `research_draft`.
- **New fields only** (nothing removed or renamed):
  - `evidence_class` and `evidence_classes_present` in prospective-meal results;
  - `evidence_class`, `response_evidence_by_recipe`, `evidence_classes` and `observed_evidence_admitted` in plans;
  - `timing` per meal in `/response-quality`;
  - `response_shape` in quality-v1 output.

### 2.2 Settings

No new application settings. Two development-only variables exist for tooling and are never read by the backend:
- `BETTERHEALTH_DEV_PASSWORD` (seed scripts, E2E);
- `VITE_DEV_DEMO_PASSWORD` (frontend build, demo buttons).

Without them a password is generated once per machine into `.local/dev-credentials.json`. Delete that file to rotate; then re-seed, or run the E2E bootstrap SQL, which upserts the admin. The fixed passwords of earlier releases are retired: they remain in public Git history, so never use them. The research export derives pseudonyms from `SECRET_KEY`: rotating the secret changes the pseudonyms of later exports, so record which key version produced each export. `clinical_activation` remains `false`, and enabling it still requires `CLINICAL_REVIEW_REFERENCE`.

### 2.3 `GET /api/v1/export`

It is unchanged, except that the two new experimental tables are withheld, like the existing experimental tables.

## 3. Database migrations

**Chain at this release** (linear, single head):

```
418d138b7693 initial schema
 └ e89bec91afb3 privacy tombstone
   └ 47cef0b75db4 food allergen review
     └ e75c1959152f phase2 research engine
       └ ae82089d9e05 research run patient isolation
         └ 6b447b6b2503 phase3 adaptive brain health
           └ 4d51677394e1 phase4 product workflows        <- Phase 4 baseline head
             └ 436d45658528 precision nutrition workflow  (this backend)
               └ 067a70208bee meal start confirmations and study periods (this backend)
```

**Tables created by this backend:**

| Revision | Tables |
|---|---|
| `436d45658528` | `meal_challenge_protocols`, `meal_challenges`, `meal_response_records`, `prospective_meal_analyses`, `individual_calibrations`, `recipe_profiles` |
| `067a70208bee` | `meal_start_confirmations`, `study_periods` |

Foreign keys point only to Phase 4 tables (`organizations`, `users`, `patients`, `meals`, `recipes`, `care_episodes`) and to each other.

### 3.1 Expected conflict: two heads

If Phase 5 also branches from `4d51677394e1`, Alembic will report two heads after the code merge. Resolve as follows; **never edit or renumber an applied revision**:

1. `uv run alembic heads` should list `067a70208bee` and the Phase 5 head.
2. Check for table-name collisions: `grep -ho 'create_table("[a-z_]*"' backend/migrations/versions/*.py | sort | uniq -d`. Any duplicate must be resolved by design, not by dropping data. In particular, if Phase 5 created its own `study_periods`, `meal_start_confirmations` or meal-challenge tables, decide which model is kept and write a data migration.
3. `uv run alembic merge -m "merge phase5 and metabolic intelligence" <phase5_head> 067a70208bee`. The merge revision has no operations.
4. `uv run alembic upgrade head`, then `uv run alembic check` (must report no new operations).
5. Round trip on a disposable database: `alembic downgrade -1 && alembic upgrade head`.
6. For a database that already ran one branch (for example the preserved development volume at `067a70208bee`), `upgrade head` applies only the other branch's revisions.

## 4. Rules the merged system must keep

These are enforced by tests in `backend/tests/test_precision*.py`, `test_individual_units.py` and `test_calibration_walkthrough.py`. Keep those tests passing after the merge.

- **Experimental outputs:**
  - require research consent plus a clinical or research role;
  - are never shown to patients;
  - are withheld from clinical exports.
- **Mode C plans** are `research_draft` and cannot be approved.
- **Allergen review** comes before automatic planning. Ketogenic plans need explicit authorisation, and medication acknowledgements are required.
- **Prospective meal comparison** never records a meal and gives no score or ranking.
- **Population priors:**
  - none is installed automatically;
  - non-commercial priors are refused in staging and production;
  - CGMacros-derived artifacts are research-only.
- **Meal times** are never shifted automatically. Only server receipt times and staff-observed starts count as verified (`meal-timing-v1`).
- **The research export** contains no predictions, names or absolute dates, and only research-consenting participants.

## 5. Merge checklist

1. Merge the code; resolve §2 files by the rules above.
2. Resolve migrations (§3.1).
3. Regenerate artifacts: `uv run python scripts/generate_artifacts.py`.
4. Run the static checks: `uv run ruff check backend ml scripts`, `uv run ruff format --check backend ml scripts`, `uv run mypy backend/app ml scripts`, `uv run python scripts/scan_source_secrets.py`.
5. Run the tests: `uv run pytest -q` (SQLite), then the same with `TEST_DATABASE_URL` set to a PostgreSQL database whose name contains `test`.
6. Run the HTTP acceptance check against the backend-only stack: run the bootstrap SQL first (it sets the synthetic admin to the generated password), then `scripts/weizmann_e2e.py`. It gave 56/56 at this release.
7. Diff the OpenAPI document against this release (`documentation/openapi.json` at tag `backend-v0.2.0-rc2`; only `info.version` differs from rc1). No path or method of either side may disappear.
8. Run `uv run python scripts/verify_provenance.py`; it must report `verified`.
9. Do **not** enable `clinical_activation` as part of the merge (`documentation/backend-readiness-assessment.md` §5).
10. Scan for credentials: `git grep -nE 'Synthetic(LocalOnly|E2EPass|TestPass)'` must find nothing in the merged tree outside historical reports.

## 6. Private backup and restore

`bash scripts/make_release_backup.sh backend-v0.2.0-rc2 release` (from `platform/`, with the backend-only stack running) writes `release/betterhealth-backend-backend-v0.2.0-rc2.tar.gz` and its `.sha256`. It is **private**: it contains the development database dump (synthetic accounts, hashed passwords) and raw datasets. Do not publish it. CGMacros and the Swiss workbook are excluded; `RESTORE.md` inside says how to obtain them.

The rc2 backup was restored as follows, and these checks can be repeated:

1. `sha256sum -c SHA256SUMS` inside the unpacked archive.
2. `git clone source/repository.bundle` and check out `backend-v0.2.0-rc2`; the rc1 tag is in the bundle too.
3. The source archive has the full `platform/` tree and matches the tag's tree.
4. The plain SQL dump restored into an empty PostgreSQL 16 database, and the custom dump with `pg_restore` into a scratch database in the PostgreSQL 17 container. Both report Alembic `067a70208bee` and the same row counts as the source database.
5. `scripts/verify_provenance.py` and `pytest` were run from the restored tree with the datasets from the backup.

`.local/` (generated credentials) is never part of a backup. After restoring the database elsewhere, run the E2E bootstrap SQL, or re-seed, to set the synthetic accounts to that machine's generated password.
