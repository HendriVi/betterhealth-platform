# External components and rights inventory

Inspected 2026-12-01. Exact resolved Python versions, metadata license declarations and dependencies: `documentation/dependency-inventory.json`; reproducibility: `uv.lock`. Source license snapshots/hashes and inspected repository metadata: `documentation/reference-inspection/`. Metadata is evidence, not a legal opinion; review licenses/notices and scan transitive dependencies for the actual release image. No real patient or noncommercial research dataset was imported.

| Reference | Code license observed | Use / restriction |
|---|---|---|
| fastapi/full-stack-fastapi-template | MIT | Settings/auth/Alembic/Compose patterns inspected and adapted to SQLAlchemy 2 / Python 3.12. Upstream MIT notice retained in reference-inspection/template_LICENSE. Full frontend/template was not vendored. |
| tcriess/dietry | MIT | README/license inspected for nutrition design; no source code copied. |
| PSI-TAMU/CGMacros | No repository license declared in metadata | Reference only; code permission unresolved. Dataset separately restricted below. |
| NilBrahim/Interpretable-Machine-Learning-for-Postprandial-Glucose-Prediction | No repository license declared | Inspected reference only; no code/data copied. |
| brinnaebent/glucose-prediction | No repository license declared | Inspected reference only; no code/data copied. |
| dmlc/xgboost | Apache-2.0 | Official xgboost-cpu Python distribution used for offline tests/training. |
| catboost/catboost | Apache-2.0 | Optional offline estimator. |
| shap/shap | MIT | Optional associative explanation helper, no causal claims. |
| google/or-tools | Apache-2.0 | CP-SAT nutritional constraints. |
| nightscout/cgm-remote-monitor | AGPL-3.0 | JSON format interoperability only; no Nightscout code linked/copied. Authorized exports only. |
| biobakery/MetaPhlAn | MIT | Output-format importer; sequencing software/database not bundled. |
| biobakery/humann | MIT in inspected LICENSE (metadata NOASSERTION) | Output-format interoperability only; software license text verified separately from metadata. Database rights need independent verification before deployment. |

Main libraries: FastAPI/Pydantic/SQLAlchemy/Alembic/pwdlib/PyJWT/pyotp/openpyxl use MIT-family permissive licenses; psycopg uses LGPL-3.0 with binary distribution obligations; NumPy/Pandas/SciPy/scikit-learn/statsmodels use BSD-family licenses; Celery and redis-py are BSD-family/MIT as recorded in installed metadata; OR-Tools/XGBoost/CatBoost/MLflow/boto3 are Apache-2.0; SHAP is MIT; cryptography has Apache/BSD licensing. Consult the complete installed inventory for exact upstream declarations, including optional and transitive libraries. No blanket assertion that every dependency is unrestricted is made.

Runtime images: Python (PSF plus Debian components), PostgreSQL (PostgreSQL license), Redis 8 (tri-license including AGPLv3; choose and comply with the applicable license), SeaweedFS (Apache-2.0), Caddy (Apache-2.0), uv (MIT/Apache-2.0), optional MLflow (Apache-2.0). Distribution/base-image packages have their own notices. Pin and scan actual image digests before production. An initial unavailable MinIO image was replaced; no MinIO binary or source is bundled.

## Data and scientific sources

