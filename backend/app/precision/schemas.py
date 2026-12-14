from datetime import datetime
from typing import Literal
from uuid import UUID

from app.schemas.inputs import ItemInput, Strict
from pydantic import ConfigDict, Field, field_validator


def _aware(v):
    if v is not None and v.tzinfo is None:
        raise ValueError("UTC offset required")
    return v


class ProtocolInput(Strict):
    model_config = ConfigDict(
        json_schema_extra={
            "examples": [
                {
                    "key": "white-bread-50g",
                    "name": "White bread, 50 g available carbohydrate",
                    "items": [{"food_id": "3fa85f64-5717-4562-b3fc-2c963f66afa6", "grams": 100}],
                    "instructions": "After an overnight fast of at least 8 hours; no food or strenuous activity for 2 hours afterwards.",
                    "eligibility": {
                        "contraindicated_allergens": ["gluten"],
                        "excluded_medication_categories": ["insulin"],
                        "required_confirmations": ["not_pregnant"],
                    },
                    "target_repeats": 2,
                }
            ]
        }
    )

    key: str = Field(min_length=2, max_length=80, pattern=r"^[a-z0-9\-]+$")
    name: str = Field(min_length=3, max_length=200)
    items: list[ItemInput] = Field(min_length=1, max_length=10)
    instructions: str = Field(min_length=20, max_length=4000)
    eligibility: dict = Field(default_factory=dict)
    recording_requirements: dict = Field(default_factory=dict)
    target_repeats: int = Field(default=2, ge=1, le=6)
    repeatability_criteria: dict = Field(default_factory=dict)


class ChallengeInput(Strict):
    model_config = ConfigDict(
        json_schema_extra={
            "examples": [
                {
                    "protocol_id": "3fa85f64-5717-4562-b3fc-2c963f66afa6",
                    "scheduled_for": "2026-03-03T07:30:00+01:00",
                    "conditions": {"not_pregnant": True},
                    "clinical_authorization": "Eligibility reviewed by assigned clinician",
                }
            ]
        }
    )

    protocol_id: UUID
    scheduled_for: datetime
    episode_id: UUID | None = None
    conditions: dict = Field(default_factory=dict)
    clinical_authorization: str = Field(min_length=10, max_length=500)

    @field_validator("scheduled_for")
    @classmethod
    def aware(cls, v):
        return _aware(v)


class ChallengeRecord(Strict):
    meal_id: UUID
    conditions: dict = Field(default_factory=dict)


class ChallengeInvalidate(Strict):
    reason: str = Field(min_length=5, max_length=1000)


class ProposedMeal(Strict):
    label: str = Field(min_length=1, max_length=120)
    items: list[ItemInput] = Field(min_length=1, max_length=40)
    preparation: str = Field(default="", max_length=500)


class ProspectiveInput(Strict):
    model_config = ConfigDict(
        json_schema_extra={
            "examples": [
                {
                    "alternatives": [
                        {
                            "label": "Bread and jam",
                            "items": [
                                {"food_id": "3fa85f64-5717-4562-b3fc-2c963f66afa6", "grams": 80}
                            ],
                            "preparation": "toasted",
                        },
                        {
                            "label": "Lentil salad",
                            "items": [
                                {"food_id": "3fa85f64-5717-4562-b3fc-2c963f66afa6", "grams": 250}
                            ],
                        },
                    ],
                    "planned_at": "2026-03-10T08:00:00+01:00",
                    "timezone": "Europe/Zurich",
                    "mode": "descriptive",
                    "include_substitutions": True,
                }
            ]
        }
    )

    alternatives: list[ProposedMeal] = Field(min_length=1, max_length=6)
    planned_at: datetime | None = None
    timezone: str = "UTC"
    mode: Literal["descriptive", "experimental"] = "descriptive"
    include_substitutions: bool = True

    @field_validator("planned_at")
    @classmethod
    def aware(cls, v):
        return _aware(v)


class RecipeProfileInput(Strict):
    meal_types: list[Literal["breakfast", "lunch", "dinner", "snack"]] = Field(min_length=1)
    prep_minutes: int | None = Field(default=None, ge=0, le=600)
    tags: list[str] = Field(default_factory=list, max_length=30)
    cuisine: str | None = Field(default=None, max_length=80)


