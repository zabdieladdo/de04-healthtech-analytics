"""Verify that scaling validators reject deliberate corruption."""

import csv
import subprocess
import sys
from pathlib import Path

from validate_scaled_records import validate_table

ROOT = Path(__file__).resolve().parents[1]
DATABASE = "healthtech_mutation"

EVIDENCE = (
    ROOT / "dev_notes/evidence/scaling_validation/mutations"
)

PATIENT_STRIDE = 999997
ENCOUNTER_STRIDE = 2099464
DIAGNOSIS_STRIDE = 4255613
PROCEDURE_STRIDE = 6126378
BILLING_STRIDE = 8136613


def execute_sql(sql):
    """Execute SQL only against the designated scratch database."""

    guarded_sql = """
    BEGIN;

    DO $guard$
    BEGIN
        IF current_database() <> 'healthtech_mutation' THEN
            RAISE EXCEPTION 'Unsafe mutation target';
        END IF;
    END
    $guard$;

    SET LOCAL max_parallel_workers_per_gather = 0;
    """ + sql + "\nCOMMIT;\n"

    result = subprocess.run(
        [
            "docker", "compose", "exec", "-T", "db",
            "psql", "-X", "-v", "ON_ERROR_STOP=1",
            "-U", "healthtech",
            "-d", DATABASE,
        ],
        input=guarded_sql,
        text=True,
        capture_output=True,
        cwd=ROOT,
    )

    if result.returncode != 0:
        raise RuntimeError(result.stderr)

    return result.stdout


def run_validator(script, directory):
    command = [
        sys.executable,
        str(ROOT / "tests" / script),
        "--factor", "2",
    ]

    if script == "validate_scaling_metrics.py":
        command.extend([
            "--output-dir", str(directory)
        ])

    result = subprocess.run(
        command,
        text=True,
        capture_output=True,
        cwd=ROOT,
    )

    log = result.stdout + result.stderr

    (directory / f"{script}.log").write_text(log)

    return result.returncode, log


def assert_metric_failure(directory, metric, expected, actual):
    path = directory / "factor2_comparison.csv"

    with path.open(newline="") as handle:
        rows = {
            row["metric"]: row
            for row in csv.DictReader(handle)
        }

    row = rows[metric]

    assert row["expected"] == str(expected), row
    assert row["actual"] == str(actual), row
    assert row["status"] == "FAIL", row


def mutation(
    name,
    table,
    column,
    condition,
    stride,
    expected_rows,
    metric=None,
):
    directory = EVIDENCE / name
    directory.mkdir(parents=True, exist_ok=False)

    print(f"\n=== {name} ===", flush=True)

    # Preserve the exact original values for restoration.
    keys = {
        "encounters": "encounter_id",
        "diagnoses": "diagnosis_id",
        "procedures": "procedure_id",
        "billing": "billing_id",
    }

    key = keys[table]

    backup = f"mutation_backup_{name.lower()}"

    execute_sql(f"""
        CREATE TABLE public.{backup} AS
        SELECT {key}, {column}
        FROM clinical.{table}
        WHERE {condition};

        DO $check$
        BEGIN
            IF (
                SELECT count(*) FROM public.{backup}
            ) <> {expected_rows} THEN
                RAISE EXCEPTION
                    'Unexpected mutation population';
            END IF;
        END
        $check$;
    """)

    try:
        output = execute_sql(f"""
            UPDATE clinical.{table} AS target
            SET {column} = original.{column} - {stride}
            FROM public.{backup} AS original
            WHERE target.{key} = original.{key};
        """)

        (directory / "mutation.log").write_text(output)

        status, log = run_validator(
            "validate_scaled_records.py",
            directory,
        )

        assert status != 0, "Corruption was accepted"

        assert f"{table}: record mismatch" in log, log
        assert f"columns=['{column}']" in log, log

        print(
            f"PASS | {name} | "
            f"record validator detected {column}",
            flush=True,
        )

        if metric is not None:
            metric_name, expected, actual = metric

            status, log = run_validator(
                "validate_scaling_metrics.py",
                directory,
            )

            assert status == 1, log

            assert_metric_failure(
                directory,
                metric_name,
                expected,
                actual,
            )

            print(
                f"PASS | {name} | "
                f"{metric_name}: "
                f"expected={expected}, actual={actual}",
                flush=True,
            )

    finally:
        output = execute_sql(f"""
            UPDATE clinical.{table} AS target
            SET {column} = original.{column}
            FROM public.{backup} AS original
            WHERE target.{key} = original.{key};

            DROP TABLE public.{backup};
        """)

        (directory / "restoration.log").write_text(output)

    validate_table(
        DATABASE,
        2,
        table,
        directory,
    )

    print(
        f"PASS | {name} | affected table restored",
        flush=True,
    )


def main():
    EVIDENCE.mkdir(parents=True, exist_ok=True)

    mutation(
        "M01",
        "encounters",
        "patient_id",
        f"""
        encounter_id > {ENCOUNTER_STRIDE}
        AND EXISTS (
            SELECT 1
            FROM clinical.patients AS p
            WHERE p.patient_id = encounters.patient_id
        )
        """,
        PATIENT_STRIDE,
        138593,
    )

    mutation(
        "M02",
        "encounters",
        "patient_id",
        f"""
        encounter_id > {ENCOUNTER_STRIDE}
        AND NOT EXISTS (
            SELECT 1
            FROM clinical.patients AS p
            WHERE p.patient_id = encounters.patient_id
        )
        """,
        PATIENT_STRIDE,
        95,
        ("distinct_orphan_patient_ids", 184, 92),
    )

    mutation(
        "M03",
        "diagnoses",
        "encounter_id",
        f"diagnosis_id > {DIAGNOSIS_STRIDE}",
        ENCOUNTER_STRIDE,
        255612,
        ("encounters_with_diagnoses", 271764, 135882),
    )

    mutation(
        "M04",
        "procedures",
        "encounter_id",
        f"procedure_id > {PROCEDURE_STRIDE}",
        ENCOUNTER_STRIDE,
        126377,
        ("encounters_with_procedures", 169072, 84536),
    )

    mutation(
        "M05",
        "billing",
        "encounter_id",
        f"billing_id > {BILLING_STRIDE}",
        ENCOUNTER_STRIDE,
        136612,
        ("encounters_with_billing", 271764, 135882),
    )

    mutation(
        "M06",
        "billing",
        "encounter_id",
        f"""
        billing_id > {BILLING_STRIDE}
        AND NOT EXISTS (
            SELECT 1
            FROM clinical.encounters AS e
            WHERE e.encounter_id = billing.encounter_id
        )
        """,
        ENCOUNTER_STRIDE,
        311,
        ("distinct_orphan_billing_encounter_ids", 618, 309),
    )

    print("\nRESULT: 6/6 relationship mutations passed")


if __name__ == "__main__":
    main()
