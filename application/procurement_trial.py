"""A reproducible why, what-if, and confirmed-change procurement example."""

from decimal import Decimal
from functools import lru_cache

from procurement_history import DATA, read_lines

DEPARTMENT = "City Treasurer"
DESCRIPTION = "HP Original Standard Yield Laser Toner C"
CODE = "44103103"

# Hypothetical USD quotes in cents, rounded spot price close to the 2025
# historical order value per unit. Both quotes assume OEM toner.
SPOT_CENTS = 11000
SUBSCRIPTION_CENTS = 50000
INCLUDED = 5
OVERAGE_CENTS = 11000


def evaluate(quantity):
    spot = SPOT_CENTS * quantity
    subscription = SUBSCRIPTION_CENTS + OVERAGE_CENTS * max(0, quantity - INCLUDED)
    return {
        "quantity": quantity, "spot_cents": spot, "subscription_cents": subscription,
        "recommended": "subscription" if subscription < spot else "pay per unit",
        "difference_cents": abs(spot - subscription),
    }


@lru_cache(maxsize=1)
def toner_trial():
    lines, _ = read_lines(DATA)
    annual = {}
    matches = []
    for (order, item), (facts, departments) in lines.items():
        date, code, label, description, vendor, quantity, unit, net, total = facts
        year = date[:4]
        if (year in {"2024", "2025"} and departments == {DEPARTMENT}
                and (code, description, unit) == (CODE, DESCRIPTION, "EA")):
            matches.append((order, item, date))
            qty, amount = annual.get(year, (Decimal(0), Decimal(0)))
            annual[year] = (qty + Decimal(quantity), amount + Decimal(total))
    history = {}
    for year in ("2024", "2025"):
        quantity, value = annual.get(year, (0, 0))
        if not quantity or quantity != int(quantity):
            raise ValueError(f"No usable comparable toner quantity for {year}.")
        history[year] = {"quantity": int(quantity), "value_cents": int(value * 100),
                         "value_per_unit_cents": int((value * 100 / quantity).to_integral_value())}
    initial_quantity = history["2025"]["quantity"]
    revised_quantity = int(Decimal(initial_quantity) * Decimal("0.8"))
    return {
        "department": DEPARTMENT, "description": DESCRIPTION, "code": CODE,
        "history": history,
        "source_lines": [{"order": order, "item": item, "date": date}
                         for order, item, date in sorted(matches, key=lambda row: row[2])],
        "quotes": {"spot_cents": SPOT_CENTS, "subscription_cents": SUBSCRIPTION_CENTS,
                   "included": INCLUDED, "overage_cents": OVERAGE_CENTS},
        "steps": [
            {"action": "why", "version": 1, "confirmed_quantity": initial_quantity},
            {"action": "preview", "version": 1, "confirmed_quantity": initial_quantity,
             "assessment": evaluate(initial_quantity)},
            {"action": "commit", "version": 2, "confirmed_quantity": revised_quantity,
             "assessment": evaluate(revised_quantity)},
        ],
    }
