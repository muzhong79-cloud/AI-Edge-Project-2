# Evaluation

Two sets of checks: the **Budget tab** (the department budget and its chat) and the **Item planner** tab. The Order history tab has no automated tests.

## Budget tab

```sh
PYTHONPATH=application python3 -B evaluation/budget_evaluation.py --mode offline
PYTHONPATH=application python3 -B evaluation/budget_evaluation.py --mode live
```

**Routing (20 questions, Fleet Op & Energy).** Each question goes through the same entry point as the chat panel. A check passes when the router picks the expected tool, extracts the stated numbers (growth, deferral or cut percentages, fiscal year), and the reply contains the expected figure. Fifteen questions use the wording of the suggested prompts; the last five are paraphrases that avoid the offline rules' keywords.

**Multi-step requests (5).** A request that needs several tools ("Get me ready for the FY2027 budget meeting", or two questions in one message) becomes a plan of up to four existing tools, run in order; the reply shows the plan and one section per step. A message with several questions is split in code and each question is routed separately, so none is dropped. A check passes when the plan contains a tool for every part of the request (order is free, since the questions are independent), has at most four steps, never includes saving, and leaves the saved plan unchanged.

**Figures (11 checks).** Key numbers are recomputed directly from the department's order lines and compared with what the tab reports: the FY2024 and FY2025 totals (−8.1%), category changes summing to the total, the combined fuel change across four labels (−$5.0M), single-vendor reliance (21 of 28 categories over $250K), the scenario preview against the plan formula ($110.6M for fuel +8% and 20% of capital deferred), no save without confirmation, the 10% cut amount, first-half capital timing (−40.2%), and Public Utilities with and without unassigned lines matched (+82.6% → −3.8%). Figure checks always use the offline rules, because they test calculations rather than interpretation.

| Run (December 7, 2026) | Routing | Multi-step | Figures |
|---|---:|---:|---:|
| Offline rules | 17 / 20 | 4 / 5 | 11 / 11 |
| GPT (`gpt-5.4-mini` through MIT Parley) | 20 / 20 | 4 / 5 | 11 / 11 |

Results: [offline](budget_offline_results.json), [live](budget_live_results.json).

**What the evaluation changed.** The first live runs (single-tool router only) scored 19 / 20: "What drove the change?" failed twice, once answered for energy only and once sent back for clarification. A first multi-step run planned only 1 of 5 requests correctly: the model often answered the first of two questions and dropped the second, and turned "Give me an overview" into a four-step briefing. Two fixes followed: examples for these cases in the routing instructions, and splitting multi-question messages in code before routing. The table shows the results after both.

**Failure modes.**
- *Offline rules miss paraphrases.* "How come we spent less on vehicles…", "Where would a 5% reduction come from?" and "Walk me through how next year's numbers are built" all return the help message instead of an answer. The failure is safe (no wrong number) but unhelpful; the model handles all three.
- *Offline rules cannot combine a scenario with other tools.* "Brief me on this department, then preview fuel +8% for FY2027" runs only the preview; any message with a rate is treated as one scenario.
- *The model's briefing plan can skip a step a manager expects.* In the final live run, "Get me ready for the FY2027 budget meeting" planned the forecast method, vendor risk and timing, but not what changed.
- *The model's reading of a scenario can vary between calls.* In one live run, "Plan for fuel +8% and defer 20% of capital" previewed $111.3M instead of $110.6M. The preview is shown before anything is saved, so the manager sees the assumptions before approving; this is why every change is a preview first.
- By design, the model returns only a structured request (tools, targets and stated values); every figure in a reply is computed by Python from the order lines, and a multi-step plan can never save.

## Item planner: end-to-end checks

Run these commands from the repository root.

```sh
PYTHONPATH=application python3 -B evaluation/procurement_evaluation.py --mode offline
PYTHONPATH=application python3 -B evaluation/procurement_evaluation.py --mode live
```

The first command runs the local deterministic parser. The second requires `OPENAI_API_KEY` or `PARLEY_API_KEY` and uses the configured model to interpret the same inputs; it skips the 13 checks that depend on the offline market snapshot, so it runs 17. On December 6, 2026, two live runs with `gpt-5.4-mini` through MIT Parley passed 17 of 17 and 16 of 17. The one failure was the bare date reply "2026-01-01" after a supplier price notice, which the model sometimes does not read as the effective date. The live transcript was not saved. The [offline transcript](offline_results.json) contains the inputs, returned responses and state, and check results.

