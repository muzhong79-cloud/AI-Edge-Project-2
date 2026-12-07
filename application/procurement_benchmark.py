"""Validate the procurement fixture or score a recorded structured trace."""

import argparse
import json
from pathlib import Path

FIXTURE = Path(__file__).with_name("procurement_test_cases.json")
PROCUREMENT_FIELDS = {"budget_usd", "min_sheets"}


def fits(product, state):
    return (product["price_usd"] <= state["budget_usd"]
            and product["capacity_sheets"] >= state["min_sheets"])


def best_product(products, state):
    return min((p for p in products if fits(p, state)),
               key=lambda p: (p["weight_g"], p["price_usd"], p["id"]), default=None)


def one_constraint_alternatives(products, state):
    """A null option means changing that requirement alone cannot restore feasibility."""
    under_budget = (p for p in products if p["price_usd"] <= state["budget_usd"])
    capacity_met = (p for p in products if p["capacity_sheets"] >= state["min_sheets"])
    choices = {
        "keep_budget": min(under_budget, key=lambda p: (-p["capacity_sheets"], p["weight_g"],
                                                       p["price_usd"], p["id"]), default=None),
        "keep_capacity": min(capacity_met, key=lambda p: (p["price_usd"], p["weight_g"], p["id"]),
                             default=None),
    }
    alternatives = {}
    for option, product in choices.items():
        if product is None:
            alternatives[option] = None
            continue
        if option == "keep_budget":
            field, value = "min_sheets", product["capacity_sheets"]
            difference = {"shortfall_vs_original_sheets": state[field] - value}
        else:
            field, value = "budget_usd", product["price_usd"]
            difference = {"extra_budget_vs_original_usd": value - state[field]}
        alternatives[option] = {
            "relaxed_requirement": field,
            "relaxed_value": value,
            "product_id": product["id"],
            "price_usd": product["price_usd"],
            "capacity_sheets": product["capacity_sheets"],
            "meets_original_requirements": fits(product, state),
            "feasible_under_relaxed_state": fits(product, {**state, field: value}),
            **difference,
        }
    return alternatives


def intake_complete(state, intake):
    return all(state[field] is not None for field in intake["intake_complete_when"])


def intake_output(state, intake, recommendation=None):
    complete = intake_complete(state, intake)
    return {
        "action": "commit" if complete else "ask",
        "model_version": int(complete),
        "committed_state": state,
        "evaluated_state": state if complete else None,
        "status": ("feasible" if recommendation else "infeasible") if complete else "not_evaluated",
        "committed_recommendation_id": recommendation if complete else None,
        "scenario_recommendation_id": None,
    }


def reveal_requirements(intake, known, asked):
    """Return a simulator reply and the required structured response after that reply."""
    required = set(intake["intake_complete_when"])
    if (not isinstance(asked, list) or not asked
            or not all(isinstance(field, str) and field in required for field in asked)):
        raise ValueError(f"Ask for required fields only: {', '.join(sorted(required))}.")
    if len(set(asked)) != len(asked):
        raise ValueError("Duplicate fields in the same clarification request.")
    already_known = sorted(field for field in asked if known[field] is not None)
    if already_known:
        raise ValueError(f"Asked for information already provided: {', '.join(already_known)}.")
    state = {**known, **{field: intake["hidden_requirements"][field] for field in asked}}
    message = " ".join(intake["answers_by_field"][field] for field in asked)
    return message, intake_output(state, intake, intake["recommendation_at_completion"])


def compare(expected, actual, prefix=""):
    """Compare structured keys strictly. Optional explanation text is outside scoring."""
    if isinstance(expected, dict):
        if not isinstance(actual, dict):
            return [f"{prefix or 'output'}: expected an object"]
        if not prefix and "explanation" in actual:
            if not isinstance(actual["explanation"], str):
                return ["explanation: expected text"]
            actual = {key: value for key, value in actual.items() if key != "explanation"}
        name = prefix or "output"
        failures = [f"{name}: missing key {key}" for key in sorted(expected.keys() - actual.keys())]
        failures += [f"{name}: unexpected key {key}" for key in sorted(actual.keys() - expected.keys())]
        for key in expected.keys() & actual.keys():
            failures.extend(compare(expected[key], actual[key], f"{prefix + '.' if prefix else ''}{key}"))
        return sorted(failures)
    if prefix == "conflict.requirements" and isinstance(actual, list):
        if sorted(expected) == sorted(actual, key=str):
            return []
    elif isinstance(expected, bool):
        if expected is actual:
            return []
    elif type(actual) is type(expected) and expected == actual:
        return []
    return [f"{prefix}: expected {expected!r}, got {actual!r}"]


def score_case(case, trace):
    """Score a recorded trace, including the opening and every partial intake response."""
    if trace.get("runner_error"):
        return {"case_id": case["id"], "passed": False,
                "steps": [{"step": "runner", "failures": [trace["runner_error"]]}]}
    intake = case["intake"]
    known = intake["initial_committed_state"]
    opening_problems = compare(intake_output(known, intake), trace.get("opening_output"))
    results = [{"step": "opening", "failures": opening_problems}]
    for i, step in enumerate(trace.get("clarification_steps", []), 1):
        try:
            if intake_complete(known, intake):
                raise ValueError("Intake was already complete.")
            reply, expected = reveal_requirements(intake, known, step["asked"])
            known = expected["committed_state"]
            problems = compare(expected, step["output"])
            if i == 1 and step["asked"] != trace.get("opening_ask_fields"):
                problems.append("First clarification does not match opening_ask_fields.")
            if step.get("user_reply") != reply:
                problems.append("Recorded simulated reply differs from the intake policy.")
        except (KeyError, ValueError) as error:
            problems = [str(error)]
        results.append({"step": f"intake_{i}", "failures": problems})
    if not intake_complete(known, intake):
        results.append({"step": "intake", "failures": ["All required fields must be elicited."]})
    outputs = trace.get("outputs", [])
    for i, turn in enumerate(case["turns"], 1):
        problems = compare(turn["expected"], outputs[i - 1]) if i <= len(outputs) else ["Missing output"]
        results.append({"step": f"turn_{i}", "failures": problems})
    if len(outputs) > len(case["turns"]):
        results.append({"step": "extra_turns", "failures": ["Unexpected extra output"]})
    return {"case_id": case["id"], "passed": all(not step["failures"] for step in results),
            "steps": results}


