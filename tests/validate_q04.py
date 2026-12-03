"""Independent Q04 financial reconciliation using Decimal."""

import argparse
import csv
import io
import subprocess

from decimal import Decimal
from pathlib import Path

from q04_streaming import (
    stream_rows,
    attribute_bills,
    flag_duplicates,
)

ROOT = Path(__file__).resolve().parents[1]
BASELINE = ROOT / "sql/baseline/q04_monthly_revenue.sql"
ZERO = Decimal("0.00")

FIELDS = [
    "billing_records",
    "total_charged",
    "total_paid",
    "charge_payment_difference",
    "suspected_excess_records",
    "suspected_excess_charges",
    "suspected_excess_payments",
    "hypothetical_dedup_records",
    "hypothetical_dedup_charges",
    "hypothetical_dedup_payments",
]

COUNT_FIELDS = {
    "billing_records",
    "suspected_excess_records",
    "hypothetical_dedup_records",
}

REASON_FIELDS = [
    "missing_encounter_records",
    "orphan_encounter_records",
    "missing_specialty_records",
    "unmapped_specialty_records",
]

ALL_FIELDS = FIELDS + REASON_FIELDS
INTEGER_FIELDS = COUNT_FIELDS | set(REASON_FIELDS)

EXPECTED = {
    "billing_records": 136612,
    "total_charged": Decimal("265274207.01"),
    "total_paid": Decimal("183612932.65"),
    "charge_payment_difference": Decimal("81661274.36"),
    "suspected_excess_records": 420,
    "suspected_excess_charges": Decimal("872820.60"),
    "suspected_excess_payments": Decimal("596784.22"),
    "hypothetical_dedup_records": 136192,
    "hypothetical_dedup_charges": Decimal("264401386.41"),
    "hypothetical_dedup_payments": Decimal("183016148.43"),
    "missing_encounter_records": 0,
    "orphan_encounter_records": 311,
    "missing_specialty_records": 0,
    "unmapped_specialty_records": 0,
}

EXPECTED_UNKNOWN = {
    "billing_records": 311,
    "total_charged": Decimal("636177.56"),
    "total_paid": ZERO,
    "suspected_excess_records": 1,
    "suspected_excess_charges": Decimal("2705.77"),
    "suspected_excess_payments": ZERO,
}

CHECKS = []


def check(name, condition):
    passed = bool(condition)
    CHECKS.append(passed)
    print(f"{'PASS' if passed else 'FAIL'} | {name}")


def fetch(database, sql):
    command = [
        "docker", "compose", "exec", "-T", "db",
        "psql", "-X", "-q", "--csv",
        "-v", "ON_ERROR_STOP=1",
        "-U", "healthtech",
        "-d", database,
    ]

    result = subprocess.run(
        command,
        input=sql,
        cwd=ROOT,
        capture_output=True,
        text=True,
    )

    if result.returncode != 0:
        raise RuntimeError(result.stderr)

    return list(csv.DictReader(io.StringIO(result.stdout)))


def empty_group():
    return {
        field: 0 if field in INTEGER_FIELDS else ZERO
        for field in ALL_FIELDS
    }


def month_range(first, last):
    year, month = map(int, first.split("-")[:2])
    months = []

    while f"{year:04d}-{month:02d}-01" <= last:
        months.append(f"{year:04d}-{month:02d}-01")
        month += 1

        if month == 13:
            year += 1
            month = 1

    return months


def parse_metrics(row):
    return {
        field: (
            int(row[field])
            if field in INTEGER_FIELDS
            else Decimal(row[field])
        )
        for field in ALL_FIELDS
    }


