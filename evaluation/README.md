# Evaluation

These checks cover the **Item planner** tab (the conversational assistant). The Budget and Order history tabs have no automated tests yet.

## End-to-end checks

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
