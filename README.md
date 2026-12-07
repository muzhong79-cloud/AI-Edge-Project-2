# Budget Studio

MIT 15.071 · Project 2

A local planning tool for finance managers in a city government. It uses City of San Diego purchase orders (January 2023 – December 2025) to show how a department's purchasing spend has changed, flag risks, and build a FY2026–FY2027 non-personnel budget that can be saved and exported as a memo.

## The three tabs

| Tab | Who it is for | What it does |
|---|---|---|
| **Budget** | Finance manager | Pick a department. See spend by fiscal year (July–June) and budget category, what changed from FY2024 to FY2025, vendor and timing risks, and a FY2026–FY2027 plan built from the department's own history. Save plan versions, export a budget memo, and ask the chat why something changed. |
| **Order history** | Anyone checking the numbers | Look up purchase orders by department, budget category and commodity, by calendar year. |
| **Item planner** | Buyer or analyst | Go from the budget to one item: forecast its quantity, compare supplier quotes, and preview a change before saving it. |

Model tests (the stapler benchmark cases) open from the link in the page footer.

### Budget categories

Each order line is mapped from its UNSPSC commodity code to a standard budget category: **Capital outlay**, **Contracts & services**, **Supplies & materials**, **Information technology**, **Energy & utilities**, and **Debt & pass-through** (bond payments and wholesale water purchases, kept outside the plan). The page explains each category.

### How the plan is built

- **Contracts & services, supplies and IT** start from FY2025 and grow at the average of the two recent growth rates (FY2025 vs FY2024, and Jul–Dec 2025 vs Jul–Dec 2024), capped at ±10% a year.
- **Capital outlay and energy** use their FY2024–FY2025 average, because large orders make them jump between years.
- **One-time projects** (single orders of $1M+ that did not recur) are planned as a separate allowance: the FY2024–FY2025 average.
- Every rate and the allowance can be changed. Staff costs are not in purchase-order data.

Python computes every figure. A language model, when configured, only interprets chat questions.

## Application code

- [Web server](application/procurement_studio.py)
- Budget tab: [procurement_finance.py](application/procurement_finance.py) and [finance.js](application/web/finance.js)
- Order history: [procurement_history.py](application/procurement_history.py) and [history.js](application/web/history.js)
- Item planner: [request router](application/procurement_chat.py) and [chat.js](application/web/chat.js)
- [Source and fields for the bundled data](data/README.md)

## Setup

Use Python 3.10 or later. Run this from the repository root and open the address it prints. The offline version needs only the standard library and the bundled data.

```sh
python3 -B application/procurement_studio.py
```

To let a language model interpret chat questions, start the server with an OpenAI key or an MIT Parley key:

```sh
python3 -B application/procurement_studio.py --prompt-api-key
```

Paste the key at the hidden prompt. A Parley key (`sk-parley-…`) routes requests through `parley.api.mit.edu` and uses `gpt-5.4-mini`. You can also set `PARLEY_API_KEY` or `OPENAI_API_KEY` in the environment instead. The key is held only while the server runs.

## Try it

- **Budget:** open Fleet Op & Energy. Read the fuel relabeling check, click "Passenger motor vehicles" under *What changed*, then ask "If I have to cut 10%, where does it come from?" Edit a rate in the plan worksheet, save it, and download the memo.
- **Budget:** open Public Utilities and choose **Include** on the data check. $339.7M of FY2024 water purchases and debt payments recorded without a department are added back, and the raw year-over-year change drops from +82.6% to −3.8%.
- **Order history:** choose Fleet Op & Energy and the *Capital outlay* category to see which vehicles and machines make up the spend.
- **Item planner:** ask "Forecast Staples Recycled Copy Paper (KAR) for the first quarter of 2026", reply "Library", compare $80 per unit with a $200 subscription that includes 3 units, then ask "What if demand is reduced by 40%?" and confirm.

## Evaluation

```sh
PYTHONPATH=application python3 -B evaluation/procurement_evaluation.py --mode offline
```

All 30 offline checks of the item planner pass. The live run (17 checks, GPT through Parley, December 6, 2026) passed 17 of 17 and then 16 of 17; the occasional failure is a bare date reply ("2026-01-01") that the model sometimes misreads. See [evaluation/README.md](evaluation/README.md). The Budget tab has no automated tests yet.

## Documents

- [System architecture](Docs/system-architecture.pdf)
- [Setup instructions](Docs/setup-instructions.pdf)
- [Usage guide](Docs/usage-guide.pdf)
- Slide deck: `Budget Studio - Project 2.pptx`