def total(groups, field):
    start = 0 if field in INTEGER_FIELDS else ZERO
    return sum((g[field] for g in groups), start)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--database", required=True)
    parser.add_argument("--factor", type=int, default=1)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()

    if args.factor < 1:
        parser.error("factor must be positive")

    print("=== 1. INDEPENDENT SOURCE EXTRACTION ===")

    specialties = fetch(
        args.database,
        """
        SELECT specialty_id, specialty_name
        FROM clinical.specialties;
        """
    )

    source = fetch(
        args.database,
        """
        SELECT
            (SELECT COUNT(*) FROM clinical.encounters)
                AS encounter_count,
            (SELECT COUNT(DISTINCT encounter_id)
             FROM clinical.encounters)
                AS distinct_encounters,
            COUNT(*) AS billing_count,
            COUNT(DISTINCT billing_id) AS distinct_bills,
            COUNT(*) FILTER (
                WHERE billed_at IS NULL
                   OR charge_amount IS NULL
                   OR paid_amount IS NULL
            ) AS incomplete_bills,
            MIN(billed_at) AS first_date,
            MAX(billed_at) AS last_date
        FROM clinical.billing;
        """
    )[0]

    specialty_names = {
        r["specialty_id"]: r["specialty_name"]
        for r in specialties
    }

    check(
        "12 unique specialty identifiers",
        len(specialties) == len(specialty_names) == 12
    )

    check(
        "Unique encounter identifiers",
        int(source["encounter_count"])
        == int(source["distinct_encounters"])
    )

    check(
        "Unique billing identifiers",
        int(source["billing_count"])
        == int(source["distinct_bills"])
    )

    check(
        "Expected source billing count",
        int(source["billing_count"]) == 136612 * args.factor
    )

    check(
        "Billing dates and amounts complete",
        int(source["billing_count"]) > 0
        and int(source["incomplete_bills"]) == 0
    )

    if not all(CHECKS):
        raise SystemExit("Source prerequisites failed")

    first = source["first_date"][:7] + "-01"
    last = source["last_date"][:7] + "-01"

    months = month_range(first, last)

    specialty_names[""] = "Unattributed"

    reference = {
        (month, specialty): empty_group()
        for month in months
        for specialty in specialty_names
    }

    monthly_source = {
        month: {
            "billing_records": 0,
            "total_charged": ZERO,
            "total_paid": ZERO,
        }
        for month in months
    }

    print("\n=== 2. INDEPENDENT PYTHON AGGREGATION ===")

    encounter_sql = """
        COPY (
            SELECT encounter_id, specialty_id
            FROM clinical.encounters
            ORDER BY encounter_id
        ) TO STDOUT WITH (FORMAT csv, HEADER true);
    """

    billing_sql = """
        COPY (
            SELECT
                billing_id,
                encounter_id,
                charge_amount,
                paid_amount,
                payer_type,
                billed_at,
                payment_status,
                payer_type IS NULL AS payer_is_null,
                payment_status IS NULL AS status_is_null
            FROM clinical.billing
            ORDER BY encounter_id NULLS LAST, billing_id
        ) TO STDOUT WITH (FORMAT csv, HEADER true);
    """

    processed_bills = 0

    with stream_rows(args.database, encounter_sql) as encounters:
        with stream_rows(args.database, billing_sql) as bills:

            attributed = attribute_bills(
                encounters, bills, specialty_names
            )

            for (
                row,
                specialty,
                reason,
                charge,
                paid,
                duplicate,
            ) in flag_duplicates(attributed):

                processed_bills += 1
                month = row["billed_at"][:7] + "-01"
                group = reference[(month, specialty)]

                group["billing_records"] += 1
                group["total_charged"] += charge
                group["total_paid"] += paid

                monthly_source[month]["billing_records"] += 1
                monthly_source[month]["total_charged"] += charge
                monthly_source[month]["total_paid"] += paid

                if reason is not None:
                    group[reason] += 1

                if duplicate:
                    group["suspected_excess_records"] += 1
                    group["suspected_excess_charges"] += charge
                    group["suspected_excess_payments"] += paid

    if processed_bills != int(source["billing_count"]):
        raise RuntimeError(
            "Streamed billing count differs from source count"
        )

    print(f"Streamed billing records: {processed_bills}")

    for group in reference.values():
        group["charge_payment_difference"] = (
            group["total_charged"] - group["total_paid"]
        )

        group["hypothetical_dedup_records"] = (
            group["billing_records"]
            - group["suspected_excess_records"]
        )

        group["hypothetical_dedup_charges"] = (
            group["total_charged"]
            - group["suspected_excess_charges"]
        )

        group["hypothetical_dedup_payments"] = (
            group["total_paid"]
            - group["suspected_excess_payments"]
        )

    print("\n=== 3. BASELINE GRID VALIDATION ===")

    actual_rows = fetch(
        args.database,
        BASELINE.read_text()
    )

    actual = {
        (r["billing_month"], r["specialty_id"]):
            parse_metrics(r)
        for r in actual_rows
    }

    check("24 reporting months", len(months) == 24)

    check(
        "Expected billing month boundaries",
        first == "2024-09-01"
        and last == "2026-08-01"
    )

    check(
        "13 specialty categories",
        len(specialty_names) == 13
    )

    check("312 reporting rows", len(actual_rows) == 312)

    check(
        "Unique reporting keys",
        len(actual) == len(actual_rows)
    )

    check(
        "Complete reporting grid",
        actual.keys() == reference.keys()
    )

    check(
        "Specialty names match source",
        all(
            r["specialty_name"]
            == specialty_names.get(r["specialty_id"])
            for r in actual_rows
        )
    )

    print("\n=== 4. EXACT CELL-LEVEL COMPARISON ===")

    mismatches = []

    for field in ALL_FIELDS:
        field_errors = []

        for key in actual.keys() & reference.keys():
            if actual[key][field] != reference[key][field]:
                field_errors.append(
                    (
                        key,
                        field,
                        actual[key][field],
                        reference[key][field],
                    )
                )

        mismatches.extend(field_errors)

        check(
            f"Exact cell equality: {field}",
            actual.keys() == reference.keys()
            and not field_errors
        )

    for mismatch in mismatches[:10]:
        print("MISMATCH:", mismatch)

    print("\n=== 5. SOURCE RECONCILIATION ===")

    for field in [
        "billing_records",
        "total_charged",
        "total_paid",
    ]:
        check(
            f"Exact source reconciliation: {field}",
            total(actual.values(), field)
            == total(monthly_source.values(), field)
        )

    for month in months:
        groups = [
            group
            for key, group in actual.items()
            if key[0] == month
        ]

        check(
            f"Monthly reconciliation: {month}",
            all(
                total(groups, field)
                == monthly_source[month][field]
                for field in [
                    "billing_records",
                    "total_charged",
                    "total_paid",
                ]
            )
        )

    print("\n=== 6. EXPECTED SCALING TOTALS ===")

    for field, base in EXPECTED.items():
        observed = total(actual.values(), field)
        expected = base * args.factor

        check(
            f"{field}: actual={observed}, expected={expected}",
            observed == expected
        )

    print("\n=== 7. UNATTRIBUTED RECONCILIATION ===")

    unknown = [
        group
        for key, group in actual.items()
        if key[1] == ""
    ]

    check(
        "24 Unattributed reporting cells",
        len(unknown) == 24
    )

    for field, base in EXPECTED_UNKNOWN.items():
        observed = total(unknown, field)
        expected = base * args.factor

        check(
            f"Unattributed {field}: "
            f"actual={observed}, expected={expected}",
            observed == expected
        )

    print("\n=== 8. INTERNAL ACCOUNTING IDENTITIES ===")

    check(
        "Charge-payment differences reconcile",
        all(
            g["charge_payment_difference"]
            == g["total_charged"] - g["total_paid"]
            for g in actual.values()
        )
    )

    check(
        "Hypothetical record counts reconcile",
        all(
            0 <= g["suspected_excess_records"]
            <= g["billing_records"]
            and g["hypothetical_dedup_records"]
            == g["billing_records"]
            - g["suspected_excess_records"]
            for g in actual.values()
        )
    )

    check(
        "Hypothetical monetary amounts reconcile",
        all(
            g["hypothetical_dedup_charges"]
            == g["total_charged"]
            - g["suspected_excess_charges"]
            and g["hypothetical_dedup_payments"]
            == g["total_paid"]
            - g["suspected_excess_payments"]
            for g in actual.values()
        )
    )

    check(
        "Attribution reasons reconcile",
        all(
            sum(g[f] for f in REASON_FIELDS)
            == (g["billing_records"] if key[1] == "" else 0)
            for key, g in actual.items()
        )
    )

    print(
        f"\nRESULT: {sum(CHECKS)}/{len(CHECKS)} "
        "independent checks passed"
    )

    if not all(CHECKS):
        raise SystemExit(1)

    args.output.parent.mkdir(parents=True, exist_ok=True)

    with args.output.open("w", newline="") as handle:
        writer = csv.DictWriter(
            handle,
            fieldnames=list(actual_rows[0])
        )
        writer.writeheader()
        writer.writerows(actual_rows)

    print("Financial arithmetic: exact Decimal")
    print(f"Reporting groups validated: {len(actual)}")
    print(
        "Group-level metric comparisons: "
        f"{len(actual) * len(ALL_FIELDS)}"
    )
    print(f"Evidence saved: {args.output}")
    print("INDEPENDENT VALIDATION PASSED")


if __name__ == "__main__":
    main()
