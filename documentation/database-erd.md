# Database entity relationships

Generated from SQLAlchemy metadata. UUID identifiers and foreign keys are authoritative.

```mermaid
erDiagram
    commerce_offers {
        VARCHAR_80 key
        VARCHAR_120 name
        VARCHAR_30 kind
        INTEGER price_centimes
        VARCHAR_3 currency
        BOOLEAN requires_authorization
        BOOLEAN approved
        BOOLEAN sandbox_only
        JSON terms
        CHAR_32 id PK
        DATETIME created_at
    }
    commerce_webhook_receipts {
        VARCHAR_100 event_id
        VARCHAR_64 payload_hash
        CHAR_32 id PK
        DATETIME created_at
    }
    evidence_studies {
        VARCHAR_160 doi
        TEXT title
        VARCHAR_80 design
        TEXT population
        INTEGER sample_size
        VARCHAR_120 cohort_family
        JSON evidence
        CHAR_32 id PK
        DATETIME created_at
    }
    foods {
        VARCHAR_300 name
        VARCHAR_80 barcode
        VARCHAR_100 source
        VARCHAR_100 source_version
        JSON source_record
        VARCHAR_200 license
        BOOLEAN allergen_reviewed
        JSON allergens
        JSON tags
        FLOAT price_per_100g
        CHAR_32 id PK
        DATETIME created_at
    }
    organizations {
        VARCHAR_200 name
        CHAR_32 id PK
        DATETIME created_at
    }
    research_datasets {
        VARCHAR_100 key
        VARCHAR_100 version
        TEXT source
        VARCHAR_40 access
        VARCHAR_200 license
        VARCHAR_60 commercial_use
        JSON metadata_record
        CHAR_32 id PK
        DATETIME created_at
    }
    role_permissions {
        VARCHAR_30 role PK
        VARCHAR_60 permission PK
    }
    care_sites {
        CHAR_32 org_id
        VARCHAR_120 name
        BOOLEAN active
        CHAR_32 id PK
        DATETIME created_at
    }
    evidence_estimates {
        CHAR_32 study_id
        VARCHAR_160 outcome
        JSON estimate
        BOOLEAN prior_eligible
        CHAR_32 id PK
        DATETIME created_at
    }
    nutrients {
        CHAR_32 food_id PK
        VARCHAR_80 code PK
        FLOAT per_100g
        VARCHAR_30 unit
    }
    recipes {
        CHAR_32 org_id
        VARCHAR_200 name
        INTEGER servings
        TEXT preparation
        CHAR_32 id PK
        DATETIME created_at
    }
    research_cohorts {
        CHAR_32 org_id
        CHAR_32 dataset_id
        VARCHAR_200 name
        JSON definition
        JSON summary
        VARCHAR_200 artifact_key
        CHAR_32 id PK
        DATETIME created_at
    }
    users {
        CHAR_32 org_id
        VARCHAR_320 email
        VARCHAR_255 password_hash
        VARCHAR_30 role
        BOOLEAN verified
        BOOLEAN active
        TEXT mfa_secret
        BOOLEAN mfa_enabled
        CHAR_32 id PK
        DATETIME created_at
    }
    action_tokens {
        CHAR_32 user_id
        VARCHAR_64 token_hash
        VARCHAR_30 purpose
        DATETIME expires_at
        BOOLEAN used
        CHAR_32 id PK
        DATETIME created_at
    }
    audit_checkpoints {
        CHAR_32 org_id
        CHAR_32 actor_id
        JSON event_hashes
        VARCHAR_64 previous_digest
        VARCHAR_64 digest
        VARCHAR_64 signature
        VARCHAR_32 key_id
        CHAR_32 id PK
        DATETIME created_at
    }
    learning_snapshots {
        CHAR_32 org_id
        CHAR_32 actor_id
        VARCHAR_100 version
        JSON manifest
        VARCHAR_64 digest
        VARCHAR_40 status
        CHAR_32 id PK
        DATETIME created_at
    }
    meal_challenge_protocols {
        CHAR_32 org_id
        VARCHAR_80 key
        INTEGER version
        VARCHAR_200 name
        JSON items
        FLOAT available_carbohydrate_g
        TEXT instructions
        JSON eligibility
        JSON recording_requirements
        INTEGER target_repeats
        JSON repeatability_criteria
        CHAR_32 created_by
        BOOLEAN active
        CHAR_32 id PK
        DATETIME created_at
    }
    model_versions {
        VARCHAR_100 name
        VARCHAR_100 version
        VARCHAR_30 status
        JSON manifest
        TEXT artifact_path
        CHAR_32 approved_by
        CHAR_32 id PK
        DATETIME created_at
    }
    patients {
        CHAR_32 org_id
        CHAR_32 user_id
        DATETIME deleted_at
        VARCHAR_200 label
        BOOLEAN synthetic
        INTEGER age
        VARCHAR_50 sex
        CHAR_32 id PK
        DATETIME created_at
    }
    pilot_protocols {
        CHAR_32 org_id
        CHAR_32 owner_id
        VARCHAR_120 name
        INTEGER target_size
        VARCHAR_25 status
        JSON config
        JSON review
        CHAR_32 id PK
        DATETIME created_at
    }
    recipe_ingredients {
        CHAR_32 recipe_id PK
        CHAR_32 food_id PK
        FLOAT grams
    }
    recipe_profiles {
        CHAR_32 recipe_id PK
        JSON meal_types
        INTEGER prep_minutes
        JSON tags
        VARCHAR_80 cuisine
        CHAR_32 reviewed_by
    }
    sessions {
        CHAR_32 user_id
        VARCHAR_64 token_hash
        DATETIME expires_at
        BOOLEAN revoked
        CHAR_32 id PK
        DATETIME created_at
    }
    adaptive_meal_states {
        VARCHAR_100 model_version
        JSON state
        JSON provenance
        CHAR_32 id PK
        DATETIME created_at
        CHAR_32 patient_id
    }
    analyses {
        VARCHAR_60 version
        JSON result
        JSON adjustment_variables
        CHAR_32 id PK
        DATETIME created_at
        CHAR_32 patient_id
    }
    assessments {
        VARCHAR_60 instrument
        VARCHAR_80 version
        DATETIME completed_at
        VARCHAR_60 timezone
        JSON responses
        FLOAT score
        JSON conditions
        BOOLEAN review_required
        VARCHAR_80 source
        CHAR_32 id PK
        DATETIME created_at
        CHAR_32 patient_id
    }
    assignments {
        CHAR_32 patient_id PK
        CHAR_32 clinician_id PK
    }
    audit_logs {
        CHAR_32 org_id
        CHAR_32 actor_id
        CHAR_32 patient_id
        VARCHAR_100 action
        VARCHAR_100 resource_id
        CHAR_32 id PK
        DATETIME created_at
    }
    brain_formulations {
        CHAR_32 author_id
        JSON domains
        TEXT goal
        JSON hypothesis_ids
        JSON outcome_codes
        DATETIME review_at
        INTEGER version
        CHAR_32 supersedes_id
        TEXT uncertainty
        CHAR_32 id PK
        DATETIME created_at
        CHAR_32 patient_id
    }
    care_diary {
        VARCHAR_40 kind
        DATETIME measured_at
        VARCHAR_60 timezone
        JSON details
        VARCHAR_80 source
        VARCHAR_40 quality
        VARCHAR_80 external_id
        CHAR_32 supersedes_id
        VARCHAR_30 status
        CHAR_32 reviewed_by
        CHAR_32 id PK
        DATETIME created_at
        CHAR_32 patient_id
    }
    care_episodes {
        VARCHAR_40 state
        INTEGER version
        TEXT goal
        JSON requirements
        JSON challenges
        DATETIME review_at
        CHAR_32 owner_id
        CHAR_32 id PK
        DATETIME created_at
        CHAR_32 patient_id
    }
    care_referrals {
        CHAR_32 site_id
        CHAR_32 source_org_id
        VARCHAR_25 status
        TEXT consent_reference
        CHAR_32 accepted_by
        CHAR_32 id PK
        DATETIME created_at
        CHAR_32 patient_id
    }
    commerce_checkouts {
        CHAR_32 offer_id
        VARCHAR_30 status
        INTEGER amount_centimes
        VARCHAR_80 idempotency_key
        CHAR_32 id PK
        DATETIME created_at
        CHAR_32 patient_id
    }
    consents {
        VARCHAR_30 kind
        BOOLEAN granted
        VARCHAR_40 version
        CHAR_32 actor_id
        CHAR_32 id PK
        DATETIME created_at
        CHAR_32 patient_id
    }
    individual_bayesian_beliefs {
        CHAR_32 clinician_id
        VARCHAR_100 parameter
        VARCHAR_50 unit
        JSON state
        JSON provenance
        CHAR_32 id PK
        DATETIME created_at
        CHAR_32 patient_id
    }
    individual_calibrations {
        VARCHAR_60 method
        VARCHAR_100 target_convention
        VARCHAR_40 feature_version
        VARCHAR_30 status
        INTEGER n_meals
        JSON state
        JSON evaluation
        CHAR_32 created_by
        CHAR_32 supersedes_id
        CHAR_32 id PK
        DATETIME created_at
        CHAR_32 patient_id
    }
    jobs {
        VARCHAR_60 kind
        VARCHAR_30 status
        JSON result
        CHAR_32 id PK
        DATETIME created_at
        CHAR_32 patient_id
    }
    learning_candidates {
        CHAR_32 org_id
        CHAR_32 snapshot_id
        VARCHAR_100 version
        VARCHAR_40 status
        VARCHAR_64 artifact_hash
        JSON evaluation
        JSON model_state
        CHAR_32 approved_by
        TEXT review_reference
        CHAR_32 id PK
        DATETIME created_at
    }
    meals {
        DATETIME consumed_at
        VARCHAR_60 timezone
        VARCHAR_80 source
        VARCHAR_40 quality
        JSON provenance
        TEXT preparation
        BOOLEAN confirmed
        CHAR_32 supersedes_id
        CHAR_32 id PK
        DATETIME created_at
        CHAR_32 patient_id
    }
    medical_history {
        VARCHAR_80 code
        TEXT description
        DATETIME onset_at
        VARCHAR_100 source
        CHAR_32 verified_by
        CHAR_32 id PK
        DATETIME created_at
        CHAR_32 patient_id
    }
    medications {
        VARCHAR_200 name
        VARCHAR_40 category
        FLOAT dose
        VARCHAR_40 unit
        DATETIME started_at
        DATETIME ended_at
        VARCHAR_100 source
        CHAR_32 verified_by
        CHAR_32 id PK
        DATETIME created_at
        CHAR_32 patient_id
    }
    microbiome_samples {
        DATETIME collected_at
        VARCHAR_60 timezone
        VARCHAR_100 methodology
        VARCHAR_100 database_version
        VARCHAR_100 batch
        JSON provenance
        VARCHAR_40 quality
        CHAR_32 id PK
        DATETIME created_at
        CHAR_32 patient_id
    }
    n_of_1_experiments {
        CHAR_32 clinician_id
        JSON protocol
        DATETIME baseline_start
        DATETIME baseline_end
        DATETIME intervention_start
        DATETIME intervention_end
        VARCHAR_40 status
        CHAR_32 id PK
        DATETIME created_at
        CHAR_32 patient_id
    }
    nutrition_plans {
        INTEGER version
        CHAR_32 supersedes_id
        VARCHAR_60 strategy
        VARCHAR_40 status
        JSON content
        JSON constraints
        CHAR_32 created_by
        CHAR_32 id PK
        DATETIME created_at
        CHAR_32 patient_id
    }
    observations {
        VARCHAR_60 kind
        VARCHAR_100 code
        FLOAT value
        VARCHAR_40 unit
        DATETIME measured_at
        VARCHAR_60 timezone
        VARCHAR_100 source
        VARCHAR_30 quality
        JSON provenance
        VARCHAR_64 external_id
        JSON details
        CHAR_32 supersedes_id
        CHAR_32 id PK
        DATETIME created_at
        CHAR_32 patient_id
    }
    onboarding {
        JSON details
        CHAR_32 verified_by
        INTEGER version
        CHAR_32 id PK
        DATETIME created_at
        CHAR_32 patient_id
    }
    pilot_enrollments {
        CHAR_32 protocol_id
        DATETIME starts_at
        VARCHAR_40 arm
        BOOLEAN research
        VARCHAR_25 status
        CHAR_32 id PK
        DATETIME created_at
        CHAR_32 patient_id
    }
    prospective_meal_analyses {
        CHAR_32 actor_id
        VARCHAR_30 mode
        JSON request
        JSON result
        BOOLEAN consumed
        CHAR_32 id PK
        DATETIME created_at
        CHAR_32 patient_id
    }
    research_hypotheses {
        CHAR_32 author_id
        VARCHAR_60 family
        TEXT statement
        VARCHAR_40 status
        JSON evidence
        INTEGER version
        CHAR_32 supersedes_id
        CHAR_32 id PK
        DATETIME created_at
        CHAR_32 patient_id
    }
    research_runs {
        CHAR_32 patient_id
        CHAR_32 org_id
        CHAR_32 cohort_id
        CHAR_32 actor_id
        VARCHAR_100 kind
        VARCHAR_100 version
        VARCHAR_40 status
        JSON manifest
        JSON result
        CHAR_32 id PK
        DATETIME created_at
    }
    sensors {
        VARCHAR_100 provider
        VARCHAR_100 external_id
        DATETIME started_at
        CHAR_32 id PK
        DATETIME created_at
        CHAR_32 patient_id
    }
    study_periods {
        VARCHAR_80 study_key
        VARCHAR_30 phase
        DATETIME starts_at
        DATETIME ends_at
        VARCHAR_40 arm
        VARCHAR_30 protocol_preset
        CHAR_32 recorded_by
        CHAR_32 supersedes_id
        CHAR_32 id PK
        DATETIME created_at
        CHAR_32 patient_id
    }
    treatments {
        VARCHAR_100 kind
        DATETIME started_at
        DATETIME ended_at
        CHAR_32 clinician_id
        JSON parameters
        FLOAT adherence
        TEXT adverse_effects
        CHAR_32 id PK
        DATETIME created_at
        CHAR_32 patient_id
    }
    uploads {
        VARCHAR_300 object_key
        VARCHAR_100 content_type
        VARCHAR_64 sha256
        INTEGER size
        VARCHAR_40 status
        CHAR_32 id PK
        DATETIME created_at
        CHAR_32 patient_id
    }
    adaptive_meal_updates {
        CHAR_32 state_id
        CHAR_32 meal_id
        JSON measured_response
        CHAR_32 id PK
        DATETIME created_at
    }
    care_episode_events {
        CHAR_32 episode_id
        CHAR_32 actor_id
        VARCHAR_40 from_state
        VARCHAR_40 to_state
        TEXT reason
        INTEGER version
        CHAR_32 id PK
        DATETIME created_at
        CHAR_32 patient_id
    }
    care_lab_reviews {
        CHAR_32 observation_id
        CHAR_32 reviewer_id
        TEXT reference
        CHAR_32 id PK
        DATETIME created_at
        CHAR_32 patient_id
    }
    clinical_approvals {
        CHAR_32 plan_id
        CHAR_32 clinician_id
        TEXT rationale
        CHAR_32 id PK
        DATETIME created_at
    }
    commerce_entitlements {
        VARCHAR_30 source
        DATETIME starts_at
        DATETIME ends_at
        VARCHAR_30 status
        JSON features
        JSON coverage
        TEXT reference
        CHAR_32 checkout_id
        CHAR_32 id PK
        DATETIME created_at
        CHAR_32 patient_id
    }
    commerce_invoices {
        CHAR_32 checkout_id
        VARCHAR_180 provider_reference
        VARCHAR_50 number
        INTEGER amount_centimes
        VARCHAR_3 currency
        VARCHAR_20 status
        JSON details
        CHAR_32 id PK
        DATETIME created_at
        CHAR_32 patient_id
    }
    diagnostic_orders {
        CHAR_32 offer_id
        VARCHAR_40 state
        CHAR_32 checkout_id
        CHAR_32 authorized_by
        JSON details
        CHAR_32 id PK
        DATETIME created_at
        CHAR_32 patient_id
    }
    escalations {
        CHAR_32 assessment_id
        VARCHAR_40 status
        CHAR_32 acknowledged_by
        VARCHAR_80 policy_version
        CHAR_32 id PK
        DATETIME created_at
        CHAR_32 patient_id
    }
    glucose_readings {
        CHAR_32 observation_id PK
        CHAR_32 sensor_id
    }
    individual_belief_updates {
        CHAR_32 belief_id
        CHAR_32 observation_id
        JSON posterior
        CHAR_32 id PK
        DATETIME created_at
    }
    lab_results {
        CHAR_32 observation_id PK
        BOOLEAN fasting
        VARCHAR_100 specimen_id
        VARCHAR_200 methodology
        FLOAT reference_low
        FLOAT reference_high
    }
    learning_members {
        CHAR_32 snapshot_id PK
        CHAR_32 patient_id PK
        CHAR_32 research_consent_id
        JSON measurement_ids
    }
    meal_challenges {
        CHAR_32 protocol_id
        CHAR_32 episode_id
        DATETIME scheduled_for
        VARCHAR_30 status
        CHAR_32 authorized_by
        JSON eligibility_review
        CHAR_32 meal_id
        JSON conditions
        CHAR_32 id PK
        DATETIME created_at
        CHAR_32 patient_id
    }
    meal_items {
        CHAR_32 meal_id
        CHAR_32 food_id
        FLOAT grams
        CHAR_32 id PK
        DATETIME created_at
    }
    meal_response_records {
        CHAR_32 meal_id
        VARCHAR_100 convention
        VARCHAR_40 engine_version
        VARCHAR_40 status
        FLOAT iauc_positive
        VARCHAR_4 quality_grade
        VARCHAR_64 fingerprint
        JSON composition
        JSON response
        JSON context
        VARCHAR_64 input_sha256
        CHAR_32 id PK
        DATETIME created_at
        CHAR_32 patient_id
    }
    microbiome_features {
        CHAR_32 sample_id
        VARCHAR_30 kind
        VARCHAR_500 name
        FLOAT abundance
        VARCHAR_40 unit
        CHAR_32 id PK
        DATETIME created_at
    }
    model_deployments {
        CHAR_32 org_id
        VARCHAR_80 slot
        CHAR_32 candidate_id
        CHAR_32 previous_id
        CHAR_32 actor_id
        VARCHAR_30 mode
        BOOLEAN active
        CHAR_32 id PK
        DATETIME created_at
    }
    model_drift_events {
        CHAR_32 org_id
        CHAR_32 candidate_id
        JSON result
        CHAR_32 id PK
        DATETIME created_at
    }
    neuro_recordings {
        VARCHAR_40 modality
        DATETIME measured_at
        VARCHAR_60 timezone
        JSON device
        JSON protocol
        JSON quality
        JSON provenance
        JSON features
        CHAR_32 raw_upload_id
        VARCHAR_100 processing_version
        VARCHAR_40 validation_status
        CHAR_32 reviewed_by
        CHAR_32 id PK
        DATETIME created_at
        CHAR_32 patient_id
    }
    outcomes {
        CHAR_32 treatment_id
        CHAR_32 observation_id
        VARCHAR_30 period
        CHAR_32 id PK
        DATETIME created_at
        CHAR_32 patient_id
    }
    payment_attempts {
        CHAR_32 checkout_id
        VARCHAR_30 provider
        VARCHAR_150 session_id
        VARCHAR_150 subscription_id
        VARCHAR_150 payment_intent_id
        TEXT url
        CHAR_32 id PK
        DATETIME created_at
        CHAR_32 patient_id
    }
    pilot_visits {
        CHAR_32 enrollment_id
        INTEGER week
        INTEGER revision
        DATETIME measured_at
        VARCHAR_60 timezone
        JSON details
        CHAR_32 actor_id
        CHAR_32 id PK
        DATETIME created_at
        CHAR_32 patient_id
    }
    predictions {
        CHAR_32 model_id
        CHAR_32 meal_id
        VARCHAR_40 mode
        JSON result
        CHAR_32 id PK
        DATETIME created_at
        CHAR_32 patient_id
    }
    research_recommendations {
        CHAR_32 author_id
        CHAR_32 run_id
        JSON content
        VARCHAR_30 status
        CHAR_32 reviewed_by
        CHAR_32 id PK
        DATETIME created_at
        CHAR_32 patient_id
    }
    appointment_requests {
        VARCHAR_40 kind
        DATETIME preferred_at
        VARCHAR_60 timezone
        VARCHAR_30 status
        DATETIME confirmed_at
        CHAR_32 clinician_id
        CHAR_32 order_id
        TEXT note
        INTEGER version
        CHAR_32 id PK
        DATETIME created_at
        CHAR_32 patient_id
    }
    diagnostic_order_events {
        CHAR_32 order_id
        CHAR_32 actor_id
        VARCHAR_40 state
        TEXT note
        CHAR_32 id PK
        DATETIME created_at
        CHAR_32 patient_id
    }
    meal_start_confirmations {
        DATETIME server_received_at
        DATETIME reported_start_at
        DATETIME device_recorded_at
        VARCHAR_30 capture_mode
        JSON photo
        CHAR_32 challenge_id
        CHAR_32 meal_id
        CHAR_32 recorded_by
        DATETIME supervised_start_at
        CHAR_32 supervised_by
        DATETIME supervised_recorded_at
        VARCHAR_30 supervision_mode
        CHAR_32 supersedes_id
        TEXT correction_reason
        CHAR_32 id PK
        DATETIME created_at
        CHAR_32 patient_id
    }
    organizations ||--o{ care_sites : org_id
    evidence_studies ||--o{ evidence_estimates : study_id
    foods ||--o{ nutrients : food_id
    organizations ||--o{ recipes : org_id
    organizations ||--o{ research_cohorts : org_id
    research_datasets ||--o{ research_cohorts : dataset_id
    organizations ||--o{ users : org_id
    users ||--o{ action_tokens : user_id
    organizations ||--o{ audit_checkpoints : org_id
    users ||--o{ audit_checkpoints : actor_id
    users ||--o{ learning_snapshots : actor_id
    organizations ||--o{ learning_snapshots : org_id
    users ||--o{ meal_challenge_protocols : created_by
    organizations ||--o{ meal_challenge_protocols : org_id
    users ||--o{ model_versions : approved_by
    users ||--o{ patients : user_id
    organizations ||--o{ patients : org_id
    users ||--o{ pilot_protocols : owner_id
    organizations ||--o{ pilot_protocols : org_id
    foods ||--o{ recipe_ingredients : food_id
    recipes ||--o{ recipe_ingredients : recipe_id
    users ||--o{ recipe_profiles : reviewed_by
    recipes ||--o{ recipe_profiles : recipe_id
    users ||--o{ sessions : user_id
    patients ||--o{ adaptive_meal_states : patient_id
    patients ||--o{ analyses : patient_id
    patients ||--o{ assessments : patient_id
    users ||--o{ assignments : clinician_id
    patients ||--o{ assignments : patient_id
    patients ||--o{ audit_logs : patient_id
    users ||--o{ audit_logs : actor_id
    organizations ||--o{ audit_logs : org_id
    brain_formulations ||--o{ brain_formulations : supersedes_id
    users ||--o{ brain_formulations : author_id
    patients ||--o{ brain_formulations : patient_id
    users ||--o{ care_diary : reviewed_by
    patients ||--o{ care_diary : patient_id
    care_diary ||--o{ care_diary : supersedes_id
    patients ||--o{ care_episodes : patient_id
    users ||--o{ care_episodes : owner_id
    care_sites ||--o{ care_referrals : site_id
    patients ||--o{ care_referrals : patient_id
    organizations ||--o{ care_referrals : source_org_id
    users ||--o{ care_referrals : accepted_by
    patients ||--o{ commerce_checkouts : patient_id
    commerce_offers ||--o{ commerce_checkouts : offer_id
    users ||--o{ consents : actor_id
    patients ||--o{ consents : patient_id
    patients ||--o{ individual_bayesian_beliefs : patient_id
    users ||--o{ individual_bayesian_beliefs : clinician_id
    patients ||--o{ individual_calibrations : patient_id
    users ||--o{ individual_calibrations : created_by
    individual_calibrations ||--o{ individual_calibrations : supersedes_id
    patients ||--o{ jobs : patient_id
    learning_snapshots ||--o{ learning_candidates : snapshot_id
    organizations ||--o{ learning_candidates : org_id
    users ||--o{ learning_candidates : approved_by
    patients ||--o{ meals : patient_id
    meals ||--o{ meals : supersedes_id
    users ||--o{ medical_history : verified_by
    patients ||--o{ medical_history : patient_id
    users ||--o{ medications : verified_by
    patients ||--o{ medications : patient_id
    patients ||--o{ microbiome_samples : patient_id
    patients ||--o{ n_of_1_experiments : patient_id
    users ||--o{ n_of_1_experiments : clinician_id
    nutrition_plans ||--o{ nutrition_plans : supersedes_id
    users ||--o{ nutrition_plans : created_by
    patients ||--o{ nutrition_plans : patient_id
    observations ||--o{ observations : supersedes_id
    patients ||--o{ observations : patient_id
    users ||--o{ onboarding : verified_by
    patients ||--o{ onboarding : patient_id
    pilot_protocols ||--o{ pilot_enrollments : protocol_id
    patients ||--o{ pilot_enrollments : patient_id
    users ||--o{ prospective_meal_analyses : actor_id
    patients ||--o{ prospective_meal_analyses : patient_id
    patients ||--o{ research_hypotheses : patient_id
    research_hypotheses ||--o{ research_hypotheses : supersedes_id
    users ||--o{ research_hypotheses : author_id
    research_cohorts ||--o{ research_runs : cohort_id
    patients ||--o{ research_runs : patient_id
    organizations ||--o{ research_runs : org_id
    users ||--o{ research_runs : actor_id
    patients ||--o{ sensors : patient_id
    users ||--o{ study_periods : recorded_by
    patients ||--o{ study_periods : patient_id
    study_periods ||--o{ study_periods : supersedes_id
    users ||--o{ treatments : clinician_id
    patients ||--o{ treatments : patient_id
    patients ||--o{ uploads : patient_id
    meals ||--o{ adaptive_meal_updates : meal_id
    adaptive_meal_states ||--o{ adaptive_meal_updates : state_id
    patients ||--o{ care_episode_events : patient_id
    users ||--o{ care_episode_events : actor_id
    care_episodes ||--o{ care_episode_events : episode_id
    observations ||--o{ care_lab_reviews : observation_id
    users ||--o{ care_lab_reviews : reviewer_id
    patients ||--o{ care_lab_reviews : patient_id
    nutrition_plans ||--o{ clinical_approvals : plan_id
    users ||--o{ clinical_approvals : clinician_id
    commerce_checkouts ||--o{ commerce_entitlements : checkout_id
    patients ||--o{ commerce_entitlements : patient_id
    commerce_checkouts ||--o{ commerce_invoices : checkout_id
    patients ||--o{ commerce_invoices : patient_id
    users ||--o{ diagnostic_orders : authorized_by
    patients ||--o{ diagnostic_orders : patient_id
    commerce_offers ||--o{ diagnostic_orders : offer_id
    commerce_checkouts ||--o{ diagnostic_orders : checkout_id
    users ||--o{ escalations : acknowledged_by
    patients ||--o{ escalations : patient_id
    assessments ||--o{ escalations : assessment_id
    sensors ||--o{ glucose_readings : sensor_id
    observations ||--o{ glucose_readings : observation_id
    individual_bayesian_beliefs ||--o{ individual_belief_updates : belief_id
    observations ||--o{ individual_belief_updates : observation_id
    observations ||--o{ lab_results : observation_id
    consents ||--o{ learning_members : research_consent_id
    learning_snapshots ||--o{ learning_members : snapshot_id
    patients ||--o{ learning_members : patient_id
    patients ||--o{ meal_challenges : patient_id
    users ||--o{ meal_challenges : authorized_by
    meals ||--o{ meal_challenges : meal_id
    care_episodes ||--o{ meal_challenges : episode_id
    meal_challenge_protocols ||--o{ meal_challenges : protocol_id
    meals ||--o{ meal_items : meal_id
    foods ||--o{ meal_items : food_id
    meals ||--o{ meal_response_records : meal_id
    patients ||--o{ meal_response_records : patient_id
    microbiome_samples ||--o{ microbiome_features : sample_id
    users ||--o{ model_deployments : actor_id
    learning_candidates ||--o{ model_deployments : previous_id
    organizations ||--o{ model_deployments : org_id
    learning_candidates ||--o{ model_deployments : candidate_id
    learning_candidates ||--o{ model_drift_events : candidate_id
    organizations ||--o{ model_drift_events : org_id
    uploads ||--o{ neuro_recordings : raw_upload_id
    users ||--o{ neuro_recordings : reviewed_by
    patients ||--o{ neuro_recordings : patient_id
    observations ||--o{ outcomes : observation_id
    treatments ||--o{ outcomes : treatment_id
    patients ||--o{ outcomes : patient_id
    commerce_checkouts ||--o{ payment_attempts : checkout_id
    patients ||--o{ payment_attempts : patient_id
    patients ||--o{ pilot_visits : patient_id
    users ||--o{ pilot_visits : actor_id
    pilot_enrollments ||--o{ pilot_visits : enrollment_id
    meals ||--o{ predictions : meal_id
    model_versions ||--o{ predictions : model_id
    patients ||--o{ predictions : patient_id
    research_runs ||--o{ research_recommendations : run_id
    users ||--o{ research_recommendations : reviewed_by
    users ||--o{ research_recommendations : author_id
    patients ||--o{ research_recommendations : patient_id
    users ||--o{ appointment_requests : clinician_id
    patients ||--o{ appointment_requests : patient_id
    diagnostic_orders ||--o{ appointment_requests : order_id
    users ||--o{ diagnostic_order_events : actor_id
    patients ||--o{ diagnostic_order_events : patient_id
    diagnostic_orders ||--o{ diagnostic_order_events : order_id
    users ||--o{ meal_start_confirmations : recorded_by
    users ||--o{ meal_start_confirmations : supervised_by
    patients ||--o{ meal_start_confirmations : patient_id
    meal_challenges ||--o{ meal_start_confirmations : challenge_id
    meals ||--o{ meal_start_confirmations : meal_id
    meal_start_confirmations ||--o{ meal_start_confirmations : supersedes_id
```
