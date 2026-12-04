import argparse
import io
import subprocess
import sys
from decimal import Decimal, ROUND_CEILING
from pathlib import Path

import pandas as pd


ROOT = Path(__file__).resolve().parents[1]

BASELINE = {
    "combinations": 300,
    "diagnosis_codes": 20,
    "procedure_codes": 15,
    "eligible_encounters": 84536,
    "all_triples": 235126,
    "primary_triples": 126712,
    "top_count": 1619,
    "top_primary_count": 1293,
}

KEYS = ["icd10_code", "cpt_code"]


def query(database, sql, min_support_share=Decimal("0.001")):
    try:
        result = subprocess.run(
            [
                "docker", "compose", "exec", "-T", "db",
                "psql", "-X", "-q", "--csv",
                "-v", f"min_support_share={min_support_share}",
                "-v", "ON_ERROR_STOP=1",
                "-U", "healthtech", "-d", database,
            ],
            input=sql,
            text=True,
            capture_output=True,
            check=True,
            cwd=ROOT,
        )
    except subprocess.CalledProcessError as exc:
        print(exc.stderr or str(exc), file=sys.stderr)
        raise SystemExit(exc.returncode) from None

    return pd.read_csv(
        io.StringIO(result.stdout),
        dtype={
            "icd10_code": str,
            "cpt_code": str,
        },
    )


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--database", required=True)
    parser.add_argument("--factor", type=int, required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument(
        "--min-support-share",
        type=Decimal,
        default=Decimal("0.001"),
    )
    args = parser.parse_args()

    if not args.min_support_share.is_finite():
        parser.error("Support share must be finite")

    if not Decimal("0") <= args.min_support_share <= Decimal("1"):
        parser.error("Support share must be between 0 and 1")

    if args.factor < 1:
        parser.error("--factor must be positive")

    factor = args.factor
    expected_n = BASELINE["eligible_encounters"] * factor

    sql = (
        ROOT / "sql/reporting/queries/"
        "q02_diagnosis_procedure_combinations.sql"
    ).read_text()

    df = query(args.database, sql, args.min_support_share)

    args.output.parent.mkdir(
        parents=True, exist_ok=True
    )
    df.to_csv(args.output, index=False)

    if df.empty:
        raise SystemExit("FAIL: Empty report")

    top = df.iloc[0]

    expected_lift = (
        df.all_count * df.eligible_encounters
        / (df.dx_encounters * df.px_encounters)
    )

    expected_primary_lift = (
        df.primary_count * df.eligible_encounters
        / (
            df.primary_dx_encounters.replace(0, float("nan"))
            * df.px_encounters
        )
    )

    expected_support = (
        100 * df.all_count / df.eligible_encounters
    )

    min_count = int(
        (Decimal(expected_n) * args.min_support_share)
        .to_integral_value(rounding=ROUND_CEILING)
    )

    expected_order = df.sort_values(
        ["all_count", *KEYS],
        ascending=[False, True, True],
    ).reset_index(drop=True)

    primary_order = df.sort_values(
        ["primary_count", *KEYS],
        ascending=[False, True, True],
    )

    lift_order = (
        df.assign(exact_lift=expected_lift)
        .loc[df.lift_eligible.eq("t")]
        .sort_values(
            ["exact_lift", *KEYS],
            ascending=[False, True, True],
        )
    )

    checks = {
        "Combination rows":
            len(df) == BASELINE["combinations"],

        "Diagnosis identifiers":
            df.icd10_code.nunique() == 20,

        "Procedure identifiers":
            df.cpt_code.nunique() == 15,

        "Unique combination keys":
            not df.duplicated(KEYS).any(),

        "No missing combination keys":
            not df[KEYS].isna().any().any(),

        "All-diagnosis triples":
            df.all_count.sum() == 235126 * factor,

        "Primary triples":
            df.primary_count.sum() == 126712 * factor,

        "Eligible population":
            df.eligible_encounters.eq(expected_n).all(),

        "Positive combination counts":
            df.all_count.gt(0).all(),

        "Primary count within total":
            df.primary_count.between(
                0, df.all_count
            ).all(),

        "Joint count within diagnosis marginal":
            df.all_count.le(df.dx_encounters).all(),

        "Joint count within procedure marginal":
            df.all_count.le(df.px_encounters).all(),

        "Primary marginal within diagnosis marginal":
            df.primary_dx_encounters.between(
                0, df.dx_encounters
            ).all(),

        "Primary count within primary marginal":
            df.primary_count.le(
                df.primary_dx_encounters
            ).all(),

        "Marginals within population":
            (
                df.dx_encounters.between(1, expected_n)
                & df.px_encounters.between(1, expected_n)
            ).all(),

        "Leading combination":
            top.icd10_code == "C50.911"
            and top.cpt_code == "96413",

        "Leading frequency":
            top.all_count == 1619 * factor,

        "Leading primary frequency":
            top.primary_count == 1293 * factor,

        "Leading lift":
            abs(top.lift - 1.7293) < 0.00005,

        "Leading primary lift":
            abs(top.primary_lift - 2.3177) < 0.00005,

        "Lift formula":
            (df.lift - expected_lift)
            .abs().le(0.00005001).all(),

        "Primary lift formula":
            (
                (df.primary_lift - expected_primary_lift)
                .abs().le(0.00005001)
                | (
                    df.primary_lift.isna()
                    & expected_primary_lift.isna()
                )
            ).all(),

        "Support formula":
            (df.support_pct - expected_support)
            .abs().le(0.00005001).all(),

        "Minimum support rule":
            df.lift_eligible.eq("t").eq(
                df.all_count.ge(min_count)
            ).all(),

        "Frequency ordering":
            df[KEYS].equals(expected_order[KEYS]),

        "Frequency rank sequence":
            df.frequency_rank.tolist()
            == list(range(1, len(df) + 1)),

        "Primary rank sequence":
            primary_order.primary_rank.tolist()
            == list(range(1, len(df) + 1)),

        "Lift rank sequence":
            lift_order.lift_rank.tolist()
            == list(range(1, len(lift_order) + 1)),

        "Ineligible pairs have no lift rank":
            df.loc[
                df.lift_eligible.eq("f"), "lift_rank"
            ].isna().all(),
    }

    # Independent verification of counting strategy.
    # This intentionally shares the accepted punctuation
    # equivalence rule. It does not validate clinical aliases.
    # Independent verification:
    # Join source records before distinct counting.
    reference_sql = """
    SELECT
        REPLACE(d.icd10_code, '.', '') AS diagnosis_key,
        p.cpt_code,
        COUNT(DISTINCT e.encounter_id) AS all_count,
        COUNT(DISTINCT e.encounter_id) FILTER (
            WHERE d.is_primary IS TRUE
        ) AS primary_count
    FROM clinical.encounters e
    JOIN clinical.diagnoses d USING (encounter_id)
    JOIN clinical.procedures p USING (encounter_id)
    WHERE NULLIF(BTRIM(d.icd10_code), '') IS NOT NULL
      AND NULLIF(BTRIM(p.cpt_code), '') IS NOT NULL
    GROUP BY 1, 2;
    """

    reference = query(args.database, reference_sql)

    actual = df.assign(
        diagnosis_key=df.icd10_code.str.replace(
            ".", "", regex=False
        )
    )

    comparison = actual.merge(
        reference,
        on=["diagnosis_key", "cpt_code"],
        how="outer",
        suffixes=("_actual", "_reference"),
        indicator=True,
        validate="one_to_one",
    )

    checks["Independent combination coverage"] = (
        comparison["_merge"].eq("both").all()
    )

    checks["Independent all-count agreement"] = (
        comparison.all_count_actual.eq(
            comparison.all_count_reference
        ).all()
    )

    checks["Independent primary-count agreement"] = (
        comparison.primary_count_actual.eq(
            comparison.primary_count_reference
        ).all()
    )


    # Verify the SQL's actual threshold.
    checks["SQL support threshold"] = (
        df.min_support_count.eq(min_count).all()
    )

    expected_eligible = df.all_count.ge(min_count)

    checks["Eligible rank presence"] = (
        df.lift_rank.notna().eq(expected_eligible).all()
    )

    # Explicit sensitivity expectations for replicated data.
    if args.min_support_share == Decimal("0.01"):
        checks["Sensitivity: three eligible pairs"] = (
            df.lift_eligible.eq("t").sum() == 3
        )

        checks["Sensitivity: 297 ineligible pairs"] = (
            df.lift_eligible.eq("f").sum() == 297
        )

        checks["Sensitivity: excluded ranks are null"] = (
            df.loc[
                df.lift_eligible.eq("f"), "lift_rank"
            ].isna().sum() == 297
        )

    reference_marginals = query(
        args.database,
        (ROOT / "tests/sql/q02_reference_marginals.sql").read_text(),
    )

    reference_marginals["code"] = (
        reference_marginals["code"].astype(str)
    )

    def marginal(metric):
        return (
            reference_marginals.loc[
                reference_marginals.metric.eq(metric)
            ]
            .set_index("code")["encounter_count"]
        )

    population = marginal("population")
    dx_ref = marginal("diagnosis")
    primary_ref = marginal("primary_diagnosis")
    px_ref = marginal("procedure")

    dx_keys = df.icd10_code.str.replace(
        ".", "", regex=False
    )

    checks["Independent eligible population"] = (
        len(population) == 1
        and df.eligible_encounters.eq(population.loc["ALL"]).all()
    )

    checks["Independent diagnosis marginal coverage"] = (
        set(dx_keys) == set(dx_ref.index)
    )

    checks["Independent diagnosis marginals"] = (
        df.dx_encounters.eq(dx_keys.map(dx_ref)).all()
    )

    checks["Independent primary diagnosis marginals"] = (
        set(primary_ref.index).issubset(set(dx_keys))
        and df.primary_dx_encounters.eq(
            dx_keys.map(primary_ref).fillna(0)
        ).all()
    )

    checks["Independent procedure marginal coverage"] = (
        set(df.cpt_code) == set(px_ref.index)
    )

    checks["Independent procedure marginals"] = (
        df.px_encounters.eq(df.cpt_code.map(px_ref)).all()
    )

    print(f"Support share: {args.min_support_share}")
    print(f"Eligible pairs: {df.lift_eligible.eq('t').sum()}")
    print(f"Ineligible pairs: {df.lift_eligible.eq('f').sum()}")
    print(f"Smallest combination count: {df.all_count.min()}")


    golden_path = ROOT / "tests/golden/q02_factor1.csv"

    if golden_path.exists():
        golden = pd.read_csv(
            golden_path,
            dtype={"icd10_code": str, "cpt_code": str},
        )

        checks["Golden keys and frequency ordering"] = (
            df[KEYS].equals(golden[KEYS])
        )

        scaled_columns = [
            "all_count",
            "primary_count",
            "eligible_encounters",
            "dx_encounters",
            "primary_dx_encounters",
            "px_encounters",
        ]

        checks["Golden scaled counts and marginals"] = (
            df[scaled_columns].equals(
                golden[scaled_columns] * factor
            )
        )

        invariant_columns = [
            "lift",
            "primary_lift",
            "support_pct",
            "frequency_rank",
            "primary_rank",
        ]

        checks["Golden invariant metrics"] = (
            df[invariant_columns].equals(
                golden[invariant_columns]
            )
        )

        # Lift eligibility and ranks depend on support share.
        # Compare directly only at the golden threshold.
        if args.min_support_share == Decimal("0.001"):
            checks["Golden lift eligibility"] = (
                df.lift_eligible.equals(golden.lift_eligible)
            )

            checks["Golden lift ranks"] = (
                df.lift_rank.equals(golden.lift_rank)
            )

    elif factor != 1:
        raise SystemExit(
            "FAIL: Factor-1 golden reference is required"
        )

    print(f"Database: {args.database}")
    print(f"Scale factor: {factor}")
    print(f"Minimum lift support: {min_count}\n")

    for name, passed in checks.items():
        print(f"{'PASS' if passed else 'FAIL'} | {name}")

    print(
        f"\n{sum(checks.values())}/{len(checks)} checks passed"
    )

    print(f"Output: {args.output}")

    raise SystemExit(0 if all(checks.values()) else 1)


if __name__ == "__main__":
    main()
