# Dataset availability and licensing registry (verified 2026-12-10)

"Verified" means checked in this session against the live source, not copied from earlier reports.

| Dataset | What is actually available | Links meals ↔ glucose ↔ clinical ↔ microbiome? | Licence / access | Verified how | Use here |
|---|---|---|---|---|---|
| **Weizmann PNP (Zeevi 2015) clinical, meal and CGM records** | Not public. No repository, no supplementary data table of meals or glucose. | — | Not released | Paper and supplement read in full; supplement lists no data deposit other than ENA | Not available |
| **ENA PRJEB11532** | 1,523 sequencing runs / 970 samples, all `WGS` strategy label. Aliases: `PNP_Main_*` 1,126 runs, `PNP_Validation_*` 116, `PNP_DietIntervention_*` 268, `PNP_16S_*` 13 (pooled 16S runs). ~17.0 billion reads | **No.** Sample metadata has only checklist ERC000011 and "human gut metagenome"; no age, sex, BMI, HbA1c, meals or CGM. Aliases are study pseudonyms with no public key | Public (ENA) | ENA portal API `filereport` and sample XML, queried live | Could reproduce microbiome *profiles* only; cannot be joined to responses, so it cannot train or validate the predictor |
| **Weizmann trained model / code** | Not public. Supplement: "code adapted from the sklearn 0.15.2 GradientBoostingRegressor class" | — | Proprietary (commercialised via DayTwo) | Supplement text | Not available; reconstructed from the description |
| **Human Phenotype Project (HPP / pheno.ai)** | Large successor cohort (CGM, diet, microbiome, clinical) | Yes, within the resource | Controlled access by data-access agreement; non-commercial terms reported by the prior audit | Prior audit; not re-requested (requires an application by the organisation) | Best route to a faithful replication; requires an application |
| **CGMacros 1.0.0** (PhysioNet) | 45 adults (15 healthy, 16 prediabetes, 14 T2D), ~10 days, Dexcom G6 + Libre Pro, meal macronutrients (energy, carbohydrate, protein, fat, fibre), meal photos, HR/METs, bloodwork (HbA1c, fasting glucose, insulin, lipids), microbiome as binary presence of 1,982 taxa + vendor gut scores | Yes, within the dataset | **CC BY-NC-SA 4.0** — non-commercial research only | Archive SHA-256 `05c8b0e6…` matched PhysioNet SHA256SUMS on download | Main development cohort. Results are research-only; no deployable artifact |
| **Duke BIG IDEAs 1.1.3** (PhysioNet) | 16 participants in the release (15 with loadable glucose and documented food-log headers; 13 with scorable meals after preprocessing), Dexcom G6, food log with item macronutrients incl. sugars, wearable data | Meals ↔ glucose yes; no bloodwork in the downloaded files | ODC-By 1.0 (commercial use with attribution) | PhysioNet SHA256SUMS | External validation; commercially usable |
| **BUT CGM 1.0.0** (PhysioNet) | 63 people with CGM and meal files (energy, carbohydrate, protein, fat, sugar; no fibre), ECG/accelerometry | Meals ↔ glucose yes; minimal person data | CC BY 4.0 | PhysioNet SHA256SUMS | External validation; commercially usable |
| **Hall 2018 "Glucotypes"** | 30 adults, 3 standardised breakfasts twice each | Standardised meals only | CC BY 4.0 | Prior audit (checksums recorded) | Repeatability reference |
| **Shanghai T1/T2D CGM (figshare)** | Release metadata changed since the prior review | — | Previously CC BY 4.0 | Download guard tripped again in this session | Not used until rights are re-reviewed |
| **PREDICT 1 (Berry 2020)** | UK n≈1,002 + US n≈100 | Within the resource | Controlled access (ZOE / King's College London) | Literature only | Not accessed |
| **Mendes-Soares 2019 (Mayo)** | 327 US adults, iPro2 | Within the resource | Not public | Literature only | Not accessed |

## Consequences

1. **The original model cannot be reproduced bit-for-bit.** Neither its training data, its fitted
   trees nor its code are public. Everything below is an *independent reconstruction*.
2. **The microbiome arm of the original cannot be reconstructed with public linked data.** The
   only public linked dataset with microbiome (CGMacros) has binary presence calls, not relative
   abundances, KEGG modules or growth rates.
3. **Commercial use.** Only Duke (ODC-By) and BUT (CC BY) are usable in a commercial product, and
   they cover 76 people with no bloodwork or microbiome. A deployable BetterHealth model will need
   BetterHealth's own consented data (see the clinical validation roadmap) or a licence (HPP,
   CGMacros commercial permission from the authors).