| Check | Expected output |
|---|---|
| Ask for the Library paper forecast | 3 KAR for the first quarter of 2026 |
| Check a 5% threshold, then a 4% threshold | No search at 5%; public search link at 4%, because weighted cost rose by 4.27% |
| Compare the illustrative $80 unit quote and $200 subscription | At three units, $240 versus $200; confirmed demand remains unchanged |
| Ask what would happen if demand fell 40% | Show the revised comparison and retain the prior confirmed state |
| Explicitly confirm the 40% cut | Record 1.8 expected units, round purchasing to two whole units, and compare $160 versus $200 |
| Omit both department and item | Ask for clarification |
| Ask for a six-month forecast | Explain the supported horizon and return no estimate |
| Ask for Q3 2027, the full year 2027 and March 2027 | 3 KAR, 23 KAR and a one-month estimate, each flagged as further past the data than the backtest |
| Ask for Q1 2028 | Explain that forecasts end in December 2027 and return no estimate |
| Report a supplier increase without terms, then supply the price | Ask first for the new price and exact date, then for the remaining date only |
| Supply an effective date at the start of the window | Compare $300 for three units with the $240 baseline and $200 subscription; preserve the baseline quote |
| Supply dates inside or after the forecast window | Ask for the before-and-after order quantities for a mid-window change; show zero impact for a later start |

**Result:** 30 of 30 offline checks passed. The 13 additional checks exercise short clarification, partial quotes, confirmation, supplier evidence, budget and delivery carryover, and changing products. The threshold checks and supplier-notice turns are scored separately. A separate exploratory paraphrase, “Could you estimate how many cartons the Library will need for the next quarter?”, returned a general clarification prompt. The offline router has limited vocabulary. These checks measure selected behavior on fixed prompts.

## Regressions covered by the expanded offline run

| Conversation | Expected behavior |
|---|---|
| Forecast paper, then reply “Library” | Retain the product and period. Forecast 3 KAR for the selected department. |
| Provide $80 per unit and a $200 subscription, then reply “3 units” | Ask only for the included quantity. Compare $240 with $200 after the answer. |
| Preview a 40% cut, then say “Yes, confirm that” | Save 1.8 expected units as v2. A second short confirmation makes no further change. |
| Compare 10 cartons, set an $800 budget, then add 3 cartons | Retain the budget and report overages of $194.37 and $320.60. |
| Require delivery, then switch to toner | Retain existing paper requirements during the delivery follow-up. Clear the paper comparison for toner and report missing verified listings. |

**Supplier notice regression.** The earlier version returned a general clarification after the price notice. The revised router asks for the new unit price and exact effective date and carries partially supplied terms to the next turn. The scenario evaluator compares the new cost with the original quote in a fixed demand window. A mid-window price change requires additional order timing data.

## Design references

- [Drossman, Jacquillat, and Martin's interactive optimization companion](https://github.com/joshddrossman/LLMforIO) uses bounded tools and saves turn-by-turn evaluation records. The item planner checks both what the assistant says and whether the saved state changes.
- [Microsoft OptiGuide's what-if implementation](https://github.com/microsoft/OptiGuide/tree/main/what-if/optiguide) separates the original result, scenario execution, and interpretation. The item planner uses a fixed Python evaluator for baseline-to-scenario comparisons.
- [OptiMUS v0.1](https://github.com/teshnizi/OptiMUS/tree/optimus-v0.1) includes formulation and validation stages. The item planner uses explicit input checks before calculating cost.
- [Optimization Meets Participation](https://conference2025.eaamo.org/conference_information/accepted_papers/papers/optimization_meets_participation.pdf) motivates showing an alternative before the buyer confirms a revised requirement.

## Forecast backtest

The tool matched recurring series by department, commodity code, item description, and order unit. It chose between the most recent window and the same months last year using 2024, then tested the selected method against the recent-orders benchmark in 2025. Months with no recorded orders were assigned zero. Mean absolute error was calculated separately for each series and horizon. Each test forecast was made just before its window. Forecasts now run from January 2026 to December 2027, so windows that start later than January 2026 project further ahead than the test measured. Their real error is likely larger.

| Horizon | Lower MAE | Equal MAE | Higher MAE |
|---|---:|---:|---:|
| One month | 19 | 87 | 52 |
| Three months | 16 | 84 | 58 |

Each row compares the selected method with the recent-orders benchmark across 158 eligible series. For full-year windows the two methods use the same 12 months, so their errors are identical for all 158 series. Model selection did not reliably improve accuracy on held-out data.

## Pilot

Compare the assistant with the team's spreadsheet workflow using the same historical orders and supplier quotes. Track time to reach a reviewable decision, calculation and requirement errors, and delivered cost for equivalent products. Record supplier, packaging, and eligibility information before comparing actual costs. A buyer should approve any sourcing change or commitment.
