import argparse
import csv
import io
import subprocess

from decimal import Decimal
from pathlib import Path

from validate_q04 import (
    BASELINE,
    ROOT,
    FIELDS,
    COUNT_FIELDS,
    ZERO,
)

GOLDEN = ROOT / "tests/golden/q04_factor1.csv"

REASON_FIELDS = [
    "missing_encounter_records",
    "orphan_encounter_records",
    "missing_specialty_records",
    "unmapped_specialty_records",
]

HEADLINE_FIELDS = [
    "headline_billing_records",
    "headline_charges",
    "headline_payments",
]

METRICS = FIELDS + REASON_FIELDS + HEADLINE_FIELDS

INTEGER_FIELDS = (
    COUNT_FIELDS
    | set(REASON_FIELDS)
    | {"headline_billing_records"}
)

EXPECTED_ATTRIBUTED = {
    "billing_records": 136301,
    "total_charged": Decimal("264638029.45"),
    "total_paid": Decimal("183612932.65"),
    "suspected_excess_records": 419,
    "suspected_excess_charges": Decimal("870114.83"),
    "suspected_excess_payments": Decimal("596784.22"),
}

EXPECTED_REASONS = {
    "missing_encounter_records": 0,
    "orphan_encounter_records": 311,
    "missing_specialty_records": 0,
    "unmapped_specialty_records": 0,
}

checks = []


def check(name, condition):
    passed = bool(condition)
    checks.append(passed)
    print(f"{'PASS' if passed else 'FAIL'} | {name}")


def fetch(database, sql, policy=None):
    command = [
        "docker", "compose", "exec", "-T", "db",
        "psql", "-X", "-q", "--csv",
        "-v", "ON_ERROR_STOP=1",
        "-U", "healthtech",
        "-d", database,
    ]

    if policy is not None:
        command.extend([
            "-v", f"duplicate_policy={policy}"
        ])

    result = subprocess.run(
        command,
        input=sql,
        cwd=ROOT,
        capture_output=True,
        text=True,
        check=True,
    )

    return list(csv.DictReader(io.StringIO(result.stdout)))


def number(row, field):
    if field in INTEGER_FIELDS:
        return int(row[field])

    return Decimal(row[field])


def total(rows, field):
    start = 0 if field in INTEGER_FIELDS else ZERO

    return sum(
        (number(row, field) for row in rows),
        start
    )


def key(row):
    return row["billing_month"], row["specialty_id"]


def indexed(rows):
    return {key(row): row for row in rows}


def write_csv(path, rows):
    path.parent.mkdir(parents=True, exist_ok=True)

    with path.open("w", newline="") as handle:
        writer = csv.DictWriter(
            handle,
            fieldnames=list(rows[0])
        )
        writer.writeheader()
        writer.writerows(rows)


