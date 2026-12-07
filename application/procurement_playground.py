"""Try the office-supplies procurement prototype in a terminal."""

import argparse
import json

from procurement_benchmark import FIXTURE
from procurement_llm_adapter import assistant_reply, make_history_agent, make_state_agent
from procurement_smoke_adapter import make_agent as make_rule_agent

FACTORIES = {"rule": make_rule_agent, "history": make_history_agent, "ledger": make_state_agent}


def describe(state):
    budget = state["budget_usd"]
    sheets = state["min_sheets"]
    return f"budget {'unknown' if budget is None else f'${budget}'}, minimum {'unknown' if sheets is None else f'{sheets} sheets'}"


def show_turn(response, catalog):
    output = response["output"]
    action = output["action"]
    selected_id = output["scenario_recommendation_id"] if action == "preview" else output["committed_recommendation_id"]
    reply = response.get("assistant_message")
    if reply is None:
        reply = assistant_reply(action, response["ask_fields"], catalog.get(selected_id), output)
    print(f"Agent: {reply}")
    print(f"Current requirements v{output['model_version']}: {describe(output['committed_state'])}.")
    if action == "preview":
        print(f"What-if only: {describe(output['evaluated_state'])}.")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--variant", choices=FACTORIES, default="rule",
                        help="rule runs offline. history and ledger use the configured OpenAI model.")
    args = parser.parse_args()
    products = json.loads(FIXTURE.read_text())["catalog"]["products"]
    agent = FACTORIES[args.variant](products)
    catalog = {product["id"]: product for product in products}
    print(f"Office-supplies demo | {args.variant} agent | illustrative catalog")
    print("Type /quit to exit. The offline demo uses short English requests.")
    while True:
        try:
            message = input("\nYou: ").strip()
        except (EOFError, KeyboardInterrupt):
            print()
            return 0
        if message.lower() in ("/quit", "/exit"):
            return 0
        if not message:
            continue
        try:
            show_turn(agent(message), catalog)
        except ValueError as error:
            print(f"Agent error: {error}")
            category = getattr(error, "diagnostics", {}).get("category")
            if category in ("configuration", "http", "network", "timeout"):
                return 1


if __name__ == "__main__":
    raise SystemExit(main())