class WeeklyPlanInput(Strict):
    model_config = ConfigDict(
        json_schema_extra={
            "examples": [
                {
                    "mode": "B",
                    "days": 7,
                    "energy_min": 1700,
                    "energy_max": 2300,
                    "protein_min": 70,
                    "fiber_min": 25,
                    "carb_max": 250,
                    "excluded_allergens": ["peanut"],
                    "max_recipe_repeats_per_week": 2,
                    "max_prep_minutes_per_day": 60,
                    "strategy": "maintenance",
                    "medication_acknowledgements": ["sglt2_inhibitor"],
                }
            ]
        }
    )

    mode: Literal["A", "B", "C"] = "A"
    include_variable_observed_responses: bool = False
    days: int = Field(default=7, ge=1, le=7)
    include_snack: bool = False
    energy_min: float = Field(ge=800, le=6000)
    energy_max: float = Field(ge=800, le=7000)
    protein_min: float = Field(ge=0)
    fiber_min: float = Field(ge=0)
    carb_max: float | None = Field(default=None, ge=0)
    nutrient_bounds: dict[str, tuple[float, float]] = Field(default_factory=dict)
    excluded_allergens: list[str] = Field(default_factory=list)
    excluded_recipe_ids: list[UUID] = Field(default_factory=list)
    required_tags: list[str] = Field(default_factory=list)
    max_recipe_repeats_per_week: int = Field(default=2, ge=1, le=7)
    max_prep_minutes_per_day: int | None = Field(default=None, ge=0)
    budget_per_day: float | None = Field(default=None, ge=0)
    strategy: Literal[
        "mediterranean", "maintenance", "higher_protein", "low_carbohydrate", "ketogenic"
    ] = "maintenance"
    ketogenic_authorization: str | None = None
    clinical_safety_constraints: dict = Field(default_factory=dict)
    medication_acknowledgements: list[str] = Field(default_factory=list)
    research_authorization: str | None = None
    supersedes_id: UUID | None = None
    # Mode C only: which experimental model supplies recipe estimates. "calibration" = the
    # patient's fitted calibration (default); "zeevi-prototype" = the pooled CatBoost prototype.
    response_model: Literal["calibration", "zeevi-prototype"] = "calibration"

    @field_validator("energy_max")
    @classmethod
    def ordered(cls, v, info):
        if "energy_min" in info.data and v < info.data["energy_min"]:
            raise ValueError("energy_max must be at least energy_min")
        return v


class CalibrationInput(Strict):
    model_config = ConfigDict(
        json_schema_extra={
            "examples": [
                {
                    "method": "random-slopes-eb-v1",
                    "research_reference": "Ethics-approved protocol reference",
                }
            ]
        }
    )

    method: Literal["random-slopes-eb-v1", "ridge-to-population-v1", "individual-only-v1"] = (
        "random-slopes-eb-v1"
    )
    research_reference: str = Field(min_length=10, max_length=500)
    # Default off: excluding low-confidence meals did not improve individual learning on Duke,
    # BUT or CGMacros (metabolic-intelligence results, section 5); it remains available.
    exclude_low_timestamp_confidence: bool = False


class MetabolicPsychiatryInput(Strict):
    model_config = ConfigDict(
        json_schema_extra={
            "examples": [
                {
                    "pairs": [
                        ["sleep_hours", "glucose_daily_mean"],
                        ["glucose_time_above_7_8", "mood"],
                    ],
                    "lag_days": 1,
                }
            ]
        }
    )

    pairs: list[tuple[str, str]] = Field(min_length=1, max_length=12)
    lag_days: int = Field(default=1, ge=0, le=7)


class ProtocolDesignInput(Strict):
    """Overrides for the configurable 14-day calibration protocol (calibration-protocol-v1)."""

    model_config = ConfigDict(
        json_schema_extra={
            "examples": [
                {
                    "days": 14,
                    "reference_repeats": 2,
                    "contrast_carb_g": [15, 45, 75],
                    "include_mixed_macronutrient_contrast": True,
                    "spacing_instruction": True,
                }
            ]
        }
    )

    preset: Literal["default", "recommended"] = "default"
    days: int = Field(default=14, ge=7, le=28)
    warmup_days: int = Field(default=1, ge=0, le=3)
    reference_challenge_carb_g: float = Field(default=50.0, gt=0, le=150)
    reference_repeats: int = Field(default=2, ge=0, le=4)
    contrast_carb_g: list[float] = Field(default_factory=lambda: [15.0, 45.0, 75.0], max_length=8)
    include_mixed_macronutrient_contrast: bool = True
    habitual_logging: bool = True
    habitual_meals_per_day: int = Field(default=3, ge=0, le=8)
    habitual_logging_days: int | None = Field(default=None, ge=0, le=28)
    spacing_instruction: bool = True
    supervised_reference_repeats: int = Field(default=1, ge=0, le=4)
    max_structured_meals_per_day: int = Field(default=1, ge=1, le=2)


