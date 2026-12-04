"""Build a transactional PostgreSQL dataset-loading stream."""

import json
import shutil
import sys
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]

DATABASES = {
    1: "healthtech_baseline",
    2: "healthtech_mutation",
    4: "healthtech_default",
    12: "healthtech_stress",
}

TABLES = (
    "specialties",
    "departments",
    "providers",
    "patients",
    "encounters",
    "diagnoses",
    "procedures",
    "billing",
)


def main():
    factor = int(sys.argv[1])
    database = sys.argv[2]

    if DATABASES.get(factor) != database:
        raise ValueError("Invalid factor/database combination")

    dataset = ROOT / "generated" / (
        "factor2_mutation" if factor == 2
        else f"factor{factor}"
    )

    manifest = json.loads(
        (dataset / "manifest.json").read_text()
    )

    if manifest["factor"] != factor:
        raise ValueError("Manifest factor mismatch")

    output = sys.stdout.buffer

    def emit(text):
        output.write((text + "\n").encode("utf-8"))

    emit("BEGIN;")

    # Fail before executing destructive schema SQL if
    # the connection points to an unexpected database.
    emit(f"""
DO $guard$
BEGIN
    IF current_database() <> '{database}' THEN
        RAISE EXCEPTION 'Unexpected target database';
    END IF;

    IF EXISTS (
        SELECT 1
        FROM pg_namespace
        WHERE nspname = 'clinical'
    ) THEN
        RAISE EXCEPTION 'Clinical schema already exists';
    END IF;
END
$guard$;
""")

    schema = ROOT / "M04_Resources" / "schema.sql"

    emit(schema.read_text(encoding="utf-8"))

    for table in TABLES:

        emit(
            f"COPY clinical.{table} FROM STDIN "
            "WITH (FORMAT csv, HEADER true, NULL '');"
        )

        path = dataset / f"{table}.csv"

        # Stream bytes without loading the complete file.
        with path.open("rb") as handle:
            shutil.copyfileobj(
                handle,
                output,
                length=1024 * 1024,
            )

        # Match the COPY terminator to the CSV line ending.
        with path.open("rb") as handle:
            handle.seek(-2, 2)
            ending = handle.read(2)

        if ending == b"\r\n":
            terminator = b"\\.\r\n"
        elif ending.endswith(b"\n"):
            terminator = b"\\.\n"
        else:
            raise ValueError(
                f"CSV has no supported final newline: {path}"
            )

        output.write(terminator)

    # Independent database counts, with expectations
    # obtained from the generation manifest.
    for table in TABLES:

        expected = int(
            manifest["tables"][table]["expected_rows"]
        )

        emit(f"""
DO $check$
DECLARE
    actual bigint;
BEGIN
    SELECT count(*) INTO actual
    FROM clinical.{table};

    IF actual <> {expected} THEN
        RAISE EXCEPTION
            'Row count mismatch for {table}: %',
            actual;
    END IF;

    RAISE NOTICE
        'PASS | {table}: % records',
        actual;
END
$check$;
""")

    emit("COMMIT;")
    output.flush()


if __name__ == "__main__":
    main()
