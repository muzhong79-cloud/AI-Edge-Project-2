"""Run a simulated conversation through an agent adapter and record a trace."""

import argparse
from copy import deepcopy
from importlib import import_module
import json
from pathlib import Path

from procurement_benchmark import (
    FIXTURE, evaluation_report, intake_complete, reveal_requirements, verify_catalog,
)


def run_case(case, send):
    """Call send(user_message) for each turn. Only the runner sees hidden requirements."""
    trace = {"case_id": case["id"], "opening_ask_fields": None,
             "clarification_steps": [], "outputs": [], "transcript": []}
    if hasattr(send, "run_configuration"):
        trace["run_configuration"] = send.run_configuration.copy()

    def exchange(message, stage):
        trace["transcript"].append({"role": "user", "content": message})
        request = {"case_id": case["id"], "stage": stage, **trace.get("run_configuration", {})}
        trace.setdefault("requests", []).append(request)
        try:
            response = send(message)
            if not isinstance(response, dict) or not isinstance(response.get("output"), dict):
                raise TypeError("Agent adapter must return an object with structured output.")
        except (KeyError, ValueError, TypeError) as error:
            request.update(status="error", **getattr(error, "diagnostics", {"category": "adapter_or_runner"}))
            raise
        request.update(status="success", structured_output=deepcopy(response["output"]))
        reply = response.get("assistant_message")
        if isinstance(reply, str):
            trace["transcript"].append({"role": "assistant", "content": reply})
        if "model_plan" in response:
            trace.setdefault("model_plans", []).append({"stage": stage, "plan": deepcopy(response["model_plan"])})
        return response

    stage = "Opening"
    try:
        intake = case["intake"]
        known = intake["initial_committed_state"]
        response = exchange(case["opening_message"], stage)
        trace["opening_ask_fields"] = deepcopy(response.get("ask_fields"))
        trace["opening_output"] = deepcopy(response["output"])
        while not intake_complete(known, intake):
            stage = f"Clarification {len(trace['clarification_steps']) + 1}"
            asked = response.get("ask_fields")
            message, expected = reveal_requirements(intake, known, asked)
            response = exchange(message, stage)
            trace["clarification_steps"].append({"asked": deepcopy(asked), "user_reply": message,
                                                 "output": deepcopy(response["output"])})
            known = expected["committed_state"]
        for index, turn in enumerate(case["turns"], 1):
            stage = f"Decision turn {index}"
            trace["outputs"].append(deepcopy(exchange(turn["user_message"], stage)["output"]))
    except (KeyError, ValueError, TypeError) as error:
        trace["runner_error"] = f"{stage}: {error}"
        trace["runner_error_details"] = {"stage": stage, "exception_type": type(error).__name__,
                                         **getattr(error, "diagnostics", {"category": "adapter_or_runner"})}
    return trace


def main():
    parser = argparse.ArgumentParser(
        description=__doc__, epilog="The exit code reflects structured scoring only."
    )
    parser.add_argument("--agent", required=True, help="Python module:factory. The factory receives the public product catalog.")
    parser.add_argument("--case", required=True, help="Case ID from procurement_test_cases.json.")
    parser.add_argument("--trace", required=True, type=Path, help="Where to save the conversation trace.")
    args = parser.parse_args()
    module, separator, factory_name = args.agent.partition(":")
    if not separator or not module or not factory_name:
        parser.error("--agent requires module:factory")
    benchmark = json.loads(FIXTURE.read_text())
    verify_catalog(benchmark)
    case = next((c for c in benchmark["cases"] if c["id"] == args.case), None)
    if case is None:
        parser.error("Unknown case ID")
    factory = getattr(import_module(module), factory_name)
    send = factory(deepcopy(benchmark["catalog"]["products"]))
    trace = run_case(case, send)
    args.trace.write_text(json.dumps(trace, indent=2) + "\n")
    result = evaluation_report(case, trace)
    print(json.dumps(result, indent=2))
    return int(not result["structured_passed"])


if __name__ == "__main__":
    raise SystemExit(main())
