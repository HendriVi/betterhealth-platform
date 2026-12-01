# Phase 4 evidence reading and implementation

The entire supplied master specification and its 67-record appendix were read. The appendix is a screening inventory, not certification that 67 original papers and supplements were read. The original source text is preserved in each record. [Machine-readable ledger](phase4-evidence-ledger.json) records current access, selected reading, provenance, null unverified effects and cohort dependencies. [Coverage map](phase4-evidence-coverage.json) links every A1–A67 source to a bounded product requirement, code, tests and activation status.

Five sources received independent primary-source review in this phase:

| Source | Reading completed | Finding and practical limit |
|---|---|---|
| A1, Zeevi 2015 | Primary indexed abstract; full paper/supplement not read this phase | 800 development/100 validation participants; descriptive measured-response workflow does not reproduce proprietary weights or establish psychiatric transfer. |
| A2, HPP 2026 | Selected Methods, exclusions, feature groups, evaluation, Results and Table 3 rows 16/18 | First five days personal training, remaining observations testing: R 0.639/R² 0.408 without microbiome versus R 0.661/R² 0.433 with microbiome in the specified feature comparison. This is not patient-separated validation. Chronic psychiatric/neurological diagnoses were excluded. |
| A10, personalized diet/weight loss RCT | Primary key points and abstract | 204 randomized participants; no significant additional six-month weight-loss benefit. No product weight-loss promise. |
| A28, ketogenic diet/TRD RCT | Primary abstract and selected full-text results/sensitivity analyses | 88 randomized participants. PHQ-9 between-group difference at six weeks −2.18 (95% CI −4.33 to −0.03), at twelve weeks −1.85 (−4.04 to 0.33). Sensitivity/per-protocol results weaken the six-week inference. No automatic ketogenic treatment rule. |
| A34, SMILES | Primary abstract; correction citation identified | 67 randomized participants; correction contents and supplements remain unread. No automatically extracted numerical rule or Bayesian prior. |

The other **62 records remain screening-only** in this phase. Original full texts, supplements, detailed risk-of-bias assessment, exact translations/instrument permissions and qualified clinical review remain outstanding. Evidence links in a formulation identify literature relevant to a hypothesis; they do not activate a clinical treatment rule. All ledger records retain `clinical_rule_activation=not_approved`.

A2's reported total monitoring mean (10.78 days) and remaining-test mean after five training days (10.79 days) need denominator clarification. Its baseline/interpolation conventions differ from BetterHealth protocol v1. A28's abstract/body secondary-outcome wording differs; an isolated nominal anxiety result is not treated as multiplicity-adjusted efficacy. Primary-source caveats and unread supplements are explicit in the JSON.

A4/A5 describe the same prediabetes trial; A26/A27 share the Edinburgh cohort family; A29/A30 may share the psychosis trial; A2/A3/A20 have potentially overlapping HPP participants. They are not independent replications. Literature reports are not patient-level training examples. Peripheral metabolic markers are not neuronal mitochondrial measurements; allostasis and predictive processing are organizing hypotheses, not app scores.

A2 full text declares CC BY-NC-ND 4.0. Retrieved article files are excluded from source control, the clinical image and distribution. The ledger contains citations and paraphrased factual extractions, not full articles/abstracts. No paper-text training, HPP participant-data access or commercial algorithm entitlement is claimed. A28 is CC BY; participant-level access is a separate question.

Useful implemented consequences include repeated-meal variability and inadequate-window abstention, conservative conventional nutrition planning, distinct metabolic and psychological trajectories, competing explanations and evidence IDs, clinician-approved care, treatment/adverse-event records, and explicit missingness. No source justifies autonomous treatment selection, qEEG targeting, psychiatric model deployment, dementia prevention or a commercial scientific-performance claim.
