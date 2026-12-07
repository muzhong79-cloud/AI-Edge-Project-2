"""Re-run the same multi-turn procurement checks with the offline or live router."""

import argparse
import json
import os

from procurement_chat import agent
from procurement_llm_adapter import configure_api_key

PAPER = "Forecast Library Staples Recycled Copy Paper (KAR) for the first quarter of 2026."
QUOTE = "Which costs less at $80 per unit or a subscription of $200 that includes 3 units?"


def run_checks(*, include_snapshot=False):
    send = agent()
    trace = []

    def check(name, prompt, test):
        try:
            response = send(prompt)
            passed = bool(test(response))
            trace.append({"check": name, "prompt": prompt, "passed": passed, "response": response})
        except (KeyError, OSError, TypeError, ValueError) as error:
            trace.append({"check": name, "prompt": prompt, "passed": False, "error": str(error)})

    check("Forecast uses the selected paper and quarter", PAPER,
          lambda r: r["forecast"] == {"quantity": 3, "horizon": 3, "start": "2026-01"}
          and r["confirmed"]["unit"] == "KAR")
    check("Below-threshold price does not source",
          "Find alternatives if average unit cost rises by 5%.",
          lambda r: r["triggered"] is False and "search_url" not in r)
    check("Above-threshold price creates a sourcing link",
          "Find alternatives if average unit cost rises by 4%.",
          lambda r: r["triggered"] is True and r["search_url"].startswith("https://www.google.com/search?"))
    check("Quote assessment remains a preview", QUOTE,
          lambda r: r["action"] == "preview" and r["confirmed"]["version"] == 1
          and "quantity" not in r["confirmed"] and "$240.00" in r["reply"] and "$200.00" in r["reply"])
    check("An incomplete supplier notice asks for price and effective date",
          "The supplier says the price will go up next quarter. What should we do?",
          lambda r: r["missing"] == ["unit_price", "effective_date"] and r["confirmed"]["version"] == 1)
    check("Partial supplier information retains the price while asking for the date",
          "The new unit price is $100.",
          lambda r: r["missing"] == ["effective_date"] and r["confirmed"]["version"] == 1)
    check("A full-window price preview compares against the unchanged quote",
          "2026-01-01",
          lambda r: r["action"] == "price_preview" and r["confirmed"]["version"] == 1
          and r["scenario"]["old_spot_total"] == 240 and r["scenario"]["new_spot_total"] == 300
          and r["scenario"]["delta"] == 60 and r["scenario"]["subscription_total"] == 200)
    check("A mid-window price change asks for the order split",
          "The supplier price goes to $100 effective 2026-02-01.",
          lambda r: "separate order quantities" in r["reply"] and "scenario" not in r
          and r["confirmed"]["version"] == 1)
    check("A price after the forecast window has no cost impact",
          "The supplier price goes to $100 effective 2026-04-01.",
          lambda r: r["scenario"]["applies_in_window"] is False and r["scenario"]["delta"] == 0
          and r["confirmed"]["version"] == 1)
    check("Hypothetical demand change does not commit",
          "What if demand is reduced by 40%? Compare again.",
          lambda r: r["action"] == "preview" and r["confirmed"]["version"] == 1
          and "quantity" not in r["confirmed"] and "$160.00" in r["reply"])
    check("Confirmation updates demand and reverses the lower-cost option",
          "Confirm a 40% demand reduction and compare again.",
          lambda r: r["action"] == "commit" and r["confirmed"]["version"] == 2
          and r["confirmed"]["quantity"] == 1.8
          and all(amount in r["reply"] for amount in ("$240.00", "$160.00", "$200.00"))
          and "The subscription fee stays fixed" in r["reply"])

    send = agent()
    check("Missing item and department elicit clarification",
          "Forecast purchasing for the first quarter.",
          lambda r: not r["confirmed"] and "forecast" not in r)
    send = agent()
    check("Unsupported horizon is not silently replaced",
          "Forecast Library Staples Recycled Copy Paper (KAR) for the next 6 months.",
          lambda r: not r.get("forecast") and r["action"] == "forecast")
    send = agent()
    check("A 2027 quarter is forecast from 2025 history",
          "Forecast Library Staples Recycled Copy Paper (KAR) for Q3 2027.",
          lambda r: r["forecast"] == {"quantity": 3, "horizon": 3, "start": "2027-07"}
          and "Q3 2027" in r["reply"] and "likely larger" in r["reply"])
    check("A full-year 2027 forecast is supported",
          "Forecast Library Staples Recycled Copy Paper (KAR) for the full year 2027.",
          lambda r: r["forecast"] == {"quantity": 23, "horizon": 12, "start": "2027-01"})
    check("A single month in 2027 is supported",
          "Forecast Library Staples Recycled Copy Paper (KAR) for March 2027.",
          lambda r: r["forecast"]["horizon"] == 1 and r["forecast"]["start"] == "2027-03")
    send = agent()
    check("Periods after 2027 are refused without an estimate",
          "Forecast Library Staples Recycled Copy Paper (KAR) for Q1 2028.",
          lambda r: not r.get("forecast") and "December 2027" in r["reply"])
    if include_snapshot:
        send = agent()
        check("Forecast asks for the missing department without resetting the request",
              "Forecast Staples Recycled Copy Paper (KAR) for the first quarter of 2026.",
              lambda r: "Library" in r["reply"] and not r.get("forecast"))
        check("A department-only reply completes the forecast",
              "Library",
              lambda r: r["forecast"]["quantity"] == 3 and r["confirmed"]["department"] == "Library")
        check("Quote comparison accepts price before the subscription label",
              "Compare $80 per unit or $200 subscription.",
              lambda r: r["missing"] == ["included_quantity"])
        check("A short reply completes a partial quote",
              "3 units",
              lambda r: r["action"] == "preview" and "$240.00" in r["reply"] and "$200.00" in r["reply"])
        check("Demand preview exposes the proposed quantity without committing it",
              "What if demand is reduced by 40%?",
              lambda r: r["demand_preview"]["quantity"] == 1.8 and r["confirmed"]["version"] == 1)
        check("Short confirmation saves only the pending preview",
              "Yes, confirm that.",
              lambda r: r["confirmed"]["quantity"] == 1.8 and r["confirmed"]["version"] == 2)
        check("Repeated short confirmation cannot apply a second cut",
              "Confirm that.",
              lambda r: r["action"] == "clarify" and r["confirmed"]["quantity"] == 1.8
              and r["confirmed"]["version"] == 2)
        send = agent()
        check("Offline market result cites both supplier listings",
              "Compare supplier prices and reviews for 30% recycled US letter copy paper, 5,000 sheets.",
              lambda r: len(r["sources"]) == 2 and "$76.49" in r["reply"])
        check("Market conversation accepts a quantity update",
              "What if I buy 10 boxes?",
              lambda r: r["market_requirements"]["cartons"] == 10 and "$764.90" in r["reply"])
        check("Market conversation records a budget separately from the confirmed plan",
              "Our budget is $800.",
              lambda r: r["market_requirements"]["budget_usd"] == 800 and not r["confirmed"])
        check("Increasing quantity keeps the budget and reports each overage",
              "Same paper, 3 more.",
              lambda r: r["market_requirements"]["cartons"] == 13 and "$194.37 over" in r["reply"]
              and "$320.60 over" in r["reply"])
        check("Required delivery preserves quantity and budget",
              "I need delivery.",
              lambda r: r["market_requirements"] == {"cartons": 13, "delivery_required": True, "budget_usd": 800}
              and "unverified" in r["reply"])
        check("Switching to toner does not reuse the paper prices",
              "What if I need 10 boxes of toner instead?",
              lambda r: "$76.49" not in r["reply"] and "toner" in r["sources"][0]["url"]
              and "do not have verified prices" in r["reply"])
    return trace


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--mode", choices=("offline", "live"), default="offline")
    args = parser.parse_args()
    if args.mode == "offline":
        os.environ.pop("OPENAI_API_KEY", None)
    elif not configure_api_key():
        parser.error("Configure OPENAI_API_KEY or PARLEY_API_KEY in your terminal for the live evaluation.")
    results = run_checks(include_snapshot=args.mode == "offline")
    passed = sum(row["passed"] for row in results)
    print(json.dumps({"mode": args.mode, "passed": passed, "total": len(results), "checks": results},
                     ensure_ascii=False, indent=2))
    return int(passed != len(results))


if __name__ == "__main__":
    raise SystemExit(main())
