"""Aggregate full calendar years of San Diego purchase-order lines for the studio."""

import csv
import gzip
from collections import Counter, defaultdict
from decimal import Decimal, InvalidOperation
from functools import lru_cache
from pathlib import Path

DATA_DIR = Path(__file__).resolve().parents[1] / "data"
SNAPSHOT = DATA_DIR / "san_diego_2023_2025.csv.gz"
DATA = SNAPSHOT if SNAPSHOT.is_file() else DATA_DIR / "raw/san_diego_purchase_order_vendors.csv"
YEARS = ("2023", "2024", "2025")
ALL = ""
UNKNOWN = "Unspecified department"
SHARED = "Multiple departments (unallocated)"


def read_lines(path):
    audit = Counter()
    lines = {}
    ambiguous = set()
    source_file = gzip.open(path, "rt", encoding="utf-8-sig", newline="") if path.suffix == ".gz" else path.open(encoding="utf-8-sig", newline="")
    with source_file as source:
        for row in csv.DictReader(source):
            date = row["DOCUMENT_DATE"].strip()
            if date[:4] not in YEARS:
                continue
            audit["source_rows"] += 1
            key = (row["PURCHASING_DOCUMENT"].strip(), row["ITEM"].strip())
            if not all(key):
                audit["missing_id_rows"] += 1
                continue
            # Ignore vendor contact information. Department is handled separately
            # because the same purchase line can be listed under multiple departments.
            facts = tuple(row[field].strip() for field in (
                "DOCUMENT_DATE", "COMMODITY_CODE", "COMMODITY_CODE_DESCRIPTION",
                "SHORT_TEXT", "VENDOR_NUMBER", "ORDER_QUANTITY", "ORDER_UNIT",
                "NET_PRICE", "EFFECTIVE_PRICE",
            ))
            department = row["DEPARTMENT"].strip()
            if key not in lines:
                lines[key] = (facts, {department} if department else set())
                continue
            previous, departments = lines[key]
            if previous != facts:
                ambiguous.add(key)
            elif department:
                departments.add(department)
            audit["repeated_rows"] += 1
    audit["conflicting_lines_excluded"] = len(ambiguous)
    for key in ambiguous:
        del lines[key]
    return lines, audit


def aggregate(path):
    lines, audit = read_lines(path)
    totals = defaultdict(Counter)
    counts = defaultdict(Counter)
    labels = defaultdict(Counter)
    for facts, departments in lines.values():
        date, code, label, _, _, _, _, _, price = facts
        try:
            amount = Decimal(price)
            if not amount.is_finite():
                raise InvalidOperation
            cents = int((amount * 100).to_integral_value())
        except InvalidOperation:
            audit["invalid_amount_lines_excluded"] += 1
            continue
        if len(departments) > 1:
            audit["multiple_department_lines"] += 1
            department = SHARED
        else:
            department = next(iter(departments), UNKNOWN)
        audit["included_lines"] += 1
        labels[code][label or "Unspecified commodity"] += 1
        for scope in (ALL, department):
            key = (scope, date[:4])
            totals[key][code] += cents
            counts[key][code] += 1
    return totals, counts, {code: names.most_common(1)[0][0] for code, names in labels.items()}, audit


@lru_cache(maxsize=1)
def historical_baseline(path=DATA):
    totals, counts, labels, audit = aggregate(path)
    departments = sorted({scope for scope, _ in totals if scope})
    scopes = {}
    for scope in [ALL, *departments]:
        annual = {}
        for year in YEARS:
            key = (scope, year)
            categories = [
                {"code": code, "name": labels[code], "cents": cents, "lines": counts[key][code]}
                for code, cents in totals[key].most_common()
            ]
            annual[year] = {"cents": sum(totals[key].values()), "lines": sum(counts[key].values()),
                            "categories": categories}
        scopes[scope] = annual
    return {"years": YEARS, "departments": departments, "scopes": scopes, "audit": dict(audit)}
