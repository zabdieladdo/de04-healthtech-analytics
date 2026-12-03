import argparse
import io
import math
import subprocess
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
QUERY = ROOT / "sql/baseline/q03_readmission_rates.sql"
GOLDEN = ROOT / "tests/golden/q03_factor1.csv"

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

COUNT_COLUMNS = list(EXPECTED)

PREFIXES = ["b_all", "b_excl", "c", "a", "headline"]

KEY = ["is_network_total", "specialty_id"]

checks = []


def check(name, condition):
    passed = bool(condition)
    checks.append(passed)
    print(f"{'PASS' if passed else 'FAIL'} | {name}")


def run_query(database, include_planned):
    command = [
        "docker", "compose", "exec", "-T", "db",
        "psql", "-X", "-q", "--csv",
        "-v", "ON_ERROR_STOP=1",
        "-v", f"include_planned={str(include_planned).lower()}",
        "-U", "healthtech",
        "-d", database,
    ]

    result = subprocess.run(
        command,
        input=QUERY.read_text(),
        capture_output=True,
        text=True,
        cwd=ROOT,
    )

    if result.returncode != 0:
        raise RuntimeError(result.stderr)

    return pd.read_csv(io.StringIO(result.stdout))


def close(a, b, tolerance=0.000051):
    return (
        (a - b).abs().le(tolerance)
        | (a.isna() & b.isna())
    ).all()


def validate_policy(df, include_planned, factor):
    label = "included" if include_planned else "excluded"
    prefix = "b_all" if include_planned else "b_excl"

    total = df[df["is_network_total"] == 1]
    specialties = df[df["is_network_total"] == 0]

    check(f"{label}: 13 output rows", len(df) == 13)
    check(f"{label}: one network total", len(total) == 1)
    check(f"{label}: 12 specialty rows", len(specialties) == 12)
    check(f"{label}: unique groups", not df.duplicated(KEY).any())

    check(
        f"{label}: valid specialty keys",
        specialties["specialty_id"].notna().all()
        and specialties["specialty_id"].nunique() == 12
        and not specialties["specialty"].eq("Unknown").any()
    )

    check(
        f"{label}: correct parameter",
        df["include_planned"].eq(
            "t" if include_planned else "f"
        ).all()
    )

    check(
        f"{label}: observation cutoff",
        df["observation_cutoff"].eq("2026-08-31").all()
    )

    if len(total) != 1:
        return

    network = total.iloc[0]

    for column, expected in EXPECTED.items():
        check(
            f"{label}: expected {column}",
            network[column] == expected * factor
        )

        check(
            f"{label}: reconciled {column}",
            specialties[column].sum() == network[column]
        )

    for metric in PREFIXES:
        numerator = df[f"{metric}_numerator"]
        denominator = df[f"{metric}_denominator"]

        check(
            f"{label}: valid {metric} counts",
            (
                numerator.ge(0)
                & denominator.ge(numerator)
            ).all()
        )

        expected_rate = (
            100 * numerator
            / denominator.where(denominator != 0)
        )

        check(
            f"{label}: correct {metric} rate",
            close(df[f"{metric}_rate_pct"], expected_rate)
        )

    check(
        f"{label}: excluded population is subset",
        (
            df["b_excl_numerator"].le(df["b_all_numerator"])
            & df["b_excl_denominator"].le(df["b_all_denominator"])
            & (
                df["b_all_numerator"] - df["b_excl_numerator"]
            ).le(
                df["b_all_denominator"] - df["b_excl_denominator"]
            )
        ).all()
    )

    check(
        f"{label}: B subset of C; C subset of A",
        (
            df["b_all_numerator"].le(df["c_numerator"])
            & df["c_numerator"].le(df["a_numerator"])
            & df["c_denominator"].eq(df["b_all_denominator"])
            & df["c_denominator"].le(df["a_denominator"])
        ).all()
    )

    for suffix in ["numerator", "denominator", "rate_pct"]:
        check(
            f"{label}: selected headline {suffix}",
            df[f"headline_{suffix}"].equals(
                df[f"{prefix}_{suffix}"]
            )
        )

    for metric in ["headline", "b_all", "b_excl"]:
        raw_rates = (
            specialties[f"{metric}_numerator"]
            / specialties[f"{metric}_denominator"].where(
                specialties[f"{metric}_denominator"] != 0
            )
        )

        expected_rank = raw_rates.rank(
            method="min", ascending=False
        )

        check(
            f"{label}: correct {metric} ranks",
            close(
                specialties[f"{metric}_rank"],
                expected_rank
            )
            and total[f"{metric}_rank"].isna().all()
        )

    expected_delta = 100 * (
        df["b_excl_numerator"] / df["b_excl_denominator"]
        - df["b_all_numerator"] / df["b_all_denominator"]
    )

    check(
        f"{label}: planned exclusion delta",
        close(df["planned_exclusion_delta_pp"], expected_delta)
    )

    n = df["headline_denominator"].where(
        df["headline_denominator"] != 0
    )
    p = df["headline_numerator"] / n
    z = 1.96

    centre = (p + z*z/(2*n)) / (1 + z*z/n)

    half = (
        z * (p*(1-p)/n + z*z/(4*n*n)).map(math.sqrt)
        / (1 + z*z/n)
    )

    check(
        f"{label}: Wilson lower interval",
        close(df["headline_ci_lower_pct"], 100*(centre-half))
    )

    check(
        f"{label}: Wilson upper interval",
        close(df["headline_ci_upper_pct"], 100*(centre+half))
    )

    check(
        f"{label}: interval contains headline",
        (
            df["headline_ci_lower_pct"]
                .le(df["headline_rate_pct"])
            & df["headline_ci_upper_pct"]
                .ge(df["headline_rate_pct"])
        ).all()
    )


