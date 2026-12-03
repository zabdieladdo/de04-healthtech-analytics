"""Validate Q01 against a deterministic replicated dataset."""

import argparse
import io
import subprocess
from pathlib import Path

import pandas as pd


BASELINE = {
    "encounters": 138688,
    "referenced_patients": 40598,
    "matched_patients": 40506,
    "orphan_ids": 92,
    "orphan_encounters": 95,
    "months": 24,
    "specialties": 12,
    "visit_counts": {
        "outpatient": 80676,
        "inpatient": 29470,
        "emergency": 28542,
    },
}


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--database", required=True)
    parser.add_argument("--factor", type=int, required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()

    k = args.factor
    if k < 1:
        parser.error("Scaling factor must be positive.")

    def query(sql):
        result = subprocess.run(
            [
                "docker", "compose", "exec", "-T", "db",
                "psql", "-X", "--csv",
                "-v", "ON_ERROR_STOP=1",
                "-U", "healthtech",
                "-d", args.database,
            ],
            input=sql,
            text=True,
            capture_output=True,
            check=True,
        )
        return pd.read_csv(io.StringIO(result.stdout))

    df = query(
        Path("sql/baseline/q01_monthly_encounters.sql")
        .read_text()
    )

    args.output.parent.mkdir(parents=True, exist_ok=True)
    df.to_csv(args.output, index=False)

    failures = []

    def check(label, actual, expected):
        passed = actual == expected
        print(
            f"{label}: {actual} | "
            f"Expected: {expected} | "
            f"{'PASS' if passed else 'FAIL'}"
        )
        if not passed:
            failures.append(label)

    print(f"=== Q01 VALIDATION: {args.database}, factor={k} ===")

    keys = ["report_month", "specialty_id", "visit_type"]

    check("Encounter total",
          df.encounter_count.sum(),
          BASELINE["encounters"] * k)

    check("Unmatched encounter total",
          df.unmatched_patient_encounters.sum(),
          BASELINE["orphan_encounters"] * k)

    check("Months",
          df.report_month.nunique(),
          BASELINE["months"])

    check("Specialties",
          df.specialty_id.nunique(),
          BASELINE["specialties"])

    check("Visit categories",
          df.visit_type.nunique(),
          len(BASELINE["visit_counts"]))

    check("Duplicate groups",
          df.duplicated(keys).sum(), 0)

    check("Missing group keys",
          df[keys].isna().any(axis=1).sum(), 0)

    check("Referenced patients exceed encounters",
          (df.referenced_distinct_patients >
           df.encounter_count).sum(), 0)

    check("Matched patients exceed referenced patients",
          (df.distinct_patients >
           df.referenced_distinct_patients).sum(), 0)

    check("Incorrect patient gap",
          (df.distinct_patient_gap !=
           df.referenced_distinct_patients -
           df.distinct_patients).sum(), 0)

    check("Gap exceeds unmatched encounters",
          (df.distinct_patient_gap >
           df.unmatched_patient_encounters).sum(), 0)

    # Additional check 1: visit-type reconciliation.
    visit_totals = df.groupby("visit_type").encounter_count.sum()

    for visit, expected in BASELINE["visit_counts"].items():
        check(f"{visit} encounter total",
              visit_totals.get(visit, 0), expected * k)

    # Additional check 2: bounds on grouped patient gaps.
    gap_sum = df.distinct_patient_gap.sum()
    lower = BASELINE["orphan_ids"] * k
    upper = BASELINE["orphan_encounters"] * k

    print(f"Grouped patient gap: {gap_sum}")
    print(f"Permitted range: {lower} to {upper}")

    check("Grouped gap within bounds",
          bool(lower <= gap_sum <= upper), True)

    # Additional check 3: full reporting grid.
    expected_groups = (
        BASELINE["months"]
        * BASELINE["specialties"]
        * len(BASELINE["visit_counts"])
    )

    check("Full reporting grid", len(df), expected_groups)

    check("Empty reporting groups",
          (df.encounter_count <= 0).sum(), 0)

    # Additional check 4: independent network-wide counts.
    independent = query("""
        SELECT
            COUNT(DISTINCT e.patient_id) AS referenced,
            COUNT(DISTINCT e.patient_id) FILTER (
                WHERE EXISTS (
                    SELECT 1
                    FROM clinical.patients p
                    WHERE p.patient_id = e.patient_id
                )
            ) AS matched
        FROM clinical.encounters e;
    """).iloc[0]

    check("Independent referenced patients",
          independent["referenced"],
          BASELINE["referenced_patients"] * k)

    check("Independent matched patients",
          independent["matched"],
          BASELINE["matched_patients"] * k)

    check("Independent patient gap",
          independent["referenced"] - independent["matched"],
          BASELINE["orphan_ids"] * k)

    print("\n=== DECISION IMPACT ===")
    print("Affected groups:",
          (df.distinct_patient_gap > 0).sum())
    print("Maximum group gap:",
          df.distinct_patient_gap.max())

    if failures:
        raise SystemExit(
            f"Q01 VALIDATION: FAIL ({len(failures)} checks)"
        )

    print("\nQ01 VALIDATION: PASS")


if __name__ == "__main__":
    main()
