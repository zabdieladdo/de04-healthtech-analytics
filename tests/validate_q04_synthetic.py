import csv
import io
import subprocess
import sys

from decimal import Decimal
from pathlib import Path


DB = sys.argv[1]
WORKDIR = Path(sys.argv[2])

BASELINE = Path(
    "sql/baseline/q04_monthly_revenue.sql"
).read_text()

PASSED = 0


def check(condition, message):
    if not condition:
        raise AssertionError(message)


def execute(sql, *args):
    return subprocess.run(
        [
            "docker", "compose", "exec", "-T", "db",
            "psql", "-X", "-q", "--csv",
            "-v", "ON_ERROR_STOP=1",
            "-v", "VERBOSITY=verbose",
            "-U", "healthtech", "-d", DB,
            *args,
        ],
        input=sql,
        text=True,
        capture_output=True,
    )


def setup(values):
    sql = "TRUNCATE clinical.billing;\n"

    if values:
        sql += (
            "INSERT INTO clinical.billing VALUES\n"
            + values + ";"
        )

    result = execute(sql)

    check(result.returncode == 0, result.stderr)


def report(policy=None):
    args = []

    if policy is not None:
        args = ["-v", f"duplicate_policy={policy}"]

    result = execute(BASELINE, *args)

    check(result.returncode == 0, result.stderr)

    rows = list(csv.DictReader(
        io.StringIO(result.stdout)
    ))

    return rows


def get_row(rows, specialty, month="2026-08-01"):
    matches = [
        row for row in rows
        if row["specialty_name"] == specialty
        and row["billing_month"] == month
    ]

    check(
        len(matches) == 1,
        f"Expected one row for {specialty}, {month}"
    )

    return matches[0]


def expect(row, **metrics):
    for field, expected in metrics.items():
        actual = Decimal(row[field])

        check(
            actual == Decimal(str(expected)),
            f"{field}: expected {expected}, got {actual}"
        )


def passed(label):
    global PASSED
    PASSED += 1
    print(f"PASS | {label}")


def reject(label, state, message, *args):
    result = execute(BASELINE, *args)

    (WORKDIR / f"{label}.stderr").write_text(
        result.stderr
    )

    check(result.returncode == 3, label)
    check(f"{state}: {message}" in result.stderr, label)
    check(not result.stdout.strip(), label)
    check(
        "division by zero" not in result.stderr.lower(),
        label
    )

    passed(label)


# 1. Positive control and zero-valued categories.

setup("(1, 10, 100, 'cash', '2026-08-01', 80, 'partial')")

rows = report()

check(len(rows) == 3, "Expected three reporting cells")

expect(
    get_row(rows, "Cardiology"),
    billing_records=1,
    total_charged=100,
    total_paid=80,
    charge_payment_difference=20,
    suspected_excess_records=0,
    headline_charges=100,
    headline_payments=80,
)

passed("Positive control")

for specialty in ("Neurology", "Unattributed"):
    expect(
        get_row(rows, specialty),
        billing_records=0,
        total_charged=0,
        total_paid=0,
    )

passed("Zero-valued reporting categories")


# 2. All four attribution failure reasons.

cases = [
    ("NULL", "missing_encounter_records"),
    ("999", "orphan_encounter_records"),
    ("11", "missing_specialty_records"),
    ("12", "unmapped_specialty_records"),
]

reason_fields = [field for _, field in cases]

for encounter, reason in cases:
    setup(
        f"(1, {encounter}, 100, 'cash', "
        "'2026-08-01', 80, 'partial')"
    )

    rows = report()
    row = get_row(rows, "Unattributed")

    expect(
        row,
        billing_records=1,
        total_charged=100,
        total_paid=80,
    )

    for field in reason_fields:
        expect(row, **{field: int(field == reason)})

    for specialty in ("Cardiology", "Neurology"):
        expect(
            get_row(rows, specialty),
            billing_records=0,
            total_charged=0,
            total_paid=0,
        )

    passed(reason)


# 3. Signed negative charge.

setup("(1, 10, -100, 'cash', '2026-08-01', 0, 'credit')")

expect(
    get_row(report(), "Cardiology"),
    billing_records=1,
    total_charged=-100,
    total_paid=0,
    charge_payment_difference=-100,
    headline_charges=-100,
)

passed("Negative charge preserved")


# 4. Duplicate groups of two and three.

for count in (2, 3):
    setup(",\n".join(
        f"({i}, 10, 100, 'cash', "
        "'2026-08-01', 80, 'partial')"
        for i in range(1, count + 1)
    ))

    original = get_row(
        report("as_recorded"), "Cardiology"
    )

    net = get_row(
        report("net"), "Cardiology"
    )

    for row in (original, net):
        expect(
            row,
            billing_records=count,
            total_charged=count * 100,
            total_paid=count * 80,
            suspected_excess_records=count - 1,
            suspected_excess_charges=(count - 1) * 100,
            suspected_excess_payments=(count - 1) * 80,
            hypothetical_dedup_records=1,
            hypothetical_dedup_charges=100,
            hypothetical_dedup_payments=80,
        )

    expect(
        original,
        headline_billing_records=count,
        headline_charges=count * 100,
        headline_payments=count * 80,
    )

    expect(
        net,
        headline_billing_records=1,
        headline_charges=100,
        headline_payments=80,
    )

    passed(f"Duplicate group of {count}: both policies")


# 5. Missing month within a known reporting period.

setup(
    "(1, 10, 100, 'cash', '2026-06-01', 80, 'partial'),"
    "(2, 10, 100, 'cash', '2026-08-01', 80, 'partial')"
)

rows = report()

check(len(rows) == 9, "Expected 3 months x 3 categories")

for specialty in (
    "Cardiology", "Neurology", "Unattributed"
):
    expect(
        get_row(rows, specialty, "2026-07-01"),
        billing_records=0,
        total_charged=0,
        total_paid=0,
    )

passed("Zero-activity month preserved")


# 6. Empty billing source.

setup("")

reject(
    "empty_billing",
    "22023",
    "Billing table is empty; reporting period cannot be determined",
)


# 7. Invalid policy.

setup("(1, 10, 100, 'cash', '2026-08-01', 80, 'partial')")

reject(
    "invalid_policy",
    "22023",
    "duplicate_policy must be as_recorded or net",
    "-v", "duplicate_policy=invalid",
)


# 8. Missing required financial fields.

missing_cases = {
    "missing_billed_at":
        "(1, 10, 100, 'cash', NULL, 80, 'partial')",
    "missing_charge_amount":
        "(1, 10, NULL, 'cash', '2026-08-01', 80, 'partial')",
    "missing_paid_amount":
        "(1, 10, 100, 'cash', '2026-08-01', NULL, 'partial')",
}

for label, values in missing_cases.items():
    setup(values)

    reject(
        label,
        "23502",
        "Missing billing dates or financial amounts",
    )


print(f"RESULT: {PASSED}/15 synthetic tests passed")

check(PASSED == 15, "Unexpected test count")
