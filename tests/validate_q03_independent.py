"""Independent validation of Q03 reporting counts and rates."""

import argparse
import csv

from datetime import date
from decimal import Decimal, ROUND_HALF_UP
from fractions import Fraction
from pathlib import Path

from q03_independent import (
    aggregate_readmissions,
    COUNT_FIELDS,
    NETWORK,
)

from q04_streaming import stream_rows
from validate_q03 import run_query


CUTOFF = date(2026, 8, 31)

EXPECTED = {
    "b_all_numerator": 2223,
    "b_all_denominator": 27250,
    "b_excl_numerator": 1517,
    "b_excl_denominator": 25554,
    "c_numerator": 8408,
    "c_denominator": 27250,
    "a_numerator": 31749,
    "a_denominator": 129683,
}

PREFIXES = ("b_all", "b_excl", "c", "a")


def rate(counts, prefix):
    numerator = counts[f"{prefix}_numerator"]
    denominator = counts[f"{prefix}_denominator"]

    return (
        Fraction(numerator, denominator)
        if denominator else None
    )


def percentage(value):
    if value is None:
        return None

    return (
        Decimal(value.numerator)
        * 100
        / Decimal(value.denominator)
    ).quantize(
        Decimal("0.0001"),
        rounding=ROUND_HALF_UP,
    )


