"""Structured multi-day recipe planner (planner-v1). `optimizer.optimize` stays the baseline.

Hard constraints (never traded against response information): daily energy band, protein and
fiber minimums, carbohydrate maximum, clinician nutrient bounds, reviewed allergens, documented
allergy/intolerance/clinical exclusions, slot energy shares, preparation time, budget and
variety. Response information only orders otherwise-feasible solutions:

  A conventional     - no metabolic response information.
  B measured         - patient's own repeated measured whole-meal responses (n >= 2) as a
                       bounded secondary cost; unmeasured recipes get the neutral median cost.
                       A lower glucose excursion is not assumed to mean better overall health.
  C experimental     - experimental estimates; only with an explicit research authorization.

Whole recipes are the unit of measured response. Ingredient responses are never summed, since
mixed-meal responses are not additive.
"""

from __future__ import annotations

from collections import defaultdict
from statistics import median

from ortools.sat.python import cp_model

VERSION = "planner-v1"
SLOT_SHARES = {
    "breakfast": (0.15, 0.35),
    "lunch": (0.25, 0.45),
    "dinner": (0.25, 0.45),
    "snack": (0.0, 0.15),
}
QUARTERS = (2, 8)  # servings between 0.5 and 2.0 in quarter steps


def _required_codes(constraints):
    codes = {"energy", "protein", "fiber"} | set(constraints.get("nutrient_bounds", {}))
    if constraints.get("carb_max") is not None:
        codes.add("carbohydrate")
    return codes


def screen(recipes, constraints):
    """Return (eligible, excluded-with-reasons). Never repairs missing nutrient data."""
    required = _required_codes(constraints)
    excluded_allergens = {a.strip().casefold() for a in constraints.get("excluded_allergens", [])}
    excluded_ids = set(map(str, constraints.get("excluded_recipe_ids", [])))
    required_tags = set(constraints.get("required_tags", []))
    eligible, excluded = [], []
    for r in recipes:
        reasons = []
        if not r.get("allergen_reviewed"):
            reasons.append("allergen status not reviewed for every ingredient")
        if {a.casefold() for a in r.get("allergens", [])} & excluded_allergens:
            reasons.append("contains excluded allergen or intolerance")
        if str(r["id"]) in excluded_ids:
            reasons.append("clinician exclusion")
        if not required_tags <= set(r.get("tags", [])):
            reasons.append("missing required dietary tag")
        missing = sorted(c for c in required if r["nutrients"].get(c) is None)
        if missing:
            reasons.append("incomplete nutrient data: " + ", ".join(missing))
        if not set(r.get("meal_types", [])) & set(SLOT_SHARES):
            reasons.append("no meal slot assigned")
        if reasons:
            excluded.append({"recipe_id": str(r["id"]), "name": r["name"], "reasons": reasons})
        else:
            eligible.append(r)
    return eligible, excluded


def _response_costs(recipes, mode):
    """Costs from individual response evidence, plus the evidence class used per recipe.

    Mode B: measured whole-recipe responses (>= 2 repeats; the caller decides which evidence
    classes are admitted). Mode C: experimental estimates; where the model abstains, a measured
    response of the identical recipe is used instead (observed evidence, never extrapolated).
    """
    if mode == "A":
        return {}, {}
    known: dict[str, float] = {}
    used: dict[str, str] = {}
    for r in recipes:
        response = r.get("response") or {}
        measured = response.get("measured")
        if measured and measured.get("n", 0) >= 2 and measured.get("mean") is not None:
            observed = (float(measured["mean"]), measured.get("evidence_class", "observed"))
        else:
            observed = None
        experimental = response.get("experimental") if mode == "C" else None
        if experimental and experimental.get("estimate") is not None:
            known[str(r["id"])] = float(experimental["estimate"])
            used[str(r["id"])] = "experimental_prediction"
        elif observed:
            known[str(r["id"])], used[str(r["id"])] = observed
    if not known:
        return {}, {}
    neutral = median(known.values())
    spread = (max(known.values()) - min(known.values())) or 1.0
    costs = {str(r["id"]): (known.get(str(r["id"]), neutral) - neutral) / spread for r in recipes}
    return costs, used


