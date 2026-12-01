import math


def glucose(value: float, unit: str) -> float:
    if not math.isfinite(value):
        raise ValueError("Non-finite measurement")
    if unit == "mg/dL":
        return value / 18.0182
    if unit == "mmol/L":
        return value
    raise ValueError("Ambiguous or unsupported glucose unit")


def convert(value: float, source: str, target: str) -> float:
    factors = {
        ("mg/dL", "mmol/L"): 1 / 18.0182,
        ("mmol/L", "mg/dL"): 18.0182,
        ("lb", "kg"): 0.45359237,
        ("inch", "cm"): 2.54,
        ("kJ", "kcal"): 1 / 4.184,
        ("mg", "g"): 0.001,
        ("g", "mg"): 1000,
        ("min", "h"): 1 / 60,
    }
    if not math.isfinite(value):
        raise ValueError("Non-finite measurement")
    if source == target:
        return value
    if (source, target) not in factors:
        raise ValueError("Explicit supported conversion required")
    return value * factors[source, target]


def homa_ir(glucose_value, glucose_unit, insulin, insulin_unit, fasting: bool):
    if not fasting or insulin_unit not in {"uIU/mL", "mIU/L"} or insulin <= 0:
        raise ValueError("Compatible fasting specimen and explicit insulin unit required")
    return glucose(glucose_value, glucose_unit) * insulin / 22.5
