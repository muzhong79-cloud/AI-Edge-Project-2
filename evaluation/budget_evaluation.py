"""Evaluate the Budget tab: does the chat pick the right tool, and do the figures match the order lines?

Routing checks send manager questions through procurement_finance.answer() and compare the chosen intent
(and any extracted numbers) with the expected tool. Figure checks recompute key numbers directly from the
department's order lines, independently of the functions that produce them in the app.

    PYTHONPATH=application python3 -B evaluation/budget_evaluation.py --mode offline
    PYTHONPATH=application python3 -B evaluation/budget_evaluation.py --mode live   # needs an API key
"""

import argparse
import json
import os
from collections import Counter, defaultdict

import procurement_finance as f
from procurement_llm_adapter import configure_api_key

DEPT = "Fleet Op & Energy"
UTILITIES = "Public Utilities"

# (question, expected intent, expected extracted values, text the reply must contain)
# The last five are paraphrases that avoid the keywords the offline rules look for.
ROUTING = [
    ("What drove the change?", "explain_change", {}, "Controllable spend went from"),
    ("Why did fuel drop?", "explain_change", {}, "Fuel (all fuel labels)"),
    ("Why did Fleet spending fall 8% last year?", "explain_change", {}, None),
    ("What's in capital outlay?", "category_contents", {}, "Capital outlay"),
    ("What does energy & utilities include for this department?", "category_contents", {}, None),
    ("Show the largest capital lines in FY25", "show_lines", {"fiscal_year": 2025}, None),
    ("Which vendors do we depend on most?", "risks", {}, "relied on one vendor"),
    ("Is capital spending behind last year?", "timing", {}, "Capital orders in the first half"),
    ("How is the FY2027 budget estimated?", "forecast_method", {}, "own history"),
    ("Assume 3% growth and defer 20% of capital", "scenario", {"overall_percent": 3, "defer_capital_percent": 20},
     "Preview: FY2027"),
    ("Plan for fuel +8% and defer 20% of capital", "scenario", {"energy_percent": 8, "defer_capital_percent": 20},
     "Not saved yet"),
    ("Remove the one-time projects allowance", "scenario", {"one_time_millions": 0}, None),
    ("If I have to cut 10%, where does it come from?", "cut_target", {"cut_percent": 10}, None),
    ("Are there any data problems I should know about?", "data_checks", {}, "labels"),
    ("Give me an overview of this department", "summary", {}, "Saved FY2027 plan"),
    ("What's the weather tomorrow?", "clarify", {}, None),
    ("How come we spent less on vehicles this year than last year?", "explain_change", {}, None),
    ("Are we overly reliant on any one supplier?", "risks", {}, None),
    ("Where would a 5% reduction come from?", "cut_target", {"cut_percent": 5}, None),
    ("Walk me through how next year's numbers are built", "forecast_method", {}, None),
]

# Multi-step requests: (question, requirements). Each requirement is a set of acceptable tools, and the plan must
# contain one tool from every set (in any order: the questions are independent).
OVERVIEW = {"explain_change", "summary"}
MULTI = [
    ("Get me ready for the FY2027 budget meeting", [OVERVIEW, {"risks"}, {"timing"}]),
    ("Why did fuel drop, and is capital spending behind last year?", [{"explain_change"}, {"timing"}]),
    ("Which vendors do we depend on most, and where would a 10% cut come from?", [{"risks"}, {"cut_target"}]),
    ("What's in capital outlay? Show the largest capital lines in FY25", [{"category_contents"}, {"show_lines"}]),
    ("Brief me on this department, then preview fuel +8% for FY2027", [OVERVIEW, {"scenario"}]),
]


def covers(requirements, got):
    return all(requirement & set(got) for requirement in requirements)


