from datetime import datetime
from typing import Annotated, Literal
from uuid import UUID
from zoneinfo import ZoneInfo

from pydantic import BaseModel, ConfigDict, EmailStr, Field, field_validator


class Strict(BaseModel):
    model_config = ConfigDict(extra="forbid", allow_inf_nan=False)


class Timed(Strict):
    measured_at: datetime
    timezone: str = "UTC"
    source: str = Field(min_length=1, max_length=100)
    quality: Literal[
        "unverified", "self_reported", "measured", "clinician_verified", "synthetic"
    ] = "unverified"
    provenance: dict = Field(min_length=1)

    @field_validator("measured_at")
    @classmethod
    def aware(cls, v):
        if v.tzinfo is None:
            raise ValueError(
                "Timestamp must include UTC offset; preserve original timezone separately"
            )
        return v

    @field_validator("timezone")
    @classmethod
    def zone(cls, v):
        try:
            ZoneInfo(v)
        except (KeyError, ValueError):
            raise ValueError("Valid IANA timezone required") from None
        return v


class Login(Strict):
    email: EmailStr
    password: str
    otp: str | None = None


class TokenInput(Strict):
    token: str


class Invitation(Strict):
    email: EmailStr
    role: Literal["clinician", "dietitian", "patient", "researcher"]
    patient_id: UUID | None = None


class AcceptInvitation(Strict):
    token: str
    password: str = Field(min_length=12, max_length=128)


class PatientInput(Strict):
    label: str = Field(min_length=1, max_length=200)
    age: int = Field(ge=18, le=120)
    sex: str
    synthetic: bool = False


class ConsentInput(Strict):
    kind: Literal["data_processing", "research"]
    granted: bool
    version: str = Field(min_length=1, max_length=40)


class OnboardingInput(Strict):
    height_cm: float = Field(gt=50, lt=260)
    weight_kg: float = Field(gt=20, lt=500)
    waist_cm: float | None = Field(default=None, gt=20, lt=300)
    physiological_characteristics: dict = Field(default_factory=dict)
    medical_history: list[str] = Field(default_factory=list)
    psychiatric_history: list[str] = Field(default_factory=list)
    medications: list[str] = Field(default_factory=list)
    supplements: list[str] = Field(default_factory=list)
    allergies: list[str] = Field(default_factory=list)
    intolerances: list[str] = Field(default_factory=list)
    restrictions: list[str] = Field(default_factory=list)
    preferences: list[str] = Field(default_factory=list)
    sleep_hours: float = Field(ge=0, le=24)
    activity: str
    symptoms: list[str]
    goals: list[str] = Field(min_length=1)
    diagnoses: list[str] = Field(default_factory=list)
    contraindications: list[str] = Field(default_factory=list)


class ObservationInput(Timed):
    code: str = Field(min_length=1, max_length=100)
    value: float
    unit: str = Field(min_length=1, max_length=40)
    external_id: str | None = Field(default=None, max_length=64)
    details: dict = Field(default_factory=dict)
    supersedes_id: UUID | None = None


class ImportCSV(Strict):
    provider: Literal["generic", "libreview", "dexcom", "nightscout"] = "generic"
    content: str = Field(max_length=8_000_000)
    unit: Literal["mmol/L", "mg/dL"]
    timezone: str = "UTC"
    timestamp_format: str | None = None


class NutrientInput(Strict):
    code: str
    per_100g: float = Field(ge=0)
    unit: str

    @field_validator("unit")
    @classmethod
    def nonempty_unit(cls, value, info):
        expected = {
            "energy": "kcal",
            "carbohydrate": "g",
            "protein": "g",
            "fat": "g",
            "fiber": "g",
            "sugar": "g",
        }
        if info.data.get("code") in expected and value != expected[info.data["code"]]:
            raise ValueError("Explicit canonical nutrient unit required")
        return value


class FoodInput(Strict):
    name: str
    barcode: str | None = None
    source: str
    source_version: str
    source_record: dict
    license: str
    allergen_reviewed: bool = False
    allergens: list[str] = Field(default_factory=list)
    tags: list[str] = Field(default_factory=list)
    price_per_100g: float | None = Field(default=None, ge=0)
    nutrients: list[NutrientInput]


