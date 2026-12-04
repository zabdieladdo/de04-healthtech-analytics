#!/usr/bin/env python3

import csv
import sys
from decimal import Decimal
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
EVIDENCE = ROOT / "dev_notes/evidence/reporting_q03"
GOLDEN = ROOT / "tests/golden/q03_factor1.csv"

FACTORS = (1, 4, 12)
POLICIES = ("true", "false")

COUNT_FIELDS = (
    "headline_numerator",
    "headline_denominator",
    "b_all_numerator",
    "b_all_denominator",
    "b_excl_numerator",
    "b_excl_denominator",
    "c_numerator",
    "c_denominator",
    "a_numerator",
    "a_denominator",
)

INVARIANT_FIELDS = (
    "specialty_id",
    "specialty",
    "is_network_total",
    "observation_cutoff",
    "include_planned",
    "headline_rate_pct",
    "headline_rank",
    "b_all_rate_pct",
    "b_all_rank",
    "b_excl_rate_pct",
    "b_excl_rank",
    "planned_exclusion_delta_pp",
    "c_rate_pct",
    "a_rate_pct",
)

def read_csv(path):
    with path.open(newline="", encoding="utf-8") as f:
        reader = csv.DictReader(f)
        return reader.fieldnames, list(reader)

def norm(value):
    if value is None or value == "":
        return None
    try:
        return Decimal(value)
    except Exception:
        return value

def check(label, condition):
    print(f"{'PASS' if condition else 'FAIL'}: {label}")
    if not condition:
        failures.append(label)

failures = []

print("========== Q03 REPORTING ACCEPTANCE ==========")

results = {}

for factor in FACTORS:
    for policy in POLICIES:
        path = EVIDENCE / f"q03_{factor}x_{policy}.csv"

        if not path.exists():
            check(f"{factor}x {policy}: evidence exists", False)
            continue

        headers, rows = read_csv(path)
        results[(factor, policy)] = rows

        check(
            f"{factor}x {policy}: 13 reporting groups",
            len(rows) == 13,
        )

        check(
            f"{factor}x {policy}: correct policy",
            all(r["include_planned"] == ("t" if policy == "true" else "f")
                for r in rows),
        )

# Compare factor 1, planned included, against frozen golden output.
if (1, "true") in results and GOLDEN.exists():
    golden_headers, golden_rows = read_csv(GOLDEN)
    actual_headers, actual_rows = read_csv(
        EVIDENCE / "q03_1x_true.csv"
    )

    check("Golden Q03 column structure", actual_headers == golden_headers)
    check("Golden Q03 row count", len(actual_rows) == len(golden_rows))

    if actual_headers == golden_headers and len(actual_rows) == len(golden_rows):
        def row_key(r):
            sid = norm(r.get("specialty_id"))
            return (
                sid,
                r.get("specialty"),
                norm(r.get("is_network_total")),
            )

        golden_map = {row_key(r): r for r in golden_rows}
        actual_map = {row_key(r): r for r in actual_rows}

        equal = (
            golden_map.keys() == actual_map.keys()
            and all(
                norm(actual_map[k].get(col))
                == norm(golden_map[k].get(col))
                for k in golden_map
                for col in golden_headers
            )
        )

        check("1x planned=true matches frozen golden Q03", equal)
else:
    check("Golden Q03 reference available", False)

# Verify count multiplication and invariant metrics across scales.
for policy in POLICIES:
    if any((f, policy) not in results for f in FACTORS):
        continue

    base = results[(1, policy)]

    for factor in (4, 12):
        scaled = results[(factor, policy)]

        count_ok = len(base) == len(scaled) and all(
            norm(s[k]) == norm(b[k]) * factor
            for b, s in zip(base, scaled)
            for k in COUNT_FIELDS
        )
        check(f"{factor}x {policy}: all counts scale exactly", count_ok)

        invariant_ok = len(base) == len(scaled) and all(
            norm(s[k]) == norm(b[k])
            for b, s in zip(base, scaled)
            for k in INVARIANT_FIELDS
        )
        check(f"{factor}x {policy}: rates and rankings invariant", invariant_ok)

# Verify headline selection against the appropriate planned policy.
for factor in FACTORS:
    for policy in POLICIES:
        if (factor, policy) not in results:
            continue

        valid = True

        for r in results[(factor, policy)]:
            prefix = "b_all" if policy == "true" else "b_excl"

            for headline, selected in (
                ("headline_numerator", f"{prefix}_numerator"),
                ("headline_denominator", f"{prefix}_denominator"),
                ("headline_rate_pct", f"{prefix}_rate_pct"),
                ("headline_rank", f"{prefix}_rank"),
            ):
                if norm(r[headline]) != norm(r[selected]):
                    valid = False

        check(f"{factor}x {policy}: headline selection correct", valid)

print("\n========== FINAL RESULT ==========")

if failures:
    print(f"FAILED: {len(failures)} checks")
    for failure in failures:
        print(" -", failure)
    sys.exit(1)

print("ALL Q03 REPORTING ACCEPTANCE CHECKS PASSED.")