def multi_step_checks():
    results = []
    for question, expected in MULTI:
        try:
            before = len(f.summary(DEPT, False)["plan"]["versions"])
            response = f.answer(DEPT, False, question)
            after = len(f.summary(DEPT, False)["plan"]["versions"])
            got = [step["intent"] for step in response.get("steps", [])]
            passed = (response["intent"] == "multi_step" and covers(expected, got) and len(got) <= f.MAX_STEPS
                      and "save_plan" not in got and before == after)
            results.append({"check": "Plans and runs several tools", "question": question, "passed": passed,
                            "expected": [sorted(r) for r in expected], "got": got, "router": response["router"], "reply": response["reply"]})
        except (KeyError, OSError, TypeError, ValueError) as error:
            results.append({"check": "Plans and runs several tools", "question": question, "passed": False,
                            "error": str(error)})
    return results


def routing_checks():
    results = []
    seen = {}
    original = f.route

    def recording_route(message, context):
        # Keep the router's structured output (answer() returns only the reply), so each question is routed once.
        plan, router = original(message, context)
        seen["plan"] = plan
        return plan, router

    f.route = recording_route
    for question, intent, values, must_contain in ROUTING:
        try:
            seen.clear()
            response = f.answer(DEPT, False, question)
            plan = seen.get("plan", {})
            got_values = {k: plan.get(k) for k in values}
            ok_values = all(got_values[k] is not None and abs(float(got_values[k]) - v) < 1e-9
                            for k, v in values.items())
            ok_text = must_contain is None or must_contain in response["reply"]
            passed = response["intent"] == intent and ok_values and ok_text
            results.append({"check": f"Routes to {intent}", "question": question, "passed": passed,
                            "expected": {"intent": intent, **values}, "got": {"intent": response["intent"], **got_values},
                            "router": response["router"], "reply": response["reply"]})
        except (KeyError, OSError, TypeError, ValueError) as error:
            results.append({"check": f"Routes to {intent}", "question": question, "passed": False, "error": str(error)})
    f.route = original
    return results


def sum_by(records, fy, kinds=f.CONTROLLABLE, group=None):
    return sum(r["cents"] for r in records if r["fy"] == fy and r["type"] in kinds and (group is None or r["group"] == group))