class ItemInput(Strict):
    food_id: UUID
    grams: float = Field(gt=0, le=10000)


class MealInput(Timed):
    items: list[ItemInput] = Field(min_length=1, max_length=100)
    preparation: str
    confirmed: bool = False
    supersedes_id: UUID | None = None


class RecipeInput(Strict):
    name: str
    servings: int = Field(ge=1)
    preparation: str
    items: list[ItemInput] = Field(min_length=1)


class LabInput(ObservationInput):
    fasting: bool = False
    specimen_id: str
    methodology: str
    reference_low: float | None = None
    reference_high: float | None = None


class MicrobiomeInput(Strict):
    collected_at: datetime
    timezone: str
    methodology: str
    database_version: str
    batch: str
    provenance: dict = Field(min_length=1)
    format: Literal["metaphlan", "humann", "generic"]
    content: str = Field(max_length=8_000_000)
    kind: Literal["species", "gene_family", "pathway", "alpha_diversity"]
    unit: Literal["percent", "relative", "RPK", "CPM", "index"]

    @field_validator("collected_at")
    @classmethod
    def aware(cls, v):
        if v.tzinfo is None:
            raise ValueError("Offset required")
        return v


class AssessmentInput(Strict):
    instrument: Literal["EMA", "PHQ-9", "GAD-7", "PSS-10", "ISI", "cognition"]
    version: str
    completed_at: datetime
    timezone: str = "UTC"
    responses: dict[str, Annotated[float, Field(allow_inf_nan=False)]]
    conditions: dict
    source: str

    @field_validator("completed_at")
    @classmethod
    def aware(cls, v):
        if v.tzinfo is None:
            raise ValueError("Offset required")
        return v


class SafetyConstraints(Strict):
    review_reference: str = Field(min_length=10)
    contraindications_reviewed: list[str] = Field(default_factory=list)
    excluded_food_ids: list[UUID] = Field(default_factory=list)
    nutrient_bounds: dict[str, tuple[float, float]] = Field(default_factory=dict)


class PlanInput(Strict):
    food_ids: list[UUID] = Field(min_length=1, max_length=200)
    strategy: Literal[
        "mediterranean",
        "low_carbohydrate",
        "ketogenic",
        "higher_protein",
        "maintenance",
        "unrestricted",
    ] = "maintenance"
    days: int = Field(default=1, ge=1, le=7)
    energy_min: float = Field(default=1800, ge=800, le=6000)
    energy_max: float = Field(default=2400, ge=800, le=7000)
    protein_min: float = Field(default=60, ge=0)
    fiber_min: float = Field(default=25, ge=0)
    carb_max: float | None = Field(default=None, ge=0)
    budget: float | None = Field(default=None, ge=0)
    nutrient_bounds: dict[str, tuple[float, float]] = Field(default_factory=dict)
    excluded_allergens: list[str] = Field(default_factory=list)
    required_tags: list[str] = Field(default_factory=list)
    ketogenic_authorization: str | None = None
    clinical_safety_constraints: dict = Field(default_factory=dict)
    supersedes_id: UUID | None = None

    @field_validator("clinical_safety_constraints")
    @classmethod
    def safety(cls, value):
        if not value:
            return {}
        return SafetyConstraints.model_validate(value).model_dump(mode="json")


class ApprovalInput(Strict):
    rationale: str = Field(min_length=10)


class AnalysisInput(Strict):
    x_code: str
    y_code: str
    lag_days: int = Field(default=0, ge=0, le=14)
    adjustment_codes: list[str] = Field(default_factory=list, max_length=5)


class TreatmentInput(Strict):
    kind: str
    started_at: datetime
    ended_at: datetime | None = None
    parameters: dict
    adherence: float | None = Field(default=None, ge=0, le=1)
    adverse_effects: str = ""

    @field_validator("started_at", "ended_at")
    @classmethod
    def aware(cls, v):
        if v is not None and v.tzinfo is None:
            raise ValueError("Offset required")
        return v
