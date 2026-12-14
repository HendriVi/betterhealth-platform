# Notes for future sessions

## Commands

- **Repository:** this is the canonical integrated BetterHealth application (backend, patient
  app, clinician dashboard, metabolic-intelligence and glucose-response research code).
  `betterhealth-website/platform/` is a superseded snapshot; port nothing back to it.
- **Working directory:** repository root, with `export UV_SYSTEM_CERTS=1` and
  `PYTHONPATH=backend:.`. Install all extras for the full suite: `uv sync --all-extras`
  (`ml`, `research`, `neuro`).
- **Tests:** `uv run pytest -q`. For PostgreSQL, set `TEST_DATABASE_URL`; the database name must
  contain `test`. Never run two suites against the same database at once.
- **Checks:** `uv run ruff check .`, `uv run ruff format --check .`,
  `uv run mypy backend/app ml scripts`, `uv run python scripts/scan_source_secrets.py`.
- **Frontend:** in `frontend/`: `npm ci`, `npm run build && npm test` (prettier must be clean).
  Browser journeys: `npm run test:e2e` against the synthetic API (see `.github/workflows/ci.yml`).
- **Artifacts:** after changing the API or models, run
  `uv run python scripts/generate_artifacts.py` to regenerate OpenAPI and the ERD.
- **Migrations:** `uv run alembic upgrade head`; `uv run alembic check` must report no changes.
- **Full workflow:** see `documentation/weizmann-extension-reproduction.md` (section 7 covers the
  metabolic-intelligence scripts).

## Rules carried by this codebase

- **Datasets**
  - Never link people across datasets.
  - CGMacros outputs are research-only (CC BY-NC-SA 4.0).
- **Experimental outputs**
  - Require research consent plus a clinical or research role.
  - Never reach patients.
  - Are withheld from clinical exports.
- **Planning**
  - Allergen status must be reviewed before automatic planning.
  - Ketogenic plans need explicit authorization.
  - Mode C plans are `research_draft` and cannot be approved.
- **Prospective meal comparison**
  - Never records meals.
  - Gives no numeric meal score and no ranking.
- **Metabolic-psychiatry view:** exploratory only; no composite scores and no decisions.
- **Response convention:** keep `iauc-v1-premeal15min-positive-linear-maxgap15` byte-compatible;
  add new conventions alongside it.
- **Reporting**
  - Report failed hypotheses.
  - Do not claim clinical efficacy or production readiness.
- **Population priors:** never install one automatically. In staging/production, priors with an
  NC licence or non-commercial sources are refused. `population-prior-duke-but-v1` is research-only.
- **Glucose-response prototype** (`documentation/zeevi2015/06-prototype.md`): an experimental
  research milestone. Bundles under `artifacts/precision/zeevi-prototype*` are never committed
  (public repo, CGMacros-derived or customer data) and never installed automatically; refused in
  staging/production when they include non-commercial sources, synthetic data or unverified
  dataset rights. The default bundle is Duke + BUT (rights verification pending); CGMacros only
  with `--non-commercial-research`. Its endpoint and mode-C ranking are experimental outputs,
  shown only in the clinician view. Predictions abstain outside the training range; pooled
  residual ranges must always carry `range_qualification` and are never presented as validated
  individual uncertainty. Validation follows `documentation/glucose-response-validation-protocol.md`
  (`ml/validation/glucose_response_sap.py`); report ranking and absolute accuracy separately.
- **Patient interface is calorie-free:** energy (kcal) is recorded, planned and shown to
  clinicians, never in patient views. Caffeine is recorded as context, not modelled.
- **Individual-only learning:** uses only the patient's own measured responses; must abstain rather
  than extrapolate; outputs follow the experimental-output rules above.
- **Data quality:** timestamp confidence is descriptive; never shift meal times automatically.
  Low-confidence meals stay in learning by default (filtering did not help; see results §5).
  quality-v1 is the default; quality-v2 is opt-in on `/response-quality` only (results §13).
- **Evidence classes** (`app/precision/evidence.py`): label every response statement. Mode B
  plans use only `observed_reliable` unless explicitly widened; never present an estimate or
  prediction as observed.
- **Meal timing:** only server receipt times and staff-observed starts are verified
  (`meal-timing-v1`); client, device and photo times are self-reported. Never shift meal times.
- **Research export:** pseudonymised, research consent only, no predictions.
- **Credentials:** never commit a password. Synthetic accounts use the generated development
  password from `scripts/dev_credentials.py` (git-ignored `.local/`); tests use
  `backend/tests/synthetic_credentials.py`.
- **Release:** `backend-v0.2.0-rc2` (maintenance over rc1, which is kept); integration rules in
  `documentation/phase5-integration-guide.md`.
- **Clinical activation** stays disabled until the prospective study and approvals
  (`documentation/backend-readiness-assessment.md` §5).
- **Data:** do not delete data volumes, `research/raw/` or model artifacts without authorization.

## Current state

See `IMPLEMENTATION.md`, `README.md` and `documentation/verification.md`.
