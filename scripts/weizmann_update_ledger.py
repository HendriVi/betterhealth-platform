"""Add Weizmann-extension review entries to the 67-record evidence ledger without replacing it.

Each touched record gains a `weizmann_review` object stating exactly what was accessed. Prior
fields are untouched. New records use source ids W1..Wn. Run once; idempotent.
"""

import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
PATHS = [
    ROOT / "documentation/phase4-evidence-ledger.json",
    ROOT / "backend/app/product/evidence-ledger.json",
]
VERSION = "weizmann-extension-v1"
REVIEWED = "2026-12-03"

UPDATES = {
    "A1": {
        "access": "full_text_and_supplemental_methods_read",
        "how": "Publisher PDF hosted by the Weizmann Institute (author copy), text extracted and read including Supplemental Experimental Procedures.",
        "extracted": {
            "cohort": "800 main cohort, 100 validation; 46,898 meals; iPro2 CGM 5-min, 7 days",
            "target": "2-h iAUC, Wolever & Jenkins; baseline = median glucose in 30 min before the meal",
            "meal_exclusions": "incomplete CGM in [-30,+120] min; meals logged <30 min apart merged; meals within 90 min after another >50 kcal removed; <70 kcal & <15 g removed; first/last 12 h of sensor removed",
            "standardized_meals": "50 g available carbohydrate: glucose x2, white bread x2, bread+butter x2, bread+chocolate x2, fructose x1; replicate R 0.71-0.77",
            "model": "gradient boosting, leave-one-person-out",
            "performance": "R=0.68 main cohort, R=0.70 validation; carbohydrate-only R=0.38; calories-only R=0.33",
            "intervention": "26-person blinded dietary intervention (predictor-chosen 'good' vs 'bad' diets), one week each",
        },
        "limitations": "Proprietary model and data; single population; acute iAUC target; intervention short and small; developers' own validation.",
        "use_in_this_codebase": "Operational convention iauc-zeevi2015op-* reconstructed from these methods (not original code).",
    },
    "A2": {
        "access": "full_text_summary_by_fetch_agent_with_section_locators",
        "how": "PMC13446328 (CC BY-NC-ND 4.0) fetched by a web-fetch agent that reported section-located facts; not re-read line by line here.",
        "extracted": {
            "authors_affiliation": "Shen, Choi, Kleinberg (Stevens Institute of Technology); not a Weizmann group; analyses HPP data",
            "journal": "Curr Dev Nutr 2026;10(8):109429; doi 10.1016/j.cdnut.2026.109429",
            "cohort": "8,334 participants; 7,040 with microbiome; 5,735 with sleep; Libre Pro 15-min, mean 10.78 days",
            "exclusion": "CGM gap >=30 min within [-30,120] min",
            "model": "CatBoost with native missing-value handling",
            "performance_by_design": "split-by-meal R=0.731; 5-day split R=0.661; split-by-person R=0.590",
            "microbiome": "without R=0.639 (R2 0.408), with R=0.661 (R2 0.433); benefit only with personal training data and samples within 14 days; no split-by-person benefit; sleep did not help",
            "data_access": "pheno.ai by agreement",
        },
        "use_in_this_codebase": "Evaluation designs (unseen person, time split) mirror this paper's split definitions.",
    },
    "A4": {
        "access": "abstract_only",
        "how": "Europe PMC abstract.",
        "extracted": {
            "design": "RCT n=225 randomized, 200 completed, 6 months, prediabetes; PPT diet vs Mediterranean",
            "time_above_140": "-0.3 h/day (MED) vs -1.3 h/day (PPT); between-group 95% CI -1.29 to -0.66",
            "hba1c": "-0.08% vs -0.16%; 95% CI -0.14 to -0.02; P=0.007",
        },
        "limitations": "Abstract only; developer-led; surrogate glycaemic endpoints; not blinded.",
    },
    "A5": {
        "access": "full_text_read",
        "how": "Europe PMC full-text XML PMC10359530 (CC BY-NC).",
        "extracted": {
            "design": "secondary analysis of the A4 trial, 200 completers, FreeStyle Libre, 2-4 week run-in",
            "microbiome": "alpha diversity increased in PPT (p=0.007) but not MED (p=0.18)",
            "mediation": "exploratory mediation analyses; data available on reasonable request",
        },
        "limitations": "Exploratory, secondary, multiple testing; does not establish causal microbiome mediation.",
    },
    "A7": {
        "access": "partial_text_via_search_summaries",
        "how": "PMC6484621 retrieval failed (150-byte response); facts taken from search/agent summaries only.",
        "extracted": {
            "cohort": "327 Midwestern US participants",
            "performance": "personalized R=0.62 vs carbohydrate 0.40, calories 0.34; repeat bagel R=0.66",
        },
        "limitations": "Not full-text verified here; developer-affiliated transfer study.",
    },
    "A10": {
        "access": "full_text_read",
        "how": "Europe PMC full-text XML PMC9520362 (CC BY).",
        "extracted": {
            "design": "RCT, 204 randomized, 6 months, adults with abnormal glucose metabolism and obesity",
            "primary_outcome": "weight change -4.31% (low-fat) vs -3.26% (personalized PPGR diet); difference 1.05% (95% CI -0.40 to 2.50), P=0.16",
        },
        "interpretation": "Null for the primary outcome: personalized PPGR-targeted diet did not outperform low-fat diet for weight loss.",
    },
}

