"""Validate scaled PostgreSQL datasets against measured reference metrics."""

import argparse
import csv
import io
import subprocess
from decimal import Decimal
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]

REFERENCE = ROOT / "tests/golden/scaling_metrics_factor1.csv"
SQL = ROOT / "sql/validation/scaling_integrity_metrics.sql"

DATABASES = {
    1: "healthtech_baseline",
    2: "healthtech_mutation",
    4: "healthtech_default",
    12: "healthtech_stress",
}

EXPECTED_METRIC_COUNT = 36

FIELDS = [
    "metric",
    "measured_value",
    "scaling_rule",
]


def parse_metrics(text):
    reader = csv.DictReader(io.StringIO(text))

    if reader.fieldnames != FIELDS:
        raise ValueError("Unexpected measurement CSV header")

    metrics = {}

    for row in reader:
        name = row["metric"]
        value = row["measured_value"]
        rule = row["scaling_rule"]

        if not name or not value:
            raise ValueError(f"Missing metric name or value: {row}")

        if name in metrics:
            raise ValueError(f"Duplicate metric: {name}")

        if rule not in {"constant", "multiply"}:
            raise ValueError(f"Unsupported scaling rule: {rule}")

        if rule == "multiply":
            if not Decimal(value).is_finite():
                raise ValueError(f"Non-finite metric: {name}")

        metrics[name] = {
            "value": value,
            "rule": rule,
        }

    if len(metrics) != EXPECTED_METRIC_COUNT:
        raise ValueError(
            f"Expected {EXPECTED_METRIC_COUNT} metrics; "
            f"received {len(metrics)}"
        )

    return metrics


def measure_database(database):
    command = [
        "docker", "compose", "exec", "-T", "db",
        "psql", "-X", "-q", "--csv",
        "-v", "ON_ERROR_STOP=1",
        "-U", "healthtech",
        "-d", database,
    ]

    result = subprocess.run(
        command,
        input=SQL.read_text(),
        text=True,
        capture_output=True,
        check=False,
        cwd=ROOT,
    )

    if result.returncode != 0:
        raise RuntimeError(
            f"Measurement failed for {database} "
            f"(exit status {result.returncode}):\n"
            f"{result.stderr.strip()}"
        )

    return result.stdout


def main():
    parser = argparse.ArgumentParser()

    parser.add_argument(
        "--factor",
        type=int,
        choices=DATABASES,
        required=True,
    )

    parser.add_argument(
        "--output-dir",
        type=Path,
        default=ROOT / "dev_notes/evidence/scaling_validation",
    )

    args = parser.parse_args()

    factor = args.factor
    database = DATABASES[factor]

    reference = parse_metrics(REFERENCE.read_text())

    raw = measure_database(database)

    args.output_dir.mkdir(parents=True, exist_ok=True)

    measurement_path = (
        args.output_dir / f"factor{factor}_measured.csv"
    )

    measurement_path.write_text(raw)

    actual = parse_metrics(raw)

    missing = set(reference) - set(actual)
    unexpected = set(actual) - set(reference)

    if missing or unexpected:
        raise ValueError(
            f"Missing metrics: {sorted(missing)}; "
            f"unexpected metrics: {sorted(unexpected)}"
        )

    results = []

    print(f"Database: {database}")
    print(f"Factor: {factor}")

    for name in sorted(reference):

        base = reference[name]["value"]
        rule = reference[name]["rule"]
        observed = actual[name]["value"]

        if rule == "multiply":
            expected = Decimal(base) * factor
            matches = Decimal(observed) == expected
        else:
            expected = base
            matches = observed == expected

        rule_matches = actual[name]["rule"] == rule

        passed = matches and rule_matches

        status = "PASS" if passed else "FAIL"

        results.append({
            "metric": name,
            "factor": factor,
            "scaling_rule": rule,
            "expected": str(expected),
            "actual": observed,
            "actual_rule": actual[name]["rule"],
            "status": status,
        })

        print(
            f"{status} | {name} | "
            f"expected={expected} | actual={observed}"
        )

    report_path = (
        args.output_dir / f"factor{factor}_comparison.csv"
    )

    with report_path.open("w", newline="") as handle:
        writer = csv.DictWriter(
            handle,
            fieldnames=list(results[0]),
        )
        writer.writeheader()
        writer.writerows(results)

    passed = sum(
        row["status"] == "PASS"
        for row in results
    )

    failed = len(results) - passed

    print()
    print(f"RESULT: {passed}/{len(results)} passed")
    print(f"Failed: {failed}")
    print(f"Measurements: {measurement_path}")
    print(f"Comparison: {report_path}")

    return 0 if failed == 0 else 1


if __name__ == "__main__":
    raise SystemExit(main())
