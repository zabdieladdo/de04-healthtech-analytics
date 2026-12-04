#!/usr/bin/env python3

import csv
import sys
from decimal import Decimal
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
EVIDENCE = ROOT / "dev_notes/evidence/reporting_q04"

EXPECTED = {
    "billing_records": 136612,
    "total_charged": Decimal("265274207.01"),
    "total_paid": Decimal("183612932.65"),
    "suspected_excess_records": 420,
    "orphan_encounter_records": 311,
    "suspected_excess_charges": Decimal("872820.60"),
    "suspected_excess_payments": Decimal("596784.22"),
    "hypothetical_dedup_records": 136192,
    "hypothetical_dedup_charges": Decimal("264401386.41"),
    "hypothetical_dedup_payments": Decimal("183016148.43"),
}

COUNT_FIELDS = {
    "billing_records",
    "suspected_excess_records",
    "orphan_encounter_records",
    "hypothetical_dedup_records",
}

FAILURES = []


def check(label, passed):
    print(f"{'PASS' if passed else 'FAIL'}: {label}")
    if not passed:
        FAILURES.append(label)


def read_csv(path):
    with path.open(newline="", encoding="utf-8") as f:
        return list(csv.DictReader(f))


def decimal_sum(rows, field):
    return sum(
        (Decimal(row[field]) for row in rows),
        Decimal("0")
    )


def validate(factor, policy):
    path = EVIDENCE / f"q04_{factor}x_{policy}.csv"

    if not path.exists():
        check(f"{factor}x {policy}: evidence exists", False)
        return

    rows = read_csv(path)

    check(
        f"{factor}x {policy}: non-empty results",
        len(rows) > 0
    )

    check(
        f"{factor}x {policy}: expected columns",
        bool(rows) and all(
            field in rows[0]
            for field in (
                "billing_records",
                "total_charged",
                "total_paid",
                "suspected_excess_records",
                "orphan_encounter_records",
                "hypothetical_dedup_charges",
                "hypothetical_dedup_payments",
                "headline_charges",
                "headline_payments",
                "duplicate_policy",
            )
        )
    )

    if not rows:
        return

    check(
        f"{factor}x {policy}: correct policy",
        all(r["duplicate_policy"] == policy for r in rows)
    )

    # Every source billing record must appear exactly once.
    check(
        f"{factor}x {policy}: billing record total",
        sum(int(r["billing_records"]) for r in rows)
        == EXPECTED["billing_records"] * factor
    )

    for field, expected in EXPECTED.items():
        actual = (
            sum(int(r[field]) for r in rows)
            if field in COUNT_FIELDS
            else decimal_sum(rows, field)
        )

        check(
            f"{factor}x {policy}: {field}",
            actual == expected * factor
        )

    # Headline policy must select the correct financial measures.
    if policy == "as_recorded":
        expected_charges = EXPECTED["total_charged"] * factor
        expected_payments = EXPECTED["total_paid"] * factor
    else:
        expected_charges = (
            EXPECTED["hypothetical_dedup_charges"] * factor
        )
        expected_payments = (
            EXPECTED["hypothetical_dedup_payments"] * factor
        )

    check(
        f"{factor}x {policy}: headline charges",
        decimal_sum(rows, "headline_charges") == expected_charges
    )

    check(
        f"{factor}x {policy}: headline payments",
        decimal_sum(rows, "headline_payments") == expected_payments
    )

    # Every monthly and specialty group must be unique.
    keys = [
        (r["billing_month"], r["specialty_id"])
        for r in rows
    ]

    check(
        f"{factor}x {policy}: unique monthly specialty groups",
        len(keys) == len(set(keys))
    )


def main():
    print("========== Q04 REPORTING ACCEPTANCE ==========")

    for factor in (1, 4, 12):
        for policy in ("as_recorded", "net"):
            validate(factor, policy)

    print("\n========== FINAL RESULT ==========")

    if FAILURES:
        print(f"FAILED: {len(FAILURES)} checks")
        for failure in FAILURES:
            print(" -", failure)
        return 1

    print("ALL Q04 REPORTING ACCEPTANCE CHECKS PASSED.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
