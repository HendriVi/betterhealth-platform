"""Meal-start timing provenance: verified versus self-reported times (`meal-timing-v1`).

Rules are fixed and descriptive. Meal times are never changed automatically: a classification
only states how a time is known. Tolerances are design choices, not validated thresholds.
"""

from __future__ import annotations

from datetime import datetime, timedelta
from typing import Any

TIMING_VERSION = "meal-timing-v1"
REALTIME_TOLERANCE = timedelta(minutes=5)  # report vs server receipt for a real-time confirmation
PHOTO_TOLERANCE = timedelta(minutes=10)  # photo capture vs reported start
DELAYED_UPLOAD = timedelta(minutes=5)  # device record -> server receipt
LATE_MEAL_LOG = timedelta(minutes=30)  # meal log created this long after the stated start
MAX_FUTURE = timedelta(minutes=2)  # client times may not lead the server clock by more
MAX_OFFLINE_AGE = timedelta(days=14)  # oldest offline confirmation accepted

VERIFIED_SUPERVISED = "verified_supervised"
VERIFIED_SERVER = "verified_server_receipt"
PHOTO_CORROBORATED = "self_reported_photo_corroborated"
SELF_REPORTED = "self_reported"
MEAL_LOG_ONLY = "self_reported_meal_log_only"

DEFINITIONS = {
    VERIFIED_SUPERVISED: "Start observed and recorded by staff (in person or video call).",
    VERIFIED_SERVER: "Confirmed in real time: the server received the confirmation within "
    "5 min of the reported start.",
    PHOTO_CORROBORATED: "Self-reported start with a photo capture time within 10 min. Photo "
    "metadata comes from the device and is not independently verified.",
    SELF_REPORTED: "Self-reported start (offline, delayed or uncorroborated confirmation).",
    MEAL_LOG_ONLY: "Only the meal log's stated time; no start-of-meal confirmation.",
}
VERIFIED = (VERIFIED_SUPERVISED, VERIFIED_SERVER)


def minutes(delta: timedelta) -> float:
    return round(delta.total_seconds() / 60, 1)


def validate_client_times(server_now: datetime, *times: datetime | None) -> list[str]:
    """Problems that make a confirmation unacceptable (returned, not raised)."""
    problems = []
    for t in times:
        if t is None:
            continue
        if t - server_now > MAX_FUTURE:
            problems.append("time is in the future relative to the server clock")
        if server_now - t > MAX_OFFLINE_AGE:
            problems.append("time is older than the 14-day offline window")
    return sorted(set(problems))


def classify(confirmation) -> dict[str, Any]:
    """Verification class, reference start time and flags for one confirmation row."""
    c = confirmation
    flags: list[str] = []
    detail: dict[str, Any] = {}
    if c.device_recorded_at is not None:
        lag = c.server_received_at - c.device_recorded_at
        detail["upload_delay_minutes"] = minutes(lag)
        if lag > DELAYED_UPLOAD:
            flags.append("delayed_upload")
    photo_at = (c.photo or {}).get("captured_at")
    if photo_at:
        photo_dt = datetime.fromisoformat(photo_at)
        gap = abs(photo_dt - c.reported_start_at)
        detail["photo_minus_reported_minutes"] = minutes(photo_dt - c.reported_start_at)
        if gap > PHOTO_TOLERANCE:
            flags.append("photo_time_conflict")
    if c.supervised_start_at is not None:
        diff = c.reported_start_at - c.supervised_start_at
        detail["reported_minus_supervised_minutes"] = minutes(diff)
        if abs(diff) > PHOTO_TOLERANCE:
            flags.append("reported_differs_from_supervised")
        return {
            "class": VERIFIED_SUPERVISED,
            "reference_start_at": c.supervised_start_at.isoformat(),
            "flags": flags,
            **detail,
        }
    receipt_gap = abs(c.server_received_at - c.reported_start_at)
    detail["receipt_minus_reported_minutes"] = minutes(c.server_received_at - c.reported_start_at)
    if c.capture_mode == "realtime" and receipt_gap <= REALTIME_TOLERANCE:
        cls = VERIFIED_SERVER
    elif photo_at and "photo_time_conflict" not in flags:
        cls = PHOTO_CORROBORATED
    else:
        cls = SELF_REPORTED
    return {
        "class": cls,
        "reference_start_at": c.reported_start_at.isoformat(),
        "flags": flags,
        **detail,
    }


def meal_timing(meal, confirmation=None) -> dict[str, Any]:
    """Timing provenance of a logged meal, from its confirmation if one is linked."""
    logged_delay = meal.created_at - meal.consumed_at if meal.created_at else None
    out: dict[str, Any] = {
        "version": TIMING_VERSION,
        "logged_at_minus_stated_minutes": minutes(logged_delay) if logged_delay else None,
    }
    if confirmation is None:
        flags = ["logged_late"] if logged_delay and logged_delay > LATE_MEAL_LOG else []
        return {
            **out,
            "class": MEAL_LOG_ONLY,
            "verified": False,
            "reference_start_at": meal.consumed_at.isoformat(),
            "flags": flags,
            "confirmation_id": None,
        }
    c = classify(confirmation)
    stated_vs_reference = meal.consumed_at - datetime.fromisoformat(c["reference_start_at"])
    flags = list(c["flags"])
    if abs(stated_vs_reference) > PHOTO_TOLERANCE:
        flags.append("meal_log_time_differs_from_confirmation")
    return {
        **out,
        **c,
        "flags": flags,
        "verified": c["class"] in VERIFIED,
        "meal_stated_minus_reference_minutes": minutes(stated_vs_reference),
        "confirmation_id": str(confirmation.id),
    }


def active_confirmations(rows) -> list:
    """Rows not superseded by a later correction."""
    superseded = {r.supersedes_id for r in rows if r.supersedes_id}
    return [r for r in rows if r.id not in superseded]


def meal_chain_ids(meal, meals_by_id) -> set:
    """A meal and the meals it (transitively) corrects, so links survive meal corrections."""
    ids, current = set(), meal
    while current is not None and current.id not in ids:
        ids.add(current.id)
        current = meals_by_id.get(current.supersedes_id) if current.supersedes_id else None
    return ids
