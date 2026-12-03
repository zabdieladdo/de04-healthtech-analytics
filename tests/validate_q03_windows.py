import argparse
import csv
import io
import subprocess

from bisect import bisect_left, bisect_right
from collections import defaultdict
from datetime import date, timedelta
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]

CUTOFF = date(2026, 8, 31)
ONCOLOGY_ID = "108"

EXPECTED = {
    "denominator": 26089,
    "b_01_30": 2153,
    "b_31_60": 1995,
    "c_01_30": 8062,
    "c_31_60": 6227,
}

POPULATIONS = [
    "Network",
    "Oncology",
    "Other 11 specialties",
]

POLICIES = [
    "include_planned",
    "exclude_planned",
]

checks = []


def check(name, condition):
    passed = bool(condition)
    checks.append(passed)
    print(f"{'PASS' if passed else 'FAIL'} | {name}")


def fetch_encounters(database):
    sql = """
    SELECT
        e.encounter_id,
        e.patient_id,
        e.specialty_id,
        e.visit_type,
        e.admission_date,
        e.discharge_date,
        e.discharge_disposition
    FROM clinical.encounters e
    JOIN clinical.patients p USING (patient_id);
    """

    result = subprocess.run(
        [
            "docker", "compose", "exec", "-T", "db",
            "psql", "-X", "-q", "--csv",
            "-v", "ON_ERROR_STOP=1",
            "-U", "healthtech",
            "-d", database,
            "-c", sql,
        ],
        cwd=ROOT,
        capture_output=True,
        text=True,
    )

    if result.returncode != 0:
        raise RuntimeError(result.stderr)

    return list(
        csv.DictReader(io.StringIO(result.stdout))
    )


def has_return(dates, discharge, start, end):
    lower = discharge + timedelta(days=start)
    upper = discharge + timedelta(days=end)

    return (
        bisect_right(dates, upper)
        > bisect_left(dates, lower)
    )


