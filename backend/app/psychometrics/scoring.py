EMA_FIELDS = {
    "mood",
    "energy",
    "fatigue",
    "anxiety",
    "stress",
    "rumination",
    "concentration",
    "clarity",
    "motivation",
    "recovery",
    "sleep_quality",
}
SPECS = {
    "PHQ-9": (9, 3, []),
    "GAD-7": (7, 3, []),
    "PSS-10": (10, 4, [4, 5, 7, 8]),
    "ISI": (7, 4, []),
}


def score(instrument, responses, conditions):
    if instrument == "EMA":
        if set(responses) != EMA_FIELDS or any(v < 0 or v > 10 for v in responses.values()):
            raise ValueError("EMA requires all 11 anchored 0–10 items")
        if conditions.get("scale_version") != "ema-0-10-v1":
            raise ValueError("Consistent scale anchors/version required")
        return None, False
    if instrument == "cognition":
        if (
            not {"methodology", "practice_count", "device", "completion_conditions"}
            <= conditions.keys()
        ):
            raise ValueError("Cognitive methodology and practice context required")
        return None, False
    n, upper, reverse = SPECS[instrument]
    if set(responses) != {str(i) for i in range(1, n + 1)}:
        raise ValueError("All numbered instrument items required")
    if any(v != int(v) or not 0 <= v <= upper for v in responses.values()):
        raise ValueError("Invalid instrument response")
    total = sum(upper - v if int(k) in reverse else v for k, v in responses.items())
    return total, instrument == "PHQ-9" and responses["9"] > 0