- [CGMacros 1.0.0, PhysioNet](https://physionet.org/content/cgmacros/1.0.0/): page explicitly states **CC BY-NC-SA 4.0**. Public download is not commercial training permission. Not downloaded or incorporated. Obtain separate commercial authorization before use in commercially deployed models; investigate privacy, consent and representativeness independently.
- [Swiss Food Composition Database downloads](https://www.naehrwertdaten.ch/en/downloads/): inspected page states version 7.1, free commercial/scientific use **subject to acknowledgment**. Attribution: Swiss Food Composition Database, Federal Food Safety and Veterinary Office FSVO. Workbook downloaded only for format inspection/import verification; not bundled. Release-specific mapping is supplied. Unknown/trace nutrient values remain absent. Nutrient data do not establish allergen absence.
- [Cell 2015 personalized nutrition](https://doi.org/10.1016/j.cell.2015.11.001), [Diabetes Care dc21-0162](https://doi.org/10.2337/dc21-0162): publisher access was blocked during direct retrieval; do not claim a full-text review. They are scientific references, not executable weights or a public DayTwo algorithm.
- [Gut 2023](https://doi.org/10.1136/gutjnl-2022-329201), [Elinav nutrition research](https://www.weizmann.ac.il/immunology/elinav/research-topics/nutrition): retrieved as bounded background references. They do not validate this implementation or confer algorithm/data rights.
- PHQ-9, GAD-7, PSS and ISI: only scoring logic is implemented; item wording/validated translations are not redistributed. Applicable use/version/translation permissions need qualified review and are a production activation gate, particularly for PSS/ISI. Do not equate public descriptions with unrestricted licensing.
- Synthetic fixtures are fictional and generated locally with a fixed seed; their numerical profiles are not scientific findings. No model performance on them is clinical validation.

## Phase 2 research additions

- PyMC 5 / PyTensor: Apache-2.0/BSD-family upstream licenses; ArviZ: Apache-2.0; NetworkX: BSD-3-Clause; Numba/llvmlite: BSD-family; nbformat and xlrd: BSD-family. Exact resolved versions and dependency license declarations are regenerated in documentation/dependency-inventory.json. CPU NumPy/Numba versions are constrained for compatibility.
- SDV was investigated but not installed/incorporated: current community distribution uses the [Business Source License](https://github.com/sdv-dev/SDV/blob/main/LICENSE), not a blanket permissive commercial grant. Implemented synthesis uses NumPy/SciPy/scikit-learn empirical copulas instead. No unverified SDV commercial entitlement is assumed.
- [NHANES citation/public-domain policy](https://wwwn.cdc.gov/nchs/nhanes/NhanesCitation.aspx) and [NCHS Data User Agreement](https://www.cdc.gov/nchs/policy/data-user-agreement.html): public federal data may be reused, subject to statistical-use/confidentiality terms and attribution; no reidentification/contact/linking to outside individuals is permitted here.
- BUT CGM 1.0.0: CC BY 4.0, attribution required. Files checked against official SHA256SUMS. Source: https://physionet.org/content/but-cgm/1.0.0/ . Recording dates may be shifted; no actual UTC origin is claimed.
- Duke BIG IDEAs 1.1.3: Open Data Commons Attribution License (ODC-By); attribution required. Cite Cho, Kim, Bent and Dunn and the versioned PhysioNet dataset: https://physionet.org/content/big-ideas-glycemic-wearable/1.1.3/ . Models remain research-only.
- Shanghai v5: Figshare API confirms CC BY 4.0 and computed archive MD5. Attribution: Zhao, Zhu, Wang and Rao, doi:10.6084/m9.figshare.21600933.v5. Source: https://api.figshare.com/v2/articles/21600933 . Two unit-ambiguous recording files are excluded from metrics.
- CGMacros remains excluded from training under its noncommercial terms. HPP, UK Biobank, CATIE, CAMP, FGFP and Stanford PMH have application/agreement gates; no controlled records were accessed. Current official pages can change, so recheck terms before activation. Dataset-by-dataset conditions: research/registry/datasets.json.
- Primary-study factual estimates/DOIs are summarized in research/evidence/studies.json with null uncertainty where unreported. Article access and aggregate reporting are not licenses to individual trial data or psychiatric questionnaire wording. No full copyrighted articles/abstracts are redistributed. Potentially overlapping papers share cohort-family identifiers and cannot be auto-pooled as independent priors.

## Phase 3 additions and restrictions

- MNE-Python 1.13.2: BSD-3-Clause; optional `neuro` dependency, synthetic RawArray/feature checks and lazy EDF/SNIRF metadata parser. Acquisition-device validity and clinical norms are separate.
- NeuroKit2 0.2.13: MIT; locked optional dependency. Deterministic reference HRV calculations are implemented independently; no NeuroKit-derived clinical stress score is claimed.
- MNE-NIRS: upstream BSD-3-Clause investigated, not installed or bundled; raw fNIRS pipelines remain gated by geometry, calibration and protocol validation.
- BrainFlow: core MIT text plus specific restrictions on bundled SimpleBLE. GitHub license metadata returns NOASSERTION. Investigated only, not incorporated; review complete upstream notices and hardware/commercial contracts before use. Exact upstream license blob hashes/URLs are in research/phase3/audit/component-rights.json.
- nbclient/ipykernel and their dependencies support real notebook execution; versions and declared licenses are in the regenerated dependency inventory/uv.lock. No new model architecture borrows proprietary Weizmann/DayTwo weights.
- Twenty additional public NHANES files (53,914,800 bytes) were downloaded: 17 2017–18 components plus RXQ_RX_H, RXQ_RX_I and HSCRP_I. NCHS public-use terms apply. **Multum Lexicon** is the source/basis for coding NHANES drug data, as required by the NCHS prescription documentation. The full proprietary drug dictionary was not acquired or incorporated. The medication-enriched experimental outputs remain research-only pending commercial terms review. New registry records distinguish the untouched cycle from overlapping development-panel additions.
- No new CGMacros, UK Biobank, CATIE/CAMP, Human Phenotype Project, FGFP or Stanford controlled participant data were obtained; prior access gates remain. Raw/processed research data and weights are excluded from the ordinary clinical application image and source-control paths. Separate research artifacts are labelled experimental and carry dataset-specific restrictions.
- Verified development Compose used equivalent locally flattened public Python/PostgreSQL/SeaweedFS root filesystems to reduce VFS duplication. Local image tags are not production release artifacts; upstream licenses/notices and operator image scanning remain required. No cloud hosting or paid service was deployed.