def percentage(numerator, denominator):
    if denominator == 0:
        return None

    return 100 * numerator / denominator


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--database", required=True)
    parser.add_argument("--factor", type=int, default=1)
    parser.add_argument("--output", type=Path, required=True)

    args = parser.parse_args()

    if args.factor < 1:
        parser.error("factor must be positive")

    rows = fetch_encounters(args.database)

    any_admissions = defaultdict(list)
    inpatient_admissions = defaultdict(list)

    for row in rows:
        if not row["admission_date"]:
            continue

        admission = date.fromisoformat(
            row["admission_date"]
        )
        patient = row["patient_id"]

        any_admissions[patient].append(admission)

        if row["visit_type"] == "inpatient":
            inpatient_admissions[patient].append(admission)

    for histories in (
        any_admissions,
        inpatient_admissions,
    ):
        for dates in histories.values():
            dates.sort()

    results = {
        (population, policy): dict.fromkeys(EXPECTED, 0)
        for population in POPULATIONS
        for policy in POLICIES
    }

    observed_specialties = set()

    for row in rows:

        # Frozen eligibility rules
        if row["visit_type"] != "inpatient":
            continue

        if row["discharge_disposition"] == "expired":
            continue

        if not row["admission_date"]:
            continue

        if not row["discharge_date"]:
            continue

        admission = date.fromisoformat(
            row["admission_date"]
        )

        discharge = date.fromisoformat(
            row["discharge_date"]
        )

        if discharge < admission:
            continue

        if discharge > CUTOFF - timedelta(days=60):
            continue

        patient = row["patient_id"]
        specialty = row["specialty_id"]

        observed_specialties.add(specialty)

        population = (
            "Oncology"
            if specialty == ONCOLOGY_ID
            else "Other 11 specialties"
        )

        planned = (
            row["discharge_disposition"]
            == "planned_readmission"
        )

        # Calculate each return flag once.
        flags = {
            "b_01_30": has_return(
                inpatient_admissions[patient],
                discharge, 1, 30
            ),
            "b_31_60": has_return(
                inpatient_admissions[patient],
                discharge, 31, 60
            ),
            "c_01_30": has_return(
                any_admissions[patient],
                discharge, 1, 30
            ),
            "c_31_60": has_return(
                any_admissions[patient],
                discharge, 31, 60
            ),
        }

        for group in ["Network", population]:

            for policy in POLICIES:

                if policy == "exclude_planned" and planned:
                    continue

                counts = results[(group, policy)]
                counts["denominator"] += 1

                for key, flag in flags.items():
                    counts[key] += int(flag)

    print("\n=== 1. INDEPENDENT REFERENCE VALIDATION ===")

    reference = results[("Network", "include_planned")]

    for key, expected in EXPECTED.items():
        target = expected * args.factor

        check(
            f"{key}: actual={reference[key]}, expected={target}",
            reference[key] == target
        )

    print("\n=== 2. POPULATION RECONCILIATION ===")

    check(
        "Exactly 12 eligible specialty identifiers",
        len(observed_specialties) == 12
        and "" not in observed_specialties
        and ONCOLOGY_ID in observed_specialties
    )

    for policy in POLICIES:

        network = results[("Network", policy)]
        oncology = results[("Oncology", policy)]
        others = results[("Other 11 specialties", policy)]

        for key in EXPECTED:
            check(
                f"{policy}: reconciled {key}",
                network[key] == oncology[key] + others[key]
            )

    for population in POPULATIONS:

        included = results[(population, "include_planned")]
        excluded = results[(population, "exclude_planned")]

        check(
            f"{population}: excluded counts are subset",
            all(
                excluded[key] <= included[key]
                for key in EXPECTED
            )
        )

        for policy in POLICIES:

            counts = results[(population, policy)]
            denominator = counts["denominator"]

            check(
                f"{population}, {policy}: valid counts",
                denominator > 0
                and all(
                    0 <= counts[key] <= denominator
                    for key in EXPECTED
                    if key != "denominator"
                )
            )

            check(
                f"{population}, {policy}: B subset of C",
                counts["b_01_30"] <= counts["c_01_30"]
                and counts["b_31_60"] <= counts["c_31_60"]
            )

    print("\n=== 3. COMPARISON WINDOW RESULTS ===")

    output = []

    for population in POPULATIONS:

        for policy in POLICIES:

            counts = results[(population, policy)]
            denominator = counts["denominator"]

            for metric in ["b", "c"]:

                early = counts[f"{metric}_01_30"]
                late = counts[f"{metric}_31_60"]

                early_rate = percentage(early, denominator)
                late_rate = percentage(late, denominator)

                delta = (
                    early_rate - late_rate
                    if denominator else None
                )

                record = {
                    "population": population,
                    "policy": policy,
                    "metric": metric.upper(),
                    "denominator": denominator,
                    "days_01_30_numerator": early,
                    "days_31_60_numerator": late,
                    "days_01_30_pct": early_rate,
                    "days_31_60_pct": late_rate,
                    "delta_pp": delta,
                }

                output.append(record)

                print(
                    f"\n{population} | {policy} | "
                    f"{metric.upper()}"
                )

                if denominator:
                    print(
                        f"  Days 01-30: {early}/{denominator}"
                        f" = {early_rate:.4f}%"
                    )
                    print(
                        f"  Days 31-60: {late}/{denominator}"
                        f" = {late_rate:.4f}%"
                    )
                    print(f"  Difference: {delta:+.4f} pp")
                else:
                    print("  No eligible indexes")

    print("\n=== 4. PLANNED INDEX CONCENTRATION ===")

    for population in POPULATIONS:

        included = results[(population, "include_planned")]
        excluded = results[(population, "exclude_planned")]

        planned_count = (
            included["denominator"]
            - excluded["denominator"]
        )

        planned_early = (
            included["b_01_30"]
            - excluded["b_01_30"]
        )

        planned_late = (
            included["b_31_60"]
            - excluded["b_31_60"]
        )

        share = percentage(
            planned_count,
            included["denominator"]
        )

        print(f"\n{population}")
        print(f"  Planned indexes: {planned_count}")
        print(f"  Planned share (%): {share}")
        print(f"  B days 01-30 returns: {planned_early}")
        print(f"  B days 31-60 returns: {planned_late}")

    check("Exactly 12 comparison rows", len(output) == 12)

    passed = sum(checks)

    print(
        f"\nRESULT: {passed}/{len(checks)} checks passed"
    )

    if not all(checks):
        raise SystemExit(1)

    args.output.parent.mkdir(
        parents=True, exist_ok=True
    )

    with args.output.open("w", newline="") as handle:
        writer = csv.DictWriter(
            handle,
            fieldnames=list(output[0])
        )
        writer.writeheader()
        writer.writerows(output)

    print(f"Evidence saved: {args.output}")
    print("VALIDATION PASSED")


if __name__ == "__main__":
    main()