def main():
    parser = argparse.ArgumentParser()

    parser.add_argument("--database", required=True)
    parser.add_argument("--factor", type=int, default=1)
    parser.add_argument("--output-dir", type=Path, required=True)
    parser.add_argument("--create-golden", action="store_true")

    args = parser.parse_args()

    if args.factor < 1:
        parser.error("factor must be positive")

    if args.create_golden and args.factor != 1:
        parser.error("Golden fixture requires factor 1")

    if args.create_golden and GOLDEN.exists():
        parser.error("Golden fixture already exists; refusing overwrite")

    if not args.create_golden and not GOLDEN.exists():
        parser.error("Golden fixture missing; create it at factor 1 first")

    print("=== 1. INDEPENDENT DECIMAL VALIDATION ===", flush=True)

    subprocess.run(
        [
            "python",
            str(ROOT / "tests/validate_q04.py"),
            "--database", args.database,
            "--factor", str(args.factor),
            "--output",
            str(args.output_dir / "independent_validated.csv"),
        ],
        cwd=ROOT,
        check=True,
    )

    check("Independent validator passed", True)

    print("\n=== 2. JOIN-GRAIN RECONCILIATION ===")

    audit = fetch(
        args.database,
        """
        WITH joined AS (
            SELECT
                b.billing_id,
                b.charge_amount,
                b.paid_amount
            FROM clinical.billing b
            LEFT JOIN clinical.encounters e
                ON b.encounter_id = e.encounter_id
            LEFT JOIN clinical.specialties s
                ON e.specialty_id = s.specialty_id
        )
        SELECT
            (SELECT COUNT(*) FROM clinical.billing)
                AS source_rows,

            COUNT(*) AS joined_rows,

            COUNT(DISTINCT billing_id)
                AS distinct_joined_bills,

            (SELECT SUM(charge_amount)
             FROM clinical.billing) AS source_charges,

            SUM(charge_amount) AS joined_charges,

            (SELECT SUM(paid_amount)
             FROM clinical.billing) AS source_payments,

            SUM(paid_amount) AS joined_payments,

            (SELECT COUNT(*) = COUNT(DISTINCT encounter_id)
             FROM clinical.encounters) AS encounter_keys_unique,

            (SELECT COUNT(*) = COUNT(DISTINCT specialty_id)
             FROM clinical.specialties) AS specialty_keys_unique

        FROM joined;
        """
    )[0]

    check(
        "Encounter keys unique",
        audit["encounter_keys_unique"] == "t"
    )

    check(
        "Specialty keys unique",
        audit["specialty_keys_unique"] == "t"
    )

    check(
        "Join preserves every billing record exactly once",
        int(audit["source_rows"])
        == int(audit["joined_rows"])
        == int(audit["distinct_joined_bills"])
        == 136612 * args.factor
    )

    check(
        "Charges preserved through join",
        Decimal(audit["source_charges"])
        == Decimal(audit["joined_charges"])
        == Decimal("265274207.01") * args.factor
    )

    check(
        "Payments preserved through join",
        Decimal(audit["source_payments"])
        == Decimal(audit["joined_payments"])
        == Decimal("183612932.65") * args.factor
    )

    print("\n=== 3. EXECUTE BOTH REPORTING POLICIES ===")

    sql = BASELINE.read_text()

    recorded = fetch(args.database, sql, "as_recorded")
    net = fetch(args.database, sql, "net")
    default = fetch(args.database, sql)

    recorded_map = indexed(recorded)
    net_map = indexed(net)

    check(
        "Both policies produce 312 unique reporting cells",
        len(recorded) == len(recorded_map)
        == len(net) == len(net_map) == 312
    )

    check(
        "Both policies have identical reporting keys",
        recorded_map.keys() == net_map.keys()
    )

    check(
        "Default policy equals explicit as_recorded",
        default == recorded
    )

    check(
        "Policy labels are correct",
        all(r["duplicate_policy"] == "as_recorded"
            for r in recorded)
        and all(r["duplicate_policy"] == "net"
                for r in net)
    )

    allowed_changes = {
        "duplicate_policy",
        *HEADLINE_FIELDS,
    }

    invariant_fields = [
        field for field in recorded[0]
        if field not in allowed_changes
    ]

    check(
        "Only policy label and headline fields may change",
        recorded_map.keys() == net_map.keys()
        and all(
            recorded_map[k][field] == net_map[k][field]
            for k in recorded_map
            for field in invariant_fields
        )
    )

    for headline, source, dedup in [
        (
            "headline_billing_records",
            "billing_records",
            "hypothetical_dedup_records",
        ),
        (
            "headline_charges",
            "total_charged",
            "hypothetical_dedup_charges",
        ),
        (
            "headline_payments",
            "total_paid",
            "hypothetical_dedup_payments",
        ),
    ]:
        check(
            f"As-recorded policy: {headline}",
            all(
                number(r, headline) == number(r, source)
                for r in recorded
            )
        )

        check(
            f"Net policy: {headline}",
            all(
                number(r, headline) == number(r, dedup)
                for r in net
            )
        )

    print("\n=== 4. ATTRIBUTION RECONCILIATION ===")

    attributed = [
        r for r in recorded if r["specialty_id"]
    ]

    unknown = [
        r for r in recorded if not r["specialty_id"]
    ]

    check(
        "288 named specialty cells and 24 Unattributed cells",
        len(attributed) == 288 and len(unknown) == 24
    )

    for field, base_value in EXPECTED_ATTRIBUTED.items():
        actual = total(attributed, field)
        expected = base_value * args.factor

        check(
            f"Attributed {field}: "
            f"actual={actual}, expected={expected}",
            actual == expected
        )

    for field, base_value in EXPECTED_REASONS.items():
        actual = total(recorded, field)
        expected = base_value * args.factor

        check(
            f"{field}: actual={actual}, expected={expected}",
            actual == expected
        )

    check(
        "Named specialties have no attribution failures",
        all(
            number(r, field) == 0
            for r in attributed
            for field in REASON_FIELDS
        )
    )

    check(
        "Every Unattributed bill has exactly one failure reason",
        all(
            sum(number(r, f) for f in REASON_FIELDS)
            == number(r, "billing_records")
            for r in unknown
        )
    )

    print("\n=== 5. GOLDEN REGRESSION AND SCALING ===")

    if args.create_golden:
        print("Golden creation requested; factor 1 only.")

    else:
        with GOLDEN.open(newline="") as handle:
            golden_rows = list(csv.DictReader(handle))

        golden_map = indexed(golden_rows)

        check(
            "Golden contains 312 unique reporting cells",
            len(golden_rows) == len(golden_map) == 312
        )

        check(
            "Golden reporting grid unchanged",
            golden_map.keys() == recorded_map.keys()
        )

        check(
            "Golden specialty names unchanged",
            golden_map.keys() == recorded_map.keys()
            and all(
                golden_map[k]["specialty_name"]
                == recorded_map[k]["specialty_name"]
                for k in recorded_map
            )
        )

        for field in METRICS:
            check(
                f"Golden scaling: {field} x {args.factor}",
                golden_map.keys() == recorded_map.keys()
                and all(
                    number(recorded_map[k], field)
                    == number(golden_map[k], field)
                    * args.factor
                    for k in recorded_map
                )
            )

    print("\n=== 6. FINAL RESULT ===")

    print(
        f"RESULT: {sum(checks)}/{len(checks)} "
        "contract checks passed"
    )

    if not all(checks):
        raise SystemExit(1)

    write_csv(
        args.output_dir / "as_recorded.csv",
        recorded
    )

    write_csv(
        args.output_dir / "net.csv",
        net
    )

    if args.create_golden:
        write_csv(GOLDEN, recorded)
        print(f"Golden fixture created: {GOLDEN}")

    print("Financial arithmetic: exact Decimal")
    print("Reporting groups: 312")
    print("CONTRACT VALIDATION PASSED")


if __name__ == "__main__":
    main()
