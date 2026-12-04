"""Compare reporting-model Q01 against the frozen golden result."""

import io
import subprocess
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parents[1]

DATABASES = {
    1: "healthtech_reporting_1x",
    4: "healthtech_reporting_4x",
    12: "healthtech_reporting_12x",
}

QUERY = ROOT / "sql/reporting/queries/q01_monthly_encounters.sql"
GOLDEN = ROOT / "tests/golden/q01_factor1.csv"

IDENTITY = [
    "report_month",
    "specialty_id",
    "specialty_name",
    "visit_type",
]

METRICS = [
    "encounter_count",
    "distinct_patients",
    "referenced_distinct_patients",
    "unmatched_patient_encounters",
    "distinct_patient_gap",
]


def extract(database):
    result = subprocess.run(
        [
            "docker", "compose", "exec", "-T", "db",
            "psql", "-X", "--csv", "-q",
            "-v", "ON_ERROR_STOP=1",
            "-U", "healthtech",
            "-d", database,
        ],
        input=QUERY.read_text(),
        text=True,
        capture_output=True,
        cwd=ROOT,
        check=True,
    )

    return pd.read_csv(io.StringIO(result.stdout))


def validate(factor, database, golden):
    print(f"\n========== Q01: {database} ({factor}x) ==========")

    actual = extract(database)
    expected = golden.copy()

    checks = []

    def check(label, passed):
        checks.append(bool(passed))
        print(f"{'PASS' if passed else 'FAIL'}: {label}")

    check("Expected columns", list(actual.columns) ==
          IDENTITY + METRICS)

    check("Golden columns", list(expected.columns) ==
          IDENTITY + METRICS)

    if not all(checks):
        return False

    check("Reporting groups = 864", len(actual) == 864)
    check("Golden groups = 864", len(expected) == 864)

    check(
        "No duplicate reporting identities",
        not actual.duplicated(IDENTITY).any(),
    )

    check(
        "No missing reporting identity values",
        not actual[IDENTITY].isna().any().any(),
    )

    for frame in (actual, expected):
        for column in METRICS:
            frame[column] = pd.to_numeric(
                frame[column], errors="raise"
            )

    actual_indexed = (
        actual.set_index(IDENTITY).sort_index()
    )

    expected_indexed = (
        expected.set_index(IDENTITY).sort_index()
    )

    missing = expected_indexed.index.difference(
        actual_indexed.index
    )

    unexpected = actual_indexed.index.difference(
        expected_indexed.index
    )

    check("Missing golden groups = 0", len(missing) == 0)
    check("Unexpected groups = 0", len(unexpected) == 0)

    if len(missing) or len(unexpected):
        print("Missing:", list(missing[:5]))
        print("Unexpected:", list(unexpected[:5]))
        return False

    expected_metrics = expected_indexed[METRICS] * factor
    actual_metrics = actual_indexed[METRICS]

    for metric in METRICS:
        mismatches = (
            actual_metrics[metric] != expected_metrics[metric]
        ).sum()

        check(
            f"{metric}: exact golden comparison",
            mismatches == 0,
        )

        if mismatches:
            print(f"Mismatched groups: {mismatches}")

    print(
        f"RESULT: {sum(checks)}/{len(checks)} "
        f"checks passed"
    )

    return all(checks)


def main():
    golden = pd.read_csv(GOLDEN)

    results = []

    for factor, database in DATABASES.items():
        results.append(
            validate(factor, database, golden)
        )

    print("\n========== FINAL Q01 ACCEPTANCE ==========")

    for factor, passed in zip(DATABASES, results):
        print(
            f"Factor {factor}x: "
            f"{'PASS' if passed else 'FAIL'}"
        )

    if not all(results):
        raise SystemExit("REPORTING Q01 VALIDATION FAILED")

    print("\nALL THREE REPORTING Q01 VALIDATIONS PASSED.")


if __name__ == "__main__":
    main()
