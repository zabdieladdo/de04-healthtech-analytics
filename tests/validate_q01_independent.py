"""Independently validate Q01 using streaming Python aggregation."""

import argparse
import csv

from pathlib import Path

from q01_independent import aggregate_encounters, METRICS
from q04_streaming import stream_rows


ROOT = Path(__file__).resolve().parents[1]

IDENTITY = (
    "report_month",
    "specialty_id",
    "specialty_name",
    "visit_type",
)

COLUMNS = IDENTITY + METRICS

EXPECTED_NETWORK = {
    "encounters": 138688,
    "referenced_patients": 40598,
    "matched_patients": 40506,
    "orphan_encounters": 95,
    "orphan_ids": 92,
    "null_patient_encounters": 0,
}


def main():
    parser = argparse.ArgumentParser()

    parser.add_argument("--database", required=True)
    parser.add_argument("--factor", type=int, required=True)
    parser.add_argument("--output-dir", type=Path, required=True)

    args = parser.parse_args()

    if args.factor < 1:
        parser.error("Factor must be positive")

    checks = []

    def check(label, actual, expected):
        passed = actual == expected
        checks.append(passed)

        print(
            f"{'PASS' if passed else 'FAIL'} | "
            f"{label}: actual={actual}, expected={expected}"
        )

    print("=== 1. SOURCE INTEGRITY ===")

    with stream_rows(args.database, """
        SELECT
            COUNT(*) AS encounter_count,
            COUNT(DISTINCT encounter_id) AS unique_encounters,
            COUNT(*) FILTER (
                WHERE admission_date IS NULL
                   OR specialty_id IS NULL
                   OR visit_type IS NULL
                   OR visit_type = ''
            ) AS incomplete_groups
        FROM clinical.encounters;
    """) as rows:
        source = next(rows)

    check(
        "Source encounter population",
        int(source["encounter_count"]),
        138688 * args.factor,
    )

    check(
        "Unique encounter identifiers",
        int(source["unique_encounters"]),
        int(source["encounter_count"]),
    )

    check(
        "Complete reporting dimensions",
        int(source["incomplete_groups"]),
        0,
    )

    with stream_rows(args.database, """
        SELECT specialty_id, specialty_name
        FROM clinical.specialties
        ORDER BY specialty_id;
    """) as rows:
        specialty_rows = list(rows)

    specialties = {
        row["specialty_id"]: row["specialty_name"]
        for row in specialty_rows
    }

    check("Specialty source population", len(specialty_rows), 12)
    check("Unique specialties", len(specialties), 12)

    if not all(checks):
        raise SystemExit("Source integrity failed")

    print("\n=== 2. INDEPENDENT PYTHON AGGREGATION ===")

    patient_sql = """
        COPY (
            SELECT patient_id
            FROM clinical.patients
            ORDER BY patient_id
        ) TO STDOUT WITH (FORMAT csv, HEADER true);
    """

    encounter_sql = """
        COPY (
            SELECT
                encounter_id,
                patient_id,
                admission_date,
                specialty_id,
                visit_type
            FROM clinical.encounters
            ORDER BY patient_id NULLS LAST, encounter_id
        ) TO STDOUT WITH (FORMAT csv, HEADER true);
    """

    with stream_rows(args.database, patient_sql) as patients:
        with stream_rows(args.database, encounter_sql) as encounters:
            reference, network = aggregate_encounters(
                patients, encounters, specialties
            )

    check(
        "Streamed encounter completeness",
        network["encounters"],
        int(source["encounter_count"]),
    )

    for metric, expected in EXPECTED_NETWORK.items():
        check(
            f"Network {metric}",
            network[metric],
            expected * args.factor,
        )

    check("Independent reporting groups", len(reference), 864)

    print("\n=== 3. BASELINE SQL EXTRACTION ===")

    baseline_sql = (
        ROOT / "sql/baseline/q01_monthly_encounters.sql"
    ).read_text()

    observed = {}
    row_count = 0

    with stream_rows(args.database, baseline_sql) as rows:

        if tuple(rows.fieldnames or ()) != COLUMNS:
            raise RuntimeError("Unexpected Q01 output columns")

        for row in rows:
            row_count += 1
            key = tuple(row[column] for column in IDENTITY)

            if key in observed:
                raise RuntimeError("Duplicate reporting identity")

            observed[key] = {
                metric: int(row[metric])
                for metric in METRICS
            }

    check("SQL reporting groups", row_count, 864)

    check(
        "Missing reporting identities",
        len(reference.keys() - observed.keys()),
        0,
    )

    check(
        "Unexpected reporting identities",
        len(observed.keys() - reference.keys()),
        0,
    )

    if reference.keys() != observed.keys():
        raise SystemExit("Reporting identity mismatch")

    print("\n=== 4. EXACT CELL-LEVEL COMPARISON ===")

    passed_cells = 0

    for metric in METRICS:
        mismatches = [
            key for key in reference
            if reference[key][metric] != observed[key][metric]
        ]

        matched = len(reference) - len(mismatches)
        passed_cells += matched

        check(f"Exact equality: {metric}", matched, 864)

        for key in mismatches[:5]:
            print(
                f"MISMATCH | {key} | {metric} | "
                f"expected={reference[key][metric]} | "
                f"actual={observed[key][metric]}"
            )

    check("Total exact metric cells", passed_cells, 4320)

    print("\n=== 5. SOURCE RECONCILIATION ===")

    check(
        "Grouped encounter reconciliation",
        sum(g["encounter_count"] for g in reference.values()),
        network["encounters"],
    )

    check(
        "Grouped orphan reconciliation",
        sum(
            g["unmatched_patient_encounters"]
            for g in reference.values()
        ),
        network["orphan_encounters"],
    )

    check(
        "Patient gap identities",
        sum(
            g["distinct_patient_gap"]
            == g["referenced_distinct_patients"]
            - g["distinct_patients"]
            for g in reference.values()
        ),
        864,
    )

    print(f"\nRESULT: {sum(checks)}/{len(checks)} checks passed")
    print(f"Reporting groups: {len(reference)}")
    print(f"Exact metric comparisons: {passed_cells}/4320")

    if not all(checks):
        raise SystemExit("INDEPENDENT Q01 VALIDATION FAILED")

    args.output_dir.mkdir(parents=True, exist_ok=True)

    for name, groups in (
        ("independent.csv", reference),
        ("baseline.csv", observed),
    ):
        with (args.output_dir / name).open(
            "w", newline="", encoding="utf-8"
        ) as file:
            writer = csv.writer(file)
            writer.writerow(COLUMNS)

            for key in sorted(groups):
                writer.writerow([
                    *key,
                    *(groups[key][m] for m in METRICS),
                ])

    print("INDEPENDENT Q01 VALIDATION PASSED")


if __name__ == "__main__":
    main()