NEW = [
    {
        "source_id": "W1",
        "supplied_record": "Howard et al. (2020). Imprecision nutrition? Different simultaneous continuous glucose monitors provide discordant meal rankings for incremental postprandial glucose in subjects without diabetes. Am J Clin Nutr.",
        "doi": "10.1093/ajcn/nqaa198",
        "access_status": "abstract_only",
        "population": "16 adults without diabetes, 760 meals, simultaneous Dexcom and Libre",
        "effect": "Meal-ranking agreement between sensors Kendall tau 0.43",
        "limitations": "Abstract only; small sample",
        "evidence_type": "human_measurement_reliability",
    },
    {
        "source_id": "W2",
        "supplied_record": "Wolever TM (2025). Personalized nutrition by prediction of glycemic responses: garbage in -> garbage out. Am J Clin Nutr.",
        "doi": "10.1016/j.ajcnut.2024.11.004",
        "access_status": "not_accessed_title_and_metadata_only",
        "limitations": "Critique of iAUC measurement and meal data quality in personalized PPGR prediction; content not read.",
        "evidence_type": "commentary_critique",
    },
    {
        "source_id": "W3",
        "supplied_record": "CGMacros: a scientific dataset for personalized nutrition and diet monitoring (PhysioNet 1.0.0).",
        "doi": "10.13026/3z8q-x658",
        "access_status": "dataset_documentation_and_data_files_used",
        "population": "45 participants; Dexcom G6 and Libre Pro worn simultaneously; logged meals with macronutrients; labs; binary microbiome presence",
        "limitations": "CC BY-NC-SA 4.0: non-commercial research only; 1-min interpolated glucose distributed; meal photos not used",
        "evidence_type": "dataset",
    },
]


def main():
    for path in PATHS:
        data = json.loads(path.read_text())
        sources = data["sources"]
        by_id = {s["source_id"]: s for s in sources}
        for sid, review in UPDATES.items():
            by_id[sid]["weizmann_review"] = {**review, "reviewed_on": REVIEWED, "version": VERSION}
        existing = set(by_id)
        for record in NEW:
            if record["source_id"] in existing:
                continue
            sources.append(
                {
                    "version": VERSION,
                    "url": f"https://doi.org/{record['doi']}" if record.get("doi") else None,
                    "clinical_rule_activation": "not_approved",
                    "literature_is_not_patient_training_data": True,
                    "reviewed_on": REVIEWED,
                    **record,
                }
            )
        data["version"] = VERSION
        data["weizmann_note"] = (
            "Phase-4 records are preserved unchanged; Weizmann-extension access is recorded in "
            "`weizmann_review` and new W* records. Abstract-only access is never labelled as a full-text review."
        )
        path.write_text(json.dumps(data, indent=2))
        print(path.name, len(sources))


if __name__ == "__main__":
    main()