class PhotoMetadata(Strict):
    """Device-supplied photo metadata (not independently verified). No image is stored here."""

    captured_at: datetime
    sha256: str | None = Field(default=None, pattern="^[0-9a-f]{64}$")
    source: Literal["camera", "library"] = "camera"

    @field_validator("captured_at")
    @classmethod
    def aware(cls, v):
        return _aware(v)


class MealStartInput(Strict):
    model_config = ConfigDict(
        json_schema_extra={
            "examples": [
                {"capture_mode": "realtime", "photo": {"captured_at": "2026-03-03T07:31:10+01:00"}},
                {
                    "capture_mode": "offline_queue",
                    "reported_start_at": "2026-03-03T07:30:00+01:00",
                    "device_recorded_at": "2026-03-03T07:30:05+01:00",
                },
            ]
        }
    )
    capture_mode: Literal["realtime", "offline_queue"] = "realtime"
    reported_start_at: datetime | None = None  # realtime default: the server receipt time
    device_recorded_at: datetime | None = None
    photo: PhotoMetadata | None = None
    challenge_id: UUID | None = None
    meal_id: UUID | None = None

    @field_validator("reported_start_at", "device_recorded_at")
    @classmethod
    def aware(cls, v):
        return _aware(v)


class SupervisedStartInput(Strict):
    observed_start_at: datetime
    mode: Literal["in_person", "video_call"]
    confirmation_id: UUID | None = None  # attach to an existing confirmation
    challenge_id: UUID | None = None
    meal_id: UUID | None = None

    @field_validator("observed_start_at")
    @classmethod
    def aware(cls, v):
        return _aware(v)


class MealStartLink(Strict):
    meal_id: UUID


class MealStartCorrection(Strict):
    reported_start_at: datetime
    reason: str = Field(min_length=3, max_length=500)

    @field_validator("reported_start_at")
    @classmethod
    def aware(cls, v):
        return _aware(v)


class StudyPeriodInput(Strict):
    study_key: str = Field(pattern="^[a-z0-9][a-z0-9-]{2,79}$")
    phase: Literal["calibration", "intervention", "evaluation", "follow_up"]
    starts_at: datetime
    ends_at: datetime
    arm: str | None = Field(default=None, max_length=40)
    protocol_preset: Literal["default", "recommended"] | None = None
    supersedes_id: UUID | None = None

    @field_validator("starts_at", "ends_at")
    @classmethod
    def aware(cls, v):
        return _aware(v)


class GlucoseProposedMeal(Strict):
    key: str = Field(min_length=1, max_length=80)
    recipe_id: UUID | None = None
    servings: float = Field(default=1.0, gt=0, le=10)
    nutrients: dict[str, float] = Field(default_factory=dict)
    hour: float | None = Field(default=None, ge=0, lt=24)
    consumed_at: datetime | None = None
    timezone: str = "UTC"

    @field_validator("consumed_at")
    @classmethod
    def aware(cls, v):
        return _aware(v)


class GlucoseResponsePredictionInput(Strict):
    """Experimental: predicted 2-h glucose response of proposed (not eaten) meals."""

    model_config = ConfigDict(
        json_schema_extra={
            "examples": [
                {
                    "research_authorization": "Ethics-approved protocol reference",
                    "meals": [
                        {
                            "key": "oats",
                            "nutrients": {
                                "energy": 380,
                                "carbohydrate": 60,
                                "protein": 14,
                                "fat": 8,
                                "fiber": 8,
                            },
                            "hour": 8,
                        },
                        {
                            "key": "recipe",
                            "recipe_id": "3fa85f64-5717-4562-b3fc-2c963f66afa6",
                            "hour": 12.5,
                        },
                    ],
                }
            ]
        }
    )

    research_authorization: str = Field(min_length=3, max_length=200)
    meals: list[GlucoseProposedMeal] = Field(min_length=1, max_length=50)
    rank: bool = False
