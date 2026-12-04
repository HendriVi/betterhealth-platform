# Metabolic intelligence: training-data rights and derived-model rights (2026-12-03)

This is a working inventory, not legal advice. Licence statements were read from the primary hosting records listed. Any commercial deployment needs review by the organisation's legal counsel.

## Datasets used

| Dataset | Version / status | Licence (primary source) | Commercial use | Derived models | Use here |
|---|---|---|---|---|---|
| Duke BIG IDEAs Lab Glycemic Variability and Wearable Device Data | 1.1.3; 34 files verified against PhysioNet SHA256SUMS (reused; not re-downloaded) | ODC-By 1.0 (`research/raw/duke/LICENSE.txt`) | Yes, with attribution | Allowed. Produced Works must carry the attribution notice | Training and validation of the commercial prior; individual-learning evaluation |
| BUT CGM (Brno University of Technology) | 1.0.0; 133 files verified (reused) | CC BY 4.0 (`research/raw/but/LICENSE.txt`, README line 101) | Yes, with attribution | Allowed, with attribution and an indication of changes | Same as Duke |
| Hall et al. 2018 "Glucotypes" (PLoS Biol 16(7):e2005143), supporting information S5 Table, S5–S7 Data | Downloaded 2026-12-03 (4 small files, 0.4 MB; checksums in `research/raw/hall2018/SHA256SUMS.txt`, provenance in `SOURCE.md`). The full CGM file S1 Data was not downloaded | CC BY 4.0 (article licence, which covers its supporting information; PMC record `pmc-license-ref CC BY`) | Yes, with attribution | Allowed, with attribution and an indication of changes | Standardized-meal evaluation and external validation (`scripts/standardized_meal_evaluate.py`). Not used to fit the committed prior |
| CGMacros | 1.0.0; tables only (reused) | CC BY-NC-SA 4.0 (PhysioNet licence page) | **No** | Non-commercial; share-alike | Research comparisons only, reported separately; excluded from every artifact by construction |
| Shanghai T1DM/T2DM (figshare 21600933) | v5, unchanged since 2023-10-30; same single file (MD5 `4bfb61cf…`) | **None stated.** The figshare API now returns `license: null`. The Glucose-ML collection paper (arXiv 2507.14077) also reports that the Shanghai datasets "do not include an associated license" | **Not established** (no licence means no granted rights) | Not established | Not used. The download guard stays in place. Recorded as excluded in the prior's manifest |

Notes on Shanghai:

- One secondary benchmark paper lists Shanghai T1DM as CC BY 4.0. The primary record does not, so the primary record governs.
- Even with a licence, the dataset would add little here:
  - Participants are people with diabetes, many on insulin.
  - Diet is recorded as Chinese free text with no macronutrient values.
  - CGM is sampled at 15 minutes.

Notes on CGMacros:

- The Scientific Data descriptor article (2025) is CC BY 4.0.
- The data are CC BY-NC-SA 4.0 on PhysioNet. The data licence governs data use.

## Search for further commercially usable longitudinal CGM and nutrition data

Sources searched:

- PhysioNet;
- the Glucose-ML collection (10 public datasets);
- web search for open CGM and meal-macronutrient datasets.

| Candidate | Finding |
|---|---|
| Zenodo 17678505 ("Use of CGM to stratify individuals without diabetes", CC BY 4.0) | Inspected: 64 single-day CGM curves, no meal timing or nutrients; not usable for meal responses |
| Zenodo 17949807 (AEGIS, JAMA Netw Open 2025) | Article PDF only; the data are not openly distributed |
| AI-READI (1,067 participants) | Controlled access under a data use agreement; no meal logs (G, A, Q, M only per Glucose-ML) |
| T1DEXI, OhioT1DM, DiaTrend, T1DiabetesGranada | Controlled access (DUA). Type 1 diabetes: carbohydrate entries are confounded by insulin boluses, so they cannot train a non-insulin meal-response prior |
| UCHTT1DM | Type 1 diabetes; no licence stated |
| Any other open, commercially licensed CGM dataset with timestamped meal macronutrients in non-insulin-treated adults | None found |

**Conclusion:** Duke, BUT and Hall 2018 are the only commercially usable meal-level CGM sources found. Duke and BUT hold 1,384 scorable free-living meals from 72 people under the v1 convention; Hall adds 150 scorable standardized meals (3 meals, each eaten twice) from 30 people. That ceiling is a central reason to build individual-only learning (see the results document).

## Artifact classes

| Class | Contents | Rights |
|---|---|---|
| Commercially licensable experimental prior | `research/metabolic-intelligence/artifacts/population-prior-duke-but-v1.json` (+ `.sha256`). Aggregate parameters only: no participant identifiers, no rows | ODC-By 1.0 AND CC BY 4.0; attribution text in the manifest. `allowed_uses: ["research"]`, `clinical_use: false` |
| Research-only | Every CGMacros-derived number in `research/weizmann/reports/` and `research/metabolic-intelligence/reports/` | Non-commercial |
| Individual models | `individual-only-v1` state lives in the patient's own `individual_calibrations` row | The patient's own data. No third-party training data, so no dataset-licence constraint. Research consent required |

## Enforcement in code

- `ml/research/cohort_series.LICENSES` records the licence, the commercial-use flag and the attribution text for each dataset. A unit test pins CGMacros as non-commercial.
- `scripts/build_commercial_prior.py`:
  - reads only Duke and BUT;
  - writes the source checksums and the excluded datasets into the manifest.
- `_population_state()` in `backend/app/precision/routes.py`:
  - **all environments:** refuses a prior without a licence or without `research` in `allowed_uses`;
  - **staging and production:** also refuses any prior whose licence contains `-NC` or whose source datasets include a non-commercial one.
- Installing a prior is always a manual, explicit step: `build_commercial_prior.py --install`, which refuses to overwrite an existing prior without `--force`.

## Hall 2018 file checksums (SHA-256)

```
b0044fc16f643fdc8d98d6147f6d287ab580768bb227ce1bcb10744f63ea54f4  pbio.2005143.s009.tif
fa1a43cc870bc4bc98f6af47b5e59e1168d77ec9664a3187cad2b9e623911ad6  pbio.2005143.s014.db
fc2173e903216dd119652284a5ee0b196fd365f7796432fe67c85993592096c9  pbio.2005143.s015.tsv
f10de665accb5211e48c6edce7c8af8dd49c621da36e92c48e23c05027b230af  pbio.2005143.s016.tsv
```