def ranks(reference, prefix):
    rates = {
        key: rate(counts, prefix)
        for key, counts in reference.items()
        if key is not NETWORK
    }

    return {
        key: (
            1 + sum(
                other > value
                for other in rates.values()
                if other is not None
            )
            if value is not None else None
        )
        for key, value in rates.items()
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
            COUNT(*) AS encounters,
            COUNT(DISTINCT encounter_id) AS unique_encounters
        FROM clinical.encounters;
    """) as rows:
        source = next(rows)

    check(
        "Source encounters",
        int(source["encounters"]),
        138688 * args.factor,
    )

    check(
        "Unique encounter IDs",
        int(source["unique_encounters"]),
        int(source["encounters"]),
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

    check("Specialty source rows", len(specialty_rows), 12)
    check("Unique specialty IDs", len(specialties), 12)

    if not all(checks):
        raise SystemExit("Source integrity failed")

    print("\n=== 2. INDEPENDENT EVENT CLASSIFICATION ===")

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
                specialty_id,
                visit_type,
                admission_date,
                discharge_date,
                discharge_disposition
            FROM clinical.encounters
            ORDER BY patient_id NULLS LAST, encounter_id
        ) TO STDOUT WITH (FORMAT csv, HEADER true);
    """

    with stream_rows(args.database, patient_sql) as patients:
        with stream_rows(args.database, encounter_sql) as encounters:
            reference, audit = aggregate_readmissions(
                patients, encounters, CUTOFF
            )

    check(
        "Stream completeness",
        audit["streamed_encounters"],
        138688 * args.factor,
    )

    check(
        "Matched encounters",
        audit["matched_encounters"],
        138593 * args.factor,
    )

    check(
        "Orphan encounters",
        audit["orphan_encounters"],
        95 * args.factor,
    )

    check(
        "NULL patient encounters",
        audit["null_patient_encounters"],
        0,
    )

    check(
        "Eligible indexes",
        audit["eligible_indexes"],
        129683 * args.factor,
    )

    check("Reference reporting groups", len(reference), 13)

    check(
        "Reference specialty identities",
        set(reference) - {NETWORK},
        set(specialties),
    )

    print(
        "Maximum patient history:",
        audit["max_patient_history"],
    )

    print("\n=== 3. NETWORK RECONCILIATION ===")

    for field, expected in EXPECTED.items():
        check(
            f"Network {field}",
            reference[NETWORK][field],
            expected * args.factor,
        )

        check(
            f"Specialty reconciliation {field}",
            sum(
                counts[field]
                for key, counts in reference.items()
                if key is not NETWORK
            ),
            reference[NETWORK][field],
        )

    print("\n=== 4. INDEPENDENT SQL COMPARISON ===")

    rank_maps = {
        prefix: ranks(reference, prefix)
        for prefix in ("b_all", "b_excl")
    }

    count_matches = 0
    headline_matches = 0
    rate_matches = 0
    rank_matches = 0
    delta_matches = 0

    args.output_dir.mkdir(parents=True, exist_ok=True)

    import pandas as pd

    def decimal_value(value):
        if pd.isna(value):
            return None
        return Decimal(str(value))

    def integer_value(value):
        if pd.isna(value):
            return None

        converted = int(value)

        if converted != value:
            raise ValueError("Non-integer reporting count or rank")

        return converted

    for include_planned in (True, False):

        policy = "included" if include_planned else "excluded"
        selected = "b_all" if include_planned else "b_excl"

        df = run_query(args.database, include_planned)

        check(f"{policy}: SQL reporting rows", len(df), 13)

        seen = set()

        for row in df.to_dict("records"):

            network_flag = integer_value(
                row["is_network_total"]
            )

            if network_flag not in (0, 1):
                raise RuntimeError("Invalid network flag")

            key = (
                NETWORK
                if network_flag == 1
                else str(integer_value(row["specialty_id"]))
            )

            if key in seen or key not in reference:
                raise RuntimeError("Invalid reporting identity")

            seen.add(key)

            counts = reference[key]

            expected_name = (
                "Network total"
                if key is NETWORK
                else specialties[key]
            )

            check(
                f"{policy}/{key}: specialty name",
                row["specialty"],
                expected_name,
            )

            check(
                f"{policy}/{key}: observation cutoff",
                row["observation_cutoff"],
                CUTOFF.isoformat(),
            )

            check(
                f"{policy}/{key}: policy parameter",
                row["include_planned"],
                "t" if include_planned else "f",
            )

            if key is NETWORK:
                check(
                    f"{policy}: network specialty ID",
                    integer_value(row["specialty_id"]),
                    None,
                )

            for field in COUNT_FIELDS:
                actual = integer_value(row[field])
                expected = counts[field]

                check(
                    f"{policy}/{key}: {field}",
                    actual,
                    expected,
                )

                count_matches += int(actual == expected)

            for suffix in ("numerator", "denominator"):
                actual = integer_value(
                    row[f"headline_{suffix}"]
                )

                expected = counts[f"{selected}_{suffix}"]

                check(
                    f"{policy}/{key}: headline_{suffix}",
                    actual,
                    expected,
                )

                headline_matches += int(actual == expected)

            for prefix in (*PREFIXES, "headline"):
                reference_prefix = (
                    selected if prefix == "headline"
                    else prefix
                )

                expected = percentage(
                    rate(counts, reference_prefix)
                )

                actual = decimal_value(
                    row[f"{prefix}_rate_pct"]
                )

                check(
                    f"{policy}/{key}: {prefix}_rate_pct",
                    actual,
                    expected,
                )

                rate_matches += int(actual == expected)

            for prefix in ("b_all", "b_excl", "headline"):
                reference_prefix = (
                    selected if prefix == "headline"
                    else prefix
                )

                expected = rank_maps[
                    reference_prefix
                ].get(key)

                actual = integer_value(
                    row[f"{prefix}_rank"]
                )

                check(
                    f"{policy}/{key}: {prefix}_rank",
                    actual,
                    expected,
                )

                rank_matches += int(actual == expected)

            all_rate = rate(counts, "b_all")
            excl_rate = rate(counts, "b_excl")

            expected = (
                percentage(excl_rate - all_rate)
                if all_rate is not None
                and excl_rate is not None
                else None
            )

            actual = decimal_value(
                row["planned_exclusion_delta_pp"]
            )

            check(
                f"{policy}/{key}: planned exclusion delta",
                actual,
                expected,
            )

            delta_matches += int(actual == expected)

        check(
            f"{policy}: complete reporting identities",
            seen,
            set(reference),
        )

        df.to_csv(
            args.output_dir / f"baseline_{policy}.csv",
            index=False,
        )

    print("\n=== 5. FINAL ACCEPTANCE ===")

    check("Underlying count cells", count_matches, 208)
    check("Headline count cells", headline_matches, 52)
    check("Rate cells", rate_matches, 130)
    check("Rank cells", rank_matches, 78)
    check("Planned exclusion delta cells", delta_matches, 26)

    print(f"\nRESULT: {sum(checks)}/{len(checks)} checks passed")
    print("Reporting groups:", len(reference))
    print("Underlying count comparisons:", count_matches)
    print("Headline count comparisons:", headline_matches)
    print("Rate comparisons:", rate_matches)
    print("Rank comparisons:", rank_matches)
    print("Delta comparisons:", delta_matches)

    if not all(checks):
        raise SystemExit("INDEPENDENT Q03 VALIDATION FAILED")

    with (args.output_dir / "independent_counts.csv").open(
        "w", newline="", encoding="utf-8"
    ) as handle:

        writer = csv.writer(handle)

        writer.writerow([
            "specialty_id",
            "specialty",
            "is_network_total",
            *COUNT_FIELDS,
        ])

        for key, counts in reference.items():
            writer.writerow([
                "" if key is NETWORK else key,
                "Network total"
                if key is NETWORK else specialties[key],
                int(key is NETWORK),
                *(counts[field] for field in COUNT_FIELDS),
            ])

    print("INDEPENDENT Q03 VALIDATION PASSED")


if __name__ == "__main__":
    main()
