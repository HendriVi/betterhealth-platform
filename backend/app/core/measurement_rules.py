"""Canonical code/unit contracts used by scientific feature extraction."""

RULES = {
    "sleep_hours": ("h", 0, 24),
    "sleep_fragmentation": ("count", 0, 1000),
    "steps": ("count", 0, 200000),
    "activity_minutes": ("min", 0, 1440),
    "resting_heart_rate": ("bpm", 10, 300),
    "hrv_rmssd": ("ms", 0, 1000),
    "hrv_sdnn": ("ms", 0, 1000),
    "height_cm": ("cm", 50, 260),
    "weight_kg": ("kg", 20, 500),
    "waist_cm": ("cm", 20, 300),
    "bmi": ("kg/m2", 5, 150),
    "glucose": ("mmol/L", 1.5, 35),
}


def validate_measurement(code, value, unit):
    if code in RULES:
        canonical, low, high = RULES[code]
        if unit != canonical or not low <= value <= high:
            raise ValueError(
                "Measurement code requires canonical unit and plausible bounds: " + code
            )
