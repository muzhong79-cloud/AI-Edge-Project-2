"""Backtest simple order-quantity forecasts on recurring office-supply lines."""

from collections import defaultdict
from decimal import Decimal, InvalidOperation
from functools import lru_cache
from statistics import mean

from procurement_history import DATA, YEARS, read_lines

METHODS = {
    "recent": "Recent order volume",
    "seasonal": "Same months last year",
}


# Order history runs from January 2023 (month 0) to December 2025 (month 35).
# Forecasts cover every calendar month, quarter and year from January 2026 to December 2027.
FIRST_YEAR, LAST_YEAR = 2026, 2027
HORIZONS = (1, 3, 12)
MONTH_NAMES = ("January", "February", "March", "April", "May", "June", "July",
               "August", "September", "October", "November", "December")


def estimate(values, start, horizon, method, end=None):
    """Estimate orders for months start..start+horizon using data recorded before month end."""
    end = start if end is None else end
    if method == "recent":
        return sum(values[end - horizon:end])
    # Same calendar months in the most recent year with recorded orders.
    seasonal = end - 12 + (start - end) % 12
    return sum(values[seasonal:seasonal + horizon])


def errors(values, starts, horizon, method):
    return mean(abs(estimate(values, start, horizon, method) - sum(values[start:start + horizon]))
                for start in starts)


def forecast(values, horizon):
    validation = range(12, 24, horizon)
    testing = range(24, 36, horizon)
    selected = min(METHODS, key=lambda method: errors(values, validation, horizon, method))
    future = range(36, 36 + 12 * (LAST_YEAR - FIRST_YEAR + 1), horizon)
    return {
        "horizon": horizon,
        "method": METHODS[selected],
        "quantities": [estimate(values, start, horizon, selected, end=36) for start in future],
        "holdout_mae": errors(values, testing, horizon, selected),
        "recent_mae": errors(values, testing, horizon, "recent"),
        "holdout_windows": len(testing),
    }


def window_label(year, start_month, months):
    if months == 12:
        return f"Full year {year}"
    if months == 3:
        quarter = (start_month - 1) // 3 + 1
        return f"Q{quarter} {year} ({MONTH_NAMES[start_month - 1]}–{MONTH_NAMES[start_month + 1]})"
    return f"{MONTH_NAMES[start_month - 1]} {year}"


def window_error(year, start_month, months):
    """Explain why a window is not one of the supported calendar periods, or return None."""
    if months not in HORIZONS:
        return "unsupported length"
    if not FIRST_YEAR <= year <= LAST_YEAR:
        return "outside range"
    if not 1 <= start_month <= 12 or (start_month - 1) % months:
        return "not a calendar period"
    return None


def window_forecast(item, year, start_month, months):
    """Return the forecast for one supported calendar month, quarter or year."""
    model = next(result for result in item["results"] if result["horizon"] == months)
    offset = (year - FIRST_YEAR) * 12 + start_month - 1
    return {
        "year": year, "start_month": start_month, "horizon": months,
        "label": window_label(year, start_month, months),
        "quantity": model["quantities"][offset // months],
        "months_ahead": offset,
        **{key: model[key] for key in ("method", "holdout_mae", "recent_mae", "holdout_windows")},
    }


@lru_cache(maxsize=1)
def office_forecasts():
    lines, _ = read_lines(DATA)
    series = defaultdict(lambda: [0.0] * 36)
    annual_costs = defaultdict(lambda: defaultdict(lambda: [Decimal(0), Decimal(0), 0]))
    for facts, departments in lines.values():
        date, code, label, description, _, quantity, unit, _, total = facts
        if len(departments) != 1 or not (description and unit):
            continue
        # The published commodity families cover paper, office equipment and art/writing supplies.
        if not code.startswith(("1411", "441", "6012")):
            continue
        try:
            qty = Decimal(quantity)
        except InvalidOperation:
            continue
        if not qty.is_finite() or qty <= 0:
            continue
        month = (int(date[:4]) - 2023) * 12 + int(date[5:7]) - 1
        key = (next(iter(departments)), code, description, unit)
        series[key][month] += float(qty)
        annual = annual_costs[key][date[:4]]
        try:
            amount = Decimal(total)
            if not amount.is_finite() or amount <= 0:
                raise InvalidOperation
        except InvalidOperation:
            annual[2] += 1
        else:
            annual[0] += amount
            annual[1] += qty

    results = []
    for (department, code, description, unit), values in series.items():
        active_months = sum(value > 0 for value in values[:24])
        if active_months < 12:
            continue
        costs = annual_costs[(department, code, description, unit)]
        unit_costs = {year: float(amount / quantity)
                      for year, (amount, quantity, invalid) in costs.items() if quantity and not invalid}
        results.append({
            "department": department, "code": code, "item": description, "unit": unit,
            "active_months": active_months, "results": [forecast(values, horizon) for horizon in HORIZONS],
            "unit_costs": unit_costs,
            "order_quantities": {year: sum(values[12 * index:12 * (index + 1)])
                                 for index, year in enumerate(YEARS)},
        })
    return sorted(results, key=lambda item: (item["department"], item["item"], item["unit"], item["code"]))