def canonical(df):
    return df.sort_values(KEY).reset_index(drop=True)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--database", required=True)
    parser.add_argument("--factor", type=int, required=True)
    parser.add_argument("--output-dir", type=Path, required=True)
    parser.add_argument("--create-golden", action="store_true")
    args = parser.parse_args()

    if args.factor < 1:
        parser.error("factor must be positive")

    if args.create_golden and args.factor != 1:
        parser.error("golden creation requires factor 1")

    args.output_dir.mkdir(parents=True, exist_ok=True)

    included = canonical(run_query(args.database, True))
    excluded = canonical(run_query(args.database, False))

    included.to_csv(
        args.output_dir / "q03_included.csv", index=False
    )
    excluded.to_csv(
        args.output_dir / "q03_excluded.csv", index=False
    )

    validate_policy(included, True, args.factor)
    validate_policy(excluded, False, args.factor)

    invariant_columns = [
        c for c in included.columns
        if not c.startswith("headline_")
        and c != "include_planned"
    ]

    check(
        "Policy switch preserves comparison columns",
        included[invariant_columns].equals(
            excluded[invariant_columns]
        )
    )

    if GOLDEN.exists():
        golden = canonical(pd.read_csv(GOLDEN))

        check(
            "Golden specialty groups",
            included[KEY].equals(golden[KEY])
        )

        for column in COUNT_COLUMNS:
            check(
                f"Golden scaled {column}",
                included[column].equals(
                    golden[column] * args.factor
                )
            )

        invariant_rates = [
            "b_all_rate_pct",
            "b_excl_rate_pct",
            "c_rate_pct",
            "a_rate_pct",
            "planned_exclusion_delta_pp",
            "b_all_rank",
            "b_excl_rank",
        ]

        for column in invariant_rates:
            check(
                f"Golden invariant {column}",
                close(included[column], golden[column])
            )

    elif not args.create_golden:
        check("Golden fixture exists", False)

    passed = sum(checks)
    print(f"\nRESULT: {passed}/{len(checks)} checks passed")

    if not all(checks):
        raise SystemExit(1)

    if args.create_golden:
        if GOLDEN.exists():
            print("Existing golden preserved.")
        else:
            GOLDEN.parent.mkdir(parents=True, exist_ok=True)
            included.to_csv(GOLDEN, index=False)
            print(f"Golden created: {GOLDEN}")

    print("VALIDATION PASSED")


if __name__ == "__main__":
    main()