def figure_checks():
    """Recompute numbers from raw order lines and compare with what the Budget tab reports.

    These checks test the calculations, so they always use the offline rules: a model's reading of a request
    can vary between calls, and that variation is measured by the routing checks instead.
    """
    results = []
    key = os.environ.pop("OPENAI_API_KEY", None)

    def check(name, test, detail):
        try:
            passed = bool(test())
        except (KeyError, TypeError, ValueError, ZeroDivisionError) as error:
            passed, detail = False, f"{detail} · error: {error}"
        results.append({"check": name, "passed": passed, "detail": detail})

    records = f.department_records(DEPT, False)
    s = f.summary(DEPT, False)
    a, b = sum_by(records, 2024), sum_by(records, 2025)

    check("Headline FY2024 and FY2025 totals equal the sum of order lines",
          lambda: (s["headline"]["controllable_fy2024"], s["headline"]["controllable_fy2025"]) == (a, b),
          f"order lines: {f.money(a)} → {f.money(b)}")
    check("Year-over-year change is −8.1%", lambda: round(100 * (b - a) / a, 1) == -8.1 == s["headline"]["change"],
          f"{f.money(b - a, True)}")
    check("Category changes add up to the total change",
          lambda: sum(row["delta"] for k, row in s["changes"]["by_type"].items() if k in f.CONTROLLABLE) == b - a,
          "capital, services, supplies, IT, energy")
    fuel = f.group_of("Diesel fuel")
    fuel_delta = sum_by(records, 2025, group=fuel) - sum_by(records, 2024, group=fuel)
    check("Fuel change combines all fuel labels (−$5.0M)",
          lambda: f.money(fuel_delta, True) == "−$5.0M" and any(c["kind"] == "relabel" and c["group"] == fuel
                                                                 for c in s["checks"]),
          f"combined fuel change {f.money(fuel_delta, True)}")

    # Vendor concentration, recomputed from FY2025 lines.
    by_label = defaultdict(Counter)
    for r in records:
        if r["fy"] == 2025 and r["type"] in f.CONTROLLABLE:
            by_label[r["label"]][r["vendor"]] += r["cents"]
    big = {label: split for label, split in by_label.items() if sum(split.values()) >= 25_000_000}
    single = sum(split.most_common(1)[0][1] / sum(split.values()) > 0.8 for split in big.values())
    check("Single-vendor reliance: 21 of 28 categories over $250K",
          lambda: (single, len(big)) == (21, 28) == (s["risks"]["single_vendor"], s["risks"]["categories_over_250k"]),
          f"recomputed {single} of {len(big)}")

    # Scenario preview equals the plan formula and does not save.
    before = len(f.summary(DEPT, False)["plan"]["versions"])
    response = f.answer(DEPT, False, "Plan for fuel +8% and defer 20% of capital")
    inputs = f.forecast_inputs(records)
    rates = dict(f.clean_params({}, inputs)["rates"], energy=0.08, capital=(0.8 ** (1 / inputs["years_ahead"])) - 1)
    expected = f.plan_totals(inputs, f.clean_params({"rates": rates, "one_time": f.clean_params({}, inputs)["one_time"]},
                                                    inputs))["controllable"]
    after = len(f.summary(DEPT, False)["plan"]["versions"])
    check("Scenario preview matches the plan formula",
          lambda: response.get("preview", {}).get("controllable") == expected and f.money(expected) in response["reply"],
          f"FY2027 preview {f.money(expected)}")
    check("A scenario preview is not saved", lambda: before == after, f"saved versions {before} → {after}")

    # Saving needs an explicit confirmation with a draft.
    saved = f.answer(DEPT, False, "Yes, save it", draft=response.get("draft"))
    check("Explicit confirmation saves a new version",
          lambda: saved["intent"] == "save_plan" and saved["plan"]["saved"]["version"] == after + 1
          and saved["plan"]["saved"]["controllable"] == expected,
          saved["reply"])

    # Cut target equals the stated share of the saved plan.
    cut = f.answer(DEPT, False, "If I have to cut 10%, where does it come from?")
    current = f.summary(DEPT, False)["plan"]["saved"]["controllable"]
    check("A 10% cut is 10% of the saved plan", lambda: f.money(round(current * 0.1)) in cut["reply"],
          f"10% of {f.money(current)} = {f.money(round(current * 0.1))}")

    # Timing: first-half capital, recomputed.
    half = f.totals(records, first_half=True)
    change = f.percent(half[2026]["capital"], half[2025]["capital"])
    timing = f.answer(DEPT, False, "Is capital spending behind last year?")
    check("Capital timing check matches first-half orders", lambda: f.pct_text(change) in timing["reply"],
          f"Jul–Dec capital {f.pct_text(change)}")

    # Public Utilities: as recorded vs with unassigned lines matched.
    raw = f.summary(UTILITIES, False)["headline"]["raw_change"]
    matched = f.summary(UTILITIES, True)["headline"]["raw_change"]
    check("Public Utilities: +82.6% as recorded, −3.8% with unassigned lines matched",
          lambda: (raw, matched) == (82.6, -3.8), f"{f.pct_text(raw)} → {f.pct_text(matched)}")
    if key:
        os.environ["OPENAI_API_KEY"] = key
    return results


def main():
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("--mode", choices=("offline", "live"), default="offline")
    args = parser.parse_args()
    if args.mode == "offline":
        os.environ.pop("OPENAI_API_KEY", None)
    elif not configure_api_key():
        parser.error("Configure OPENAI_API_KEY or PARLEY_API_KEY in your terminal for the live evaluation.")
    figures = figure_checks()
    routing = routing_checks()
    multi = multi_step_checks()
    report = {
        "mode": args.mode,
        "routing": {"passed": sum(r["passed"] for r in routing), "total": len(routing), "checks": routing},
        "multi_step": {"passed": sum(r["passed"] for r in multi), "total": len(multi), "checks": multi},
        "figures": {"passed": sum(r["passed"] for r in figures), "total": len(figures), "checks": figures},
    }
    print(json.dumps(report, ensure_ascii=False, indent=2))
    return int(report["figures"]["passed"] != report["figures"]["total"])


if __name__ == "__main__":
    raise SystemExit(main())
