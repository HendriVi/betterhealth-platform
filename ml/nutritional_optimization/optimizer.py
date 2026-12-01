from ortools.sat.python import cp_model


def optimize(candidates, constraints, excluded_allergens=()):
    model = cp_model.CpModel()
    required = {"energy", "protein", "fiber"} | set(constraints.get("nutrient_bounds", {}))
    if constraints.get("carb_max") is not None:
        required.add("carbohydrate")
    if not candidates or any(
        any(c["nutrients"].get(n) is None for n in required) for c in candidates
    ):
        raise ValueError("Complete nutrient data required for every constrained nutrient")
    qty = [model.new_int_var(0, 8, f"q{i}") for i in range(len(candidates))]  # 50g portions
    for i, c in enumerate(candidates):
        if {str(a).strip().casefold() for a in c["allergens"]} & {
            str(a).strip().casefold() for a in excluded_allergens
        }:
            model.add(qty[i] == 0)
        if not set(constraints.get("required_tags", [])) <= set(c.get("tags", [])):
            model.add(qty[i] == 0)

    def total(code):
        return sum(
            round(c["nutrients"][code] * 50) * qty[i] for i, c in enumerate(candidates)
        )  # value/100g * .5 * 100

    model.add(total("energy") >= round(constraints["energy_min"] * 100))
    model.add(total("energy") <= round(constraints["energy_max"] * 100))
    for code, key in [("protein", "protein_min"), ("fiber", "fiber_min")]:
        model.add(total(code) >= round(constraints[key] * 100))
    if constraints.get("carb_max") is not None:
        model.add(total("carbohydrate") <= round(constraints["carb_max"] * 100))
    for code, (low, high) in constraints.get("nutrient_bounds", {}).items():
        model.add(total(code) >= round(low * 100))
        model.add(total(code) <= round(high * 100))
    if constraints.get("budget") is not None:
        if any(c["price"] is None for c in candidates):
            raise ValueError("Price missing for budget constraint")
        model.add(
            sum(round(c["price"] * 50) * qty[i] for i, c in enumerate(candidates))
            <= round(constraints["budget"] * 100)
        )
    target = round((constraints["energy_min"] + constraints["energy_max"]) * 50)
    deviation = model.new_int_var(0, 1_000_000, "energy_deviation")
    model.add_abs_equality(deviation, total("energy") - target)
    # No fabricated glycemic score: optional only measured/authorized response costs.
    costs = sum(round(c.get("response_cost", 0) * 100) * qty[i] for i, c in enumerate(candidates))
    model.minimize(deviation + costs + sum(qty))
    solver = cp_model.CpSolver()
    solver.parameters.max_time_in_seconds = 5
    solver.parameters.num_search_workers = 1
    status = solver.solve(model)
    if status not in {cp_model.OPTIMAL, cp_model.FEASIBLE}:
        return {"status": "infeasible", "items": []}
    selected = [
        {"food_id": c["id"], "grams": solver.value(qty[i]) * 50, "name": c["name"]}
        for i, c in enumerate(candidates)
        if solver.value(qty[i])
    ]
    totals = {
        code: sum(
            c["nutrients"].get(code, 0) * solver.value(qty[i]) * 0.5
            for i, c in enumerate(candidates)
        )
        for code in required
    }
    return {
        "status": "candidate",
        "items": selected,
        "nutrients": totals,
        "personalization": "conventional clinician-configured constraints",
        "metabolic_response": None,
        "uncertainty": "No validated response model used; constrained nutrients only. Review all unconstrained micronutrients.",
        "rationale": "Energy adequacy, nutrient constraints, preferences and allergen exclusions.",
        "shopping_list": selected,
        "alternatives": "Generate again with clinician-selected exclusions",
    }
