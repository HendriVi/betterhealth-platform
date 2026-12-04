# BetterHealth 12-week pilot protocol — draft for independent review

Status: software supports an observational feasibility workflow. **No recruitment, clinical deployment, ethics approval or treatment efficacy is established.** Proposed cohort: 30–50 adults, configurable per protocol; demonstration target 40, 30 fictional enrollments. A named clinical owner, Swiss legal/data-protection review, device classification, service staffing, appropriate research approval and signed operating procedures are prerequisites. The operator must document whether the activity is clinical care, quality improvement or human-subject research; software labels cannot decide that classification.

## Schedule and care responsibilities

| Period | Required operations | Optional clinically justified measurements |
|---|---|---|
| Before enrollment | Verify identity, eligibility/contraindications, care consent, separate optional research consent, clinical owner, costs and contacts | Specialist assessment for relevant risks |
| Week 0 | Clinical/personal goals; history, medication/supplements, nutrition/allergies; function, fatigue, sleep and diagnosis-appropriate licensed outcomes; review existing laboratory data | Clinician-ordered bloodwork, microbiome, standardized cognitive/neurophysiological protocol |
| Weeks 0–2 | Habitual intake, sleep/activity/symptoms; review measured responses and measurement quality | 7–14-day CGM calibration with sufficient coverage; clinician-defined meal challenges only |
| Week 2 | Clinician/dietitian reviews candidate conventional or measured-response-informed plan; documents rationale, uncertainty and approval | Therapeutic ketosis only with explicit medical authorization, contraindication review and separate monitoring plan |
| Weeks 1–11 | Anchored weekly function/fatigue, adherence, satisfaction; adverse events and confounders; record actual clinician minutes and diagnostic/acquisition costs | Repeat targeted measurements if clinically justified; medication changes by treating prescriber only |
| Week 12 | Repeat baseline instruments under comparable conditions; adherence/burden, adverse events, satisfaction, clinician workload and actual costs; follow-up plan | Repeat indicated laboratory/cognitive/neurophysiological measures with comparable devices/protocols |

Weekly function anchors must be defined in the protocol (0 = unable to perform usual activities, 10 = usual optimal functioning). Fatigue/adherence/satisfaction scales have explicit anchors in the receiving schema/UI. Record source timestamp and timezone. A declared week must match measurement time within the implemented ±7-day window; do not relabel remote measurements as baseline or final. Use one primary observation per week and immutable, explicitly superseding corrections. Costs are incremental amounts for that period in CHF centimes; missing costs remain missing, not zero. Never sum the same invoice at multiple visits.

## Eligibility, safety and stopping rules

A qualified clinician must define condition-specific inclusion/exclusion criteria, consent capacity, relevant age limits, metabolic/medical instability, eating-disorder risk, pregnancy considerations, contraindications, treatment responsibilities and emergency arrangements before enrollment. The software does not establish these criteria or independently determine fitness for a metabolic intervention. Do not combine bipolar disorder, schizophrenia, depression, brain injury or cognitive decline into one biological disease model.

At intake, agree communication hours, review intervals and a safety plan. The application is **not continuously monitored**. Concerning psychiatric responses, adverse effects, deterioration, unexpected laboratory results or excessive burden require the treating service's documented assessment/escalation process. Name the responsible clinician and backup, specify acknowledgement deadlines and test operational delivery before pilot activation. A stored flag or UI acknowledgement is not proof that a clinician was notified or an emergency managed. Pause an intervention or participation according to clinician-approved stop rules, with necessary continuing care arranged. No medication dose, insulin management or stimulation setting is generated autonomously.

Research withdrawal is separate from withdrawal from care. Do not condition medical-record access or safety information on research consent, subscription or purchase. Revocation excludes the person from new collective-learning snapshots and consented research summaries; handling of already published aggregate analyses requires the approved consent/legal policy. Record adverse events in the existing immutable care diary, review clinically, then link their identifiers to weekly visits. This software does not provide regulatory safety reporting to authorities.

## Evaluation framework

The initial cohort estimates feasibility, completeness, retention, burden, workflow failures, diagnostic costs and resource requirements. It is not powered or authorized here to establish treatment efficacy. The implemented prospective comparison preserves cohort boundaries, selects latest correction, pairs baseline/week 12 per person and reports missingness and descriptive changes; it refuses a request to claim randomization. Disease-specific clinical outcomes and clinically important differences require instrument permissions and a prospectively locked statistical plan.

A separate, independently reviewed prospective protocol should compare conventional guidance with personalized guidance. Predefine allocation, equipoise, sample size/power, baseline covariates, primary endpoint, adverse-event definitions, multiplicity, missing-data sensitivity, blinded assessment where feasible and independent analysis. Record actual intervention exposure/adherence and concurrent medication, sleep, activity and treatment changes. Avoid attributing all symptom changes to metabolism. Observational differences between arms are confounded and are not treatment effects.

Use the same eligible people, outcome definition, time scale and held-out horizon for paired model comparisons: nutrition-only/simple baseline; with/without microbiome; with/without CGM, HRV and neurophysiology; population estimates versus 5/10/20/40 prior individual meals. Split by patient for population transport and by chronology for individual calibration; reserve a separate calibration set and independent prospective validation. Report MAE/RMSE, interval coverage/width, missingness, subgroup performance, incremental value and uncertainty. No matched data means no ablation estimate. Psychiatric causality requires a defensible study design, not composition of observational associations.

## Activation checklist

- Named medical director, prescribing/treatment responsibility, escalation rota, incident officer and insurance.
- Independent clinical/governance and data-protection reviews; medical-device determination and research/ethics approvals where applicable.
- Reviewed consent texts, supplier/payment/mail agreements, data rights, hosting location, retention and destruction rules.
- Tested exact deployment, independent authorization/penetration testing, malware scanner operations, off-host encrypted backup and disaster-recovery drill.
- Staff training, patient comprehension check, accessibility/language review and actual support contacts.
- Locked protocol and versioned outcome definitions. Then and only then populate `PILOT_REVIEW_REFERENCE` and enable the reviewed pilot flag. Product release and clinical model release remain separate gates.
