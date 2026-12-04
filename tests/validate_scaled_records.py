"""Independently validate every loaded scaled clinical record."""

import argparse
import csv
import subprocess
import tempfile
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]

DATABASES = {
    1: "healthtech_baseline",
    2: "healthtech_mutation",
    4: "healthtech_default",
    12: "healthtech_stress",
}

# Verified identifier contract from the scaling preflight.
STRIDES = {
    "patient_id": 999997,
    "encounter_id": 2099464,
    "diagnosis_id": 4255613,
    "procedure_id": 6126378,
    "billing_id": 8136613,
}

# Table: (primary key, transformed columns)
TABLES = {
    "specialties": ("specialty_id", ()),
    "departments": ("department_id", ()),
    "providers": ("provider_id", ()),
    "patients": ("patient_id", ("patient_id",)),
    "encounters": (
        "encounter_id",
        ("encounter_id", "patient_id"),
    ),
    "diagnoses": (
        "diagnosis_id",
        ("diagnosis_id", "encounter_id"),
    ),
    "procedures": (
        "procedure_id",
        ("procedure_id", "encounter_id"),
    ),
    "billing": (
        "billing_id",
        ("billing_id", "encounter_id"),
    ),
}


def export_command(database, table, key):
    sql = f"""
        COPY (
            SELECT *
            FROM clinical.{table}
            ORDER BY {key}
        ) TO STDOUT
        WITH (FORMAT csv, HEADER true, NULL '');
    """

    return [
        "docker", "compose", "exec", "-T", "db",
        "psql", "-X", "-q",
        "-v", "ON_ERROR_STOP=1",
        "-U", "healthtech",
        "-d", database,
        "-c", sql,
    ]


def reader(handle):
    return csv.reader(
        handle,
        quoting=csv.QUOTE_NOTNULL,
    )


def validate_table(database, factor, table, directory):
    key, transformed = TABLES[table]

    copies = factor if transformed else 1

    source_path = directory / f"{table}.csv"

    # Export one original table to temporary storage.
    with source_path.open("wb") as output:
        subprocess.run(
            export_command("healthtech", table, key),
            stdout=output,
            check=True,
            cwd=ROOT,
        )

    checked = 0

    # Stream actual PostgreSQL records.
    with tempfile.TemporaryFile() as errors:
        with subprocess.Popen(
            export_command(database, table, key),
            stdout=subprocess.PIPE,
            stderr=errors,
            text=True,
            encoding="utf-8",
            cwd=ROOT,
        ) as process:

            try:
                actual = reader(process.stdout)
                actual_header = next(actual)

                for replica in range(copies):
                    with source_path.open(
                        encoding="utf-8",
                        newline="",
                    ) as source:

                        original = reader(source)
                        header = next(original)

                        if actual_header != header:
                            raise ValueError(
                                f"{table}: header mismatch"
                            )

                        positions = {
                            header.index(column): STRIDES[column]
                            for column in transformed
                        }

                        for row_number, row in enumerate(
                            original, start=1
                        ):
                            expected = row.copy()

                            for index, stride in positions.items():
                                if expected[index] is not None:
                                    expected[index] = str(
                                        int(expected[index])
                                        + replica * stride
                                    )

                            observed = next(actual, None)

                            if observed is None:
                                raise ValueError(
                                    f"{table}: missing record; "
                                    f"replica={replica}, "
                                    f"row={row_number}"
                                )

                            if observed != expected:
                                differences = [
                                    name
                                    for name, a, b in zip(
                                        header,
                                        expected,
                                        observed,
                                    )
                                    if a != b
                                ]

                                raise ValueError(
                                    f"{table}: record mismatch; "
                                    f"replica={replica}, "
                                    f"row={row_number}, "
                                    f"columns={differences}"
                                )

                            checked += 1

                if next(actual, None) is not None:
                    raise ValueError(
                        f"{table}: unexpected additional records"
                    )

                status = process.wait()

                if status != 0:
                    errors.seek(0)
                    raise RuntimeError(
                        errors.read().decode(
                            "utf-8", errors="replace"
                        )
                    )

            except BaseException:
                if process.poll() is None:
                    process.kill()
                process.wait()
                raise

    source_path.unlink()

    print(
        f"PASS | {table} | "
        f"records={checked} | copies={copies}",
        flush=True,
    )

    return checked


def main():
    parser = argparse.ArgumentParser()

    parser.add_argument(
        "--factor",
        type=int,
        choices=DATABASES,
        required=True,
    )

    args = parser.parse_args()

    factor = args.factor
    database = DATABASES[factor]

    print(f"Reference: healthtech")
    print(f"Target: {database}")
    print(f"Factor: {factor}")

    total = 0

    with tempfile.TemporaryDirectory(
        prefix="healthtech-validation-"
    ) as temporary:

        directory = Path(temporary)

        for table in TABLES:
            total += validate_table(
                database,
                factor,
                table,
                directory,
            )

    print()
    print(f"RESULT: {len(TABLES)}/{len(TABLES)} tables passed")
    print(f"Total records verified: {total}")
    print("Record-level mismatches: 0")

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
