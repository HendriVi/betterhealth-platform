# Weizmann extension — data acquisition and governance report (2026-12-03)

Every dataset is analysed within its own participants. No record is linked across datasets, and
no synthetic record is presented as real. Raw files stay in `research/raw/` (gitignored, not
redistributed). Commits contain aggregate reports only.

| Dataset | Status | Licence / terms | Allowed use here | Verification |
|---|---|---|---|---|
| CGMacros 1.0.0 (PhysioNet) | Acquired: CSV tables only (46 MB); meal photographs not extracted | CC BY-NC-SA 4.0 | Non-commercial research only. No deployable model or prior. Separate permission required for commercial use | Archive SHA-256 matches the official SHA256SUMS. The S3 `LICENSE.txt` mirror returned 0 bytes, so the licence was verified on the PhysioNet licence page; the discrepancy is recorded in `extracted.json` |
| Duke BIG IDEAs 1.1.3 | Restored (34 files) | ODC-By 1.0 | Research; commercial use with attribution | PhysioNet SHA256SUMS |
| BUT CGM 1.0.0 | Restored (133 files) | CC BY 4.0 | Research; commercial use with attribution | PhysioNet SHA256SUMS |
| NHANES | Not re-downloaded (instruction: no repeated downloads) | US public-use; NCHS data-use terms | Phase-4 results preserved unchanged | Phase-4 manifest |
| Shanghai diabetes CGM (figshare 21600933) | **Blocked by guard:** release metadata no longer matches the reviewed version/licence ("Shanghai release or rights changed") | Previously CC BY 4.0 | Not used until the new release and rights are reviewed | Guard in `scripts/research_download_cgm.py` |
| Human Phenotype Project (HPP) | **Not accessed.** Only the access route was investigated: pheno.ai, by data-access agreement | Controlled, non-commercial | None in this repository | — |
| Weizmann / DayTwo data and algorithm | **Not accessed and not available** | Proprietary | None. Nothing here claims to reproduce them | — |
| Swiss FSVO food composition V7.1 | Restored: 1,216 foods, 115 categories, into the development database | Free use with attribution, commercial use included | Planning food library. Allergen metadata still requires manual review before automatic planning | SHA-256 `323bae2e…` identical to Phase 4 |

## Separation of artifact classes

- **Research-only.**
  - Any CGMacros-derived output: the reports in `research/weizmann/reports/`.
  - The API's experimental calibration path. It needs a population prior whose manifest declares
    `allowed_uses` containing `research`, plus a licence.
  - None is installed by default, so calibration abstains.
- **Synthetic.**
  - `journeys-v1` profiles are labelled `SYNTHETIC` and carry `synthetic: true`.
  - They are used only for tests, controls and the E2E run.
- **Commercially deployable candidates.**
  - Only models trained on Duke/BUT (attribution required) or on the deploying organisation's own
    consented data.
  - None is promoted: external validation (results §6) shows no transferable model.

## Literature access (see the evidence ledger, `weizmann_review` and W* records)

- **Full text:**
  - Zeevi 2015 (including supplemental methods).
  - Ben-Yacov 2023 *Gut* (PMC10359530).
  - Popp 2022 *JAMA Netw Open* (PMC9520362).
- **Fetch-agent full-text summary with section locators:** HPP / Shen 2026 (PMC13446328).
- **Abstract only:** Ben-Yacov 2021; Howard 2020.
- **Partial, via search summaries:** Mendes-Soares 2019 (the PMC retrieval failed).
- **Not accessed:** Wolever 2025 critique.

Screened abstracts are not labelled as full-text reviews.
