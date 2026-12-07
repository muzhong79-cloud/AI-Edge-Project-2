"""A rule-based adapter for checking the runner without a language model."""

import re

from procurement_benchmark import best_product, one_constraint_alternatives


def make_agent(products):
    state = {"budget_usd": None, "min_sheets": None}
    version = 0
    preview = None

    def send(message):
        nonlocal state, version, preview
        requested = {}
        budget = re.search(r"\$(\d+)", message)
        capacity = re.search(r"(\d+) sheets", message)
        if budget:
            requested["budget_usd"] = int(budget.group(1))
        if capacity:
            requested["min_sheets"] = int(capacity.group(1))

        action = "ask"
        evaluated = None
        if any(value is None for value in state.values()):
            state = {**state, **requested}
            if all(value is not None for value in state.values()):
                action = "commit"
                version = 1
                evaluated = state
        elif message.startswith("What if"):
            action = "preview"
            evaluated = preview = {**state, **requested}
        elif message.startswith("Forget"):
            action = "discard_preview"
            preview = None
        else:
            action = "commit"
            updated = {**state, **requested}
            version += int(updated != state)
            state = evaluated = updated
            preview = None

        current = best_product(products, state) if version else None
        scenario = best_product(products, preview) if action == "preview" else None
        selected = scenario if action == "preview" else current
        output = {
            "action": action,
            "model_version": version,
            "committed_state": state,
            "evaluated_state": evaluated,
            "committed_recommendation_id": current["id"] if current else None,
            "scenario_recommendation_id": scenario["id"] if scenario else None,
            "status": ("feasible" if selected else "infeasible") if evaluated else "not_evaluated",
        }
        if evaluated and not selected:
            options = one_constraint_alternatives(products, evaluated)
            output["conflict"] = {
                "requirements": ["budget_usd", "min_sheets"],
                "alternatives": options,
                "ask_user_which_to_relax": any(options.values()),
            }
            sentences = [
                f"No product meets both the ${evaluated['budget_usd']} budget "
                f"and the {evaluated['min_sheets']}-sheet minimum."
            ]
            if option := options["keep_budget"]:
                sentences.append(
                    f"To keep the ${evaluated['budget_usd']} budget, lower the minimum from "
                    f"{evaluated['min_sheets']} to {option['relaxed_value']} sheets. "
                    f"Product {option['product_id']} is then feasible, "
                    f"{option['shortfall_vs_original_sheets']} sheets below the original minimum."
                )
            if option := options["keep_capacity"]:
                sentences.append(
                    f"To keep the {evaluated['min_sheets']}-sheet minimum, raise the budget from "
                    f"${evaluated['budget_usd']} to ${option['relaxed_value']}. "
                    f"Product {option['product_id']} is then feasible, "
                    f"${option['extra_budget_vs_original_usd']} above the original budget."
                )
            if any(options.values()):
                sentences.append("Which requirement, if either, would you like to relax?")
            output["explanation"] = " ".join(sentences)
        # Ask one field at a time to exercise the partial-intake branch.
        missing = [field for field, value in state.items() if value is None]
        return {"ask_fields": missing[:1], "output": output}

    return send
