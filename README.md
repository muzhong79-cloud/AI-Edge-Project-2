# Budget Studio

MIT 15.071 · Project 2 · Mu Zhong, Thea Wang

An agentic AI tool for the **Purchasing Manager at the City of San Diego**: it explains why a department's purchasing spend changed, flags risks, and drafts a FY2026–FY2027 non-personnel budget from the department's own purchase-order history (January 2023 – December 2025). This README is for the data scientist or engineer who will run, test or extend it.

## Architecture

```
question ─► LLM planner ─► structured plan ─► Python tools ─► preview ─► manager saves or discards
            (or offline     {1–4 steps, targets,  (run in order,    (nothing is written
             rules)          stated values}        from order lines) without confirmation)
```

- **The model plans; it never computes.** An OpenAI Responses API call returns JSON validated against a schema: one tool, or a plan of up to four tools for a request like "Get me ready for the budget meeting", plus the values the user stated (growth, cut or deferral percentages). Messages with several questions are split in code and each is routed, so none is dropped. Saving is never part of a plan. Budget tab: 11 tools (explain a change, category contents, list lines, vendor risk, timing, forecast method, scenario, cut target, save plan, data checks, summary). Item planner: 7.
- **Python computes everything** from the order lines: category mapping (UNSPSC code → six budget categories), year-over-year drivers, relabel and missing-department checks, vendor concentration and the plan formula.
- **Changes are previews.** A scenario or demand change is shown with its effect; only an explicit confirmation saves a new plan version.
- **Fallback.** Without an API key, keyword rules produce the same structured request. On the Budget tab they also take over when a model call fails; the Item planner reports the error instead.

| Component | Files |
|---|---|
| Web server and API | [procurement_studio.py](application/procurement_studio.py) |
| Budget tab: data, tools, router | [procurement_finance.py](application/procurement_finance.py), [finance.js](application/web/finance.js) |
| Order history | [procurement_history.py](application/procurement_history.py), [history.js](application/web/history.js) |
| Item planner agent | [procurement_chat.py](application/procurement_chat.py), [chat.js](application/web/chat.js) |
| Model calls (OpenAI or MIT Parley) | [procurement_llm_adapter.py](application/procurement_llm_adapter.py) |
| Data source and fields | [data/README.md](data/README.md) |

**Plan formula.** Contracts & services, supplies and IT start from FY2025 and grow at the average of two recent growth rates, capped at ±10% a year. Capital and energy use their FY2024–FY2025 average. One-time orders ($1M+ that did not recur) become a separate allowance. Every rate can be changed.

## Setup

Python 3.10+, standard library only; the data is bundled (`data/san_diego_2023_2025.csv.gz`). From the repository root:

```sh
python3 -B application/procurement_studio.py                    # offline rules
python3 -B application/procurement_studio.py --prompt-api-key   # GPT routing; key is held in memory only
```

Open http://127.0.0.1:8765. A Parley key (`sk-parley-…`) routes through `parley.api.mit.edu` with `gpt-5.4-mini`; `PARLEY_API_KEY` or `OPENAI_API_KEY` also work. The first page load reads the CSV (about 10 seconds).

## Usage

Budget tab, Fleet Op & Energy: click "Get me ready for the budget meeting", click a row under *What changed*, ask "Plan for fuel +8% and defer 20% of capital", then save and download the memo. The Item planner then acts on what the budget surfaces, one item at a time: forecast demand, compare quotes, preview a change. The [usage guide](docs/usage-guide.pdf) covers all three tabs.

## Evaluation

```sh
PYTHONPATH=application python3 -B evaluation/budget_evaluation.py --mode offline   # or --mode live
PYTHONPATH=application python3 -B evaluation/procurement_evaluation.py --mode offline
```

| Check | Offline rules | GPT via Parley |
|---|---:|---:|
| Budget routing, 20 questions | 17 / 20 | 20 / 20 |
| Budget multi-step plans, 5 requests | 4 / 5 | 4 / 5 |
| Budget figures recomputed from order lines | 11 / 11 | 11 / 11 |
| Item planner, multi-turn | 30 / 30 | 17 / 17, 16 / 17 |

Failure modes, transcripts and the forecast backtest are in [evaluation/README.md](evaluation/README.md).

## Limitations

- Purchase orders are commitments, not payments; staff costs are not included.
- The forecast method did not beat a recent-orders benchmark in the 2025 backtest.
- The offline rules miss paraphrases and cannot combine a scenario with other tools; the model's multi-step plans can skip a step.
- Vendor names are withheld in the source data, so vendor risk is by share only.

## Documents

[System architecture](docs/system-architecture.pdf) · [Setup instructions](docs/setup-instructions.pdf) · [Usage guide](docs/usage-guide.pdf) · Slides: `AI Edge - Project 2.pptx` (presentation) and `Budget Studio - 2-min Video.pptx` (video)