def plan_week(
    recipes, constraints, mode="A", days=7, include_snack=False, research_authorization=None
):
    if mode not in {"A", "B", "C"}:
        raise ValueError("Unknown planning mode")
    if mode == "C" and not research_authorization:
        raise PermissionError("Mode C requires an explicit research authorization reference")
    eligible, excluded = screen(recipes, constraints)
    slots = ["breakfast", "lunch", "dinner"] + (["snack"] if include_snack else [])
    by_slot = {s: [r for r in eligible if s in r.get("meal_types", [])] for s in slots}
    for slot in ["breakfast", "lunch", "dinner"]:
        if not by_slot[slot]:
            return {
                "status": "infeasible",
                "reason": f"No eligible recipe for {slot}",
                "excluded_recipes": excluded,
                "version": VERSION,
            }
    m = cp_model.CpModel()
    x, s = {}, {}
    for d in range(days):
        for slot in slots:
            for r in by_slot[slot]:
                key = (d, slot, str(r["id"]))
                x[key] = m.new_bool_var(f"x{d}{slot}{r['id']}")
                s[key] = m.new_int_var(0, QUARTERS[1], f"s{d}{slot}{r['id']}")
                m.add(s[key] >= QUARTERS[0] * x[key])
                m.add(s[key] <= QUARTERS[1] * x[key])
            chosen = [x[(d, slot, str(r["id"]))] for r in by_slot[slot]]
            if slot == "snack":
                m.add(sum(chosen) <= 1)
            else:
                m.add(sum(chosen) == 1)
    lookup = {str(r["id"]): r for r in eligible}

    def amount(d, code, slot=None):
        # nutrient/serving * quarters/4 * 100 (integer centi-units)
        return sum(
            round(lookup[k[2]]["nutrients"][code] * 25) * var
            for k, var in s.items()
            if k[0] == d and (slot is None or k[1] == slot)
        )

    cmin, cmax = constraints["energy_min"], constraints["energy_max"]
    deviations = []
    for d in range(days):
        energy = amount(d, "energy")
        m.add(energy >= round(cmin * 100))
        m.add(energy <= round(cmax * 100))
        m.add(amount(d, "protein") >= round(constraints["protein_min"] * 100))
        m.add(amount(d, "fiber") >= round(constraints["fiber_min"] * 100))
        if constraints.get("carb_max") is not None:
            m.add(amount(d, "carbohydrate") <= round(constraints["carb_max"] * 100))
        for code, (low, high) in constraints.get("nutrient_bounds", {}).items():
            m.add(amount(d, code) >= round(low * 100))
            m.add(amount(d, code) <= round(high * 100))
        for slot in slots:
            low, high = SLOT_SHARES[slot]
            # Slot share bounds relative to the daily energy midpoint keep portions realistic.
            mid = (cmin + cmax) / 2 * 100
            m.add(amount(d, "energy", slot) >= round(low * mid))
            m.add(amount(d, "energy", slot) <= round(high * cmax * 100))
        if constraints.get("max_prep_minutes_per_day") is not None:
            m.add(
                sum(
                    (lookup[k[2]].get("prep_minutes") or 0) * var
                    for k, var in x.items()
                    if k[0] == d
                )
                <= int(constraints["max_prep_minutes_per_day"])
            )
        if constraints.get("budget_per_day") is not None:
            if any(lookup[k[2]].get("price_per_serving") is None for k in x if k[0] == d):
                return {
                    "status": "infeasible",
                    "reason": "Verified prices missing for budget",
                    "excluded_recipes": excluded,
                    "version": VERSION,
                }
            m.add(
                sum(
                    round(lookup[k[2]]["price_per_serving"] * 25) * var
                    for k, var in s.items()
                    if k[0] == d
                )
                <= round(constraints["budget_per_day"] * 100)
            )
        dev = m.new_int_var(0, 10_000_000, f"dev{d}")
        m.add_abs_equality(dev, energy - round((cmin + cmax) * 50))
        deviations.append(dev)
    max_repeats = int(constraints.get("max_recipe_repeats_per_week", 2))
    for rid in lookup:
        uses = [var for k, var in x.items() if k[2] == rid]
        m.add(sum(uses) <= max_repeats)
        for d in range(days - 1):
            for slot in slots:
                a, b = x.get((d, slot, rid)), x.get((d + 1, slot, rid))
                if a is not None and b is not None:
                    m.add(a + b <= 1)
    costs, evidence_used = _response_costs(eligible, mode)
    weight = int(constraints.get("response_weight", 200))
    response_term = sum(round(costs.get(k[2], 0) * weight) * var for k, var in x.items())
    m.minimize(sum(deviations) + response_term)
    solver = cp_model.CpSolver()
    solver.parameters.max_time_in_seconds = float(constraints.get("solver_seconds", 10))
    solver.parameters.num_search_workers = 1
    solver.parameters.random_seed = 7
    status = solver.solve(m)
    if status not in {cp_model.OPTIMAL, cp_model.FEASIBLE}:
        return {
            "status": "infeasible",
            "reason": "No plan satisfies the hard constraints",
            "excluded_recipes": excluded,
            "version": VERSION,
        }
    out_days = []
    shopping: dict[str, dict] = defaultdict(lambda: {"grams": 0.0})
    weekly: defaultdict[str, float] = defaultdict(float)
    total_prep = 0
    total_cost = 0.0
    priced = True
    for d in range(days):
        meals = []
        totals: defaultdict[str, float] = defaultdict(float)
        for slot in slots:
            for r in by_slot[slot]:
                key = (d, slot, str(r["id"]))
                if not solver.value(x[key]):
                    continue
                servings = solver.value(s[key]) / 4
                nutrients = {c: v * servings for c, v in r["nutrients"].items() if v is not None}
                for c in _required_codes(constraints) | {"carbohydrate", "fat", "sugar"}:
                    if c in nutrients:
                        totals[c] += nutrients[c]
                items = [{**i, "grams": round(i["grams"] * servings, 1)} for i in r["items"]]
                for i in items:
                    shopping[i["food_id"]]["name"] = i.get("name")
                    shopping[i["food_id"]]["grams"] += i["grams"]
                total_prep += r.get("prep_minutes") or 0
                if r.get("price_per_serving") is None:
                    priced = False
                else:
                    total_cost += r["price_per_serving"] * servings
                meals.append(
                    {
                        "slot": slot,
                        "recipe_id": str(r["id"]),
                        "name": r["name"],
                        "servings": servings,
                        "items": items,
                        "nutrients": nutrients,
                        "prep_minutes": r.get("prep_minutes"),
                        "response_information": (
                            None
                            if str(r["id"]) not in evidence_used
                            else "experimental"
                            if evidence_used[str(r["id"])] == "experimental_prediction"
                            else "measured"
                        ),
                        "evidence_class": evidence_used.get(str(r["id"]), "no_individual_evidence"),
                    }
                )
        for c, v in totals.items():
            weekly[c] += v
        out_days.append({"day": d + 1, "meals": meals, "totals": dict(totals)})
    return {
        "status": "candidate",
        "version": VERSION,
        "mode": {"A": "conventional", "B": "measured_response", "C": "experimental_predictive"}[
            mode
        ],
        "days": out_days,
        "weekly_average": {c: v / days for c, v in weekly.items()},
        "shopping_list": [
            {"food_id": k, "name": v.get("name"), "grams": round(v["grams"], 1)}
            for k, v in sorted(shopping.items(), key=lambda kv: -kv[1]["grams"])
        ],
        "preparation_minutes_total": total_prep,
        "cost": {"total": round(total_cost, 2), "currency": "CHF"}
        if priced
        else {"total": None, "reason": "Verified prices unavailable for at least one recipe"},
        "excluded_recipes": excluded,
        "response_information_used": sorted(evidence_used),
        "response_evidence_by_recipe": dict(sorted(evidence_used.items())),
        "rationale": [
            "Hard constraints: daily energy band, protein and fiber minimums, carbohydrate maximum, "
            "clinician nutrient bounds, reviewed allergens and documented exclusions.",
            "Variety: at most %d uses of a recipe per week and no identical slot on consecutive days."
            % max_repeats,
            "Mode A uses no metabolic response information."
            if mode == "A"
            else "Response information only orders otherwise-feasible plans; it never relaxes a hard "
            "constraint. A smaller glucose excursion is not assumed to indicate better overall health.",
            "Measured responses are for whole recipes; ingredient responses are never added up.",
        ],
        "solver": {"status": solver.status_name(status), "objective": solver.objective_value},
        "uncertainty": "Micronutrients outside the constrained set are not optimized; review them.",
    }