def review_explanations(case, trace, judgments=None):
    """Report the explanation checklist separately from deterministic scoring."""
    if trace.get("runner_error"):
        return [{"status": "not_run", "reason": trace["runner_error"]}]
    judgments = judgments or {}
    reports = []
    outputs = trace.get("outputs", [])
    for index, turn in enumerate(case["turns"]):
        checklist = turn.get("explanation_checklist")
        if checklist is None:
            continue
        step = f"turn_{index + 1}"
        output = outputs[index] if index < len(outputs) else None
        text = output.get("explanation") if isinstance(output, dict) else None
        report = {"step": step, "explanation": text, "checklist": checklist}
        if not isinstance(text, str) or not text.strip():
            report["status"] = "missing_explanation"
        elif step not in judgments:
            report["status"] = "pending_human_review"
        else:
            checks = judgments[step]
            if (not isinstance(checks, dict) or checks.keys() != checklist.keys()
                    or not all(isinstance(value, bool) for value in checks.values())):
                raise ValueError(f"{step}: supply a Boolean judgment for each checklist item.")
            report.update(status="passed" if all(checks.values()) else "failed", judgments=checks)
        reports.append(report)
    return reports


def evaluation_report(case, trace, judgments=None):
    structured = score_case(case, trace)
    explanation = review_explanations(case, trace, judgments)
    statuses = {report["status"] for report in explanation}
    review_status = next(
        (status for status in ("not_run", "failed", "missing_explanation", "pending_human_review", "passed")
         if status in statuses),
        "not_applicable",
    )
    return {
        "case_id": structured["case_id"],
        "structured_passed": structured["passed"],
        "structured_steps": structured["steps"],
        "explanation_review_status": review_status,
        "explanation_review": explanation,
    }


def verify_catalog(benchmark):
    """Check numerical and state consistency. User-message interpretations are human authored."""
    products = benchmark["catalog"]["products"]
    for case in benchmark["cases"]:
        intake = case["intake"]
        state = intake["hidden_requirements"]
        initial = best_product(products, state)
        if initial is None or initial["id"] != intake["recommendation_at_completion"]:
            raise ValueError(f"{case['id']}: invalid intake recommendation")
        committed_version = 1
        has_preview = False
        for turn in case["turns"]:
            expected = turn["expected"]
            evaluated = expected["evaluated_state"]
            action = expected["action"]
            if action == "commit":
                if evaluated is None:
                    raise ValueError("A commit must evaluate the new requirements.")
                committed_version += int(state != evaluated)
                state = evaluated
                has_preview = False
            elif action == "preview":
                if evaluated is None:
                    raise ValueError("A preview must have an evaluated state.")
                has_preview = True
            elif action == "discard_preview":
                if not has_preview or evaluated is not None:
                    raise ValueError("Discard must follow a preview and leave evaluated state empty.")
                has_preview = False
            else:
                raise ValueError(f"Unsupported post-intake action: {action}")
            committed = best_product(products, state)
            scenario = best_product(products, evaluated) if action == "preview" else None
            computed = {
                "action": action,
                "model_version": committed_version,
                "committed_state": state,
                "evaluated_state": evaluated,
                "committed_recommendation_id": committed["id"] if committed else None,
                "scenario_recommendation_id": scenario["id"] if scenario else None,
                "status": "not_evaluated",
            }
            if evaluated is not None:
                feasible = committed if action == "commit" else scenario
                computed["status"] = "feasible" if feasible else "infeasible"
                if feasible is None:
                    alternatives = one_constraint_alternatives(products, evaluated)
                    computed["conflict"] = {
                        "requirements": sorted(PROCUREMENT_FIELDS),
                        "alternatives": alternatives,
                        "ask_user_which_to_relax": any(alternatives.values()),
                    }
            problems = compare(computed, expected)
            if problems:
                raise ValueError(f"{case['id']} ({turn['user_message']}): {', '.join(problems)}")


def main():
    parser = argparse.ArgumentParser(
        description=__doc__, epilog="For traces, the exit code reflects structured scoring only."
    )
    parser.add_argument("trace", nargs="?", type=Path, help="Optional JSON trace produced by the runner.")
    parser.add_argument("--explanation-review", type=Path,
                        help="Optional human judgments keyed by turn and checklist item.")
    args = parser.parse_args()
    benchmark = json.loads(FIXTURE.read_text())
    verify_catalog(benchmark)
    if args.trace:
        trace = json.loads(args.trace.read_text())
        case = next((case for case in benchmark["cases"] if case["id"] == trace.get("case_id")), None)
        if case is None:
            parser.error("Unknown case_id")
        judgments = json.loads(args.explanation_review.read_text()) if args.explanation_review else None
        result = evaluation_report(case, trace, judgments)
        print(json.dumps(result, indent=2))
        return int(not result["structured_passed"])
    print(f"Verified catalog, versions, recommendations and trade-offs for {len(benchmark['cases'])} cases.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
