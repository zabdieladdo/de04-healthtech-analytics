"""Deterministic HealthTech dataset scaling.

Inspect identifier domains, validate scaling bounds,
and generate deterministic replicated datasets.
"""

import argparse
import csv
import json
import hashlib
import shutil
import tempfile
from pathlib import Path


PG_INT_MIN = -(2**31)
PG_INT_MAX = 2**31 - 1

ROOT = Path(__file__).resolve().parents[1]
DEFAULT_SOURCE = ROOT / "M04_Resources" / "data"

DOMAINS = {
    "patient": (
        ("patients", "patient_id"),
        ("encounters", "patient_id"),
    ),
    "encounter": (
        ("encounters", "encounter_id"),
        ("diagnoses", "encounter_id"),
        ("procedures", "encounter_id"),
        ("billing", "encounter_id"),
    ),
    "diagnosis": (
        ("diagnoses", "diagnosis_id"),
    ),
    "procedure": (
        ("procedures", "procedure_id"),
    ),
    "billing": (
        ("billing", "billing_id"),
    ),
}


def inspect_column(source, table, column):
    """Inspect a CSV identifier column without loading it into memory."""

    path = source / f"{table}.csv"

    minimum = None
    maximum = None
    rows = 0
    non_null = 0
    nulls = 0

    with path.open(
        encoding="utf-8-sig",
        newline=""
    ) as handle:

        reader = csv.DictReader(handle, quoting=csv.QUOTE_NOTNULL)

        if column not in (reader.fieldnames or []):
            raise ValueError(
                f"Missing column: {table}.{column}"
            )

        for row in reader:
            rows += 1
            raw = row[column]

            if raw is None:
                nulls += 1
                continue

            try:
                value = int(raw)
            except (TypeError, ValueError) as exc:
                raise ValueError(
                    f"Invalid identifier in "
                    f"{table}.{column}, row {rows}: {raw!r}"
                ) from exc

            if not PG_INT_MIN <= value <= PG_INT_MAX:
                raise OverflowError(
                    f"Source identifier outside integer bounds: "
                    f"{table}.{column}={value}"
                )

            non_null += 1

            minimum = (
                value if minimum is None
                else min(minimum, value)
            )

            maximum = (
                value if maximum is None
                else max(maximum, value)
            )

    return {
        "table": table,
        "column": column,
        "rows": rows,
        "non_null": non_null,
        "nulls": nulls,
        "minimum": minimum,
        "maximum": maximum,
    }


def choose_stride(minimum, maximum):
    """Choose a conservative stride for the full ID domain."""

    if minimum > maximum:
        raise ValueError("Invalid identifier range")

    return max(
        maximum + 1,
        maximum - minimum + 1,
        1,
    )


def validate_domain(minimum, maximum, stride, factor):
    """Reject overlapping blocks and integer overflow."""

    if factor < 1:
        raise ValueError("Factor must be at least 1")

    if minimum > maximum:
        raise ValueError("Invalid identifier range")

    if stride <= maximum - minimum:
        raise ValueError(
            "Identifier stride permits overlapping blocks"
        )

    scaled_minimum = minimum
    scaled_maximum = maximum + (factor - 1) * stride

    if scaled_minimum < PG_INT_MIN:
        raise OverflowError(
            "Scaled identifier below PostgreSQL integer minimum"
        )

    if scaled_maximum > PG_INT_MAX:
        raise OverflowError(
            "Scaled identifier exceeds PostgreSQL integer maximum"
        )

    return scaled_minimum, scaled_maximum


def inspect_domains(source, factor):
    """Build and validate a data-derived identifier mapping plan."""

    if factor < 1:
        raise ValueError("Factor must be at least 1")

    plan = {}

    for domain, columns in DOMAINS.items():

        profiles = [
            inspect_column(source, table, column)
            for table, column in columns
        ]

        populated = [
            profile for profile in profiles
            if profile["non_null"] > 0
        ]

        if not populated:
            raise ValueError(
                f"No identifiers found in domain: {domain}"
            )

        minimum = min(
            profile["minimum"]
            for profile in populated
        )

        maximum = max(
            profile["maximum"]
            for profile in populated
        )

        stride = choose_stride(minimum, maximum)

        scaled_minimum, scaled_maximum = validate_domain(
            minimum,
            maximum,
            stride,
            factor,
        )

        plan[domain] = {
            "minimum": minimum,
            "maximum": maximum,
            "stride": stride,
            "scaled_minimum": scaled_minimum,
            "scaled_maximum": scaled_maximum,
            "integer_headroom": PG_INT_MAX - scaled_maximum,
            "columns": profiles,
        }

    return plan



SHARED_TABLES = (
    "specialties",
    "departments",
    "providers",
)

REPLICATED_TABLES = (
    "patients",
    "encounters",
    "diagnoses",
    "procedures",
    "billing",
)

TABLES = SHARED_TABLES + REPLICATED_TABLES


def file_sha256(path):
    """Calculate SHA-256 using bounded memory."""

    digest = hashlib.sha256()

    with path.open("rb") as handle:
        for chunk in iter(
            lambda: handle.read(1024 * 1024),
            b"",
        ):
            digest.update(chunk)

    return digest.hexdigest()


def count_csv_rows(path):
    """Count data records, excluding the header."""

    with path.open(
        encoding="utf-8-sig",
        newline="",
    ) as handle:
        reader = csv.reader(handle)
        next(reader)
        return sum(1 for _ in reader)


def column_strides(plan, table):
    """Return the mapping rules for one table."""

    return {
        column: plan[domain]["stride"]
        for domain, columns in DOMAINS.items()
        for source_table, column in columns
        if source_table == table
    }


def replicate_table(source, destination, factor, strides):
    """Stream complete copies while remapping identifiers."""

    written = 0

    with destination.open(
        "w",
        encoding="utf-8",
        newline="",
    ) as output:

        writer = None

        for copy_index in range(factor):

            with source.open(
                encoding="utf-8-sig",
                newline="",
            ) as handle:

                reader = csv.DictReader(handle, quoting=csv.QUOTE_NOTNULL)

                if writer is None:
                    writer = csv.DictWriter(
                        output,
                        fieldnames=reader.fieldnames,
                        lineterminator="\n",
                        quoting=csv.QUOTE_NOTNULL,
                    )
                    writer.writeheader()

                for row in reader:

                    for column, stride in strides.items():

                        if row[column] is None:
                            continue

                        if copy_index == 0:
                            continue

                        value = (
                            int(row[column])
                            + copy_index * stride
                        )

                        if not PG_INT_MIN <= value <= PG_INT_MAX:
                            raise OverflowError(
                                f"Generated identifier overflow: "
                                f"{column}={value}"
                            )

                        row[column] = str(value)

                    writer.writerow(row)
                    written += 1

    return written


def generate_dataset(source, output, factor, plan):
    """Generate a complete deterministic dataset."""

    source = source.resolve()
    output = output.resolve()

    if output == source or source in output.parents:
        raise ValueError(
            "Output cannot be inside the source directory"
        )

    protected = (ROOT / "M04_Resources").resolve()

    if output == protected or protected in output.parents:
        raise ValueError(
            "Output cannot be inside M04_Resources"
        )

    if output.exists():
        raise FileExistsError(
            f"Output already exists: {output}"
        )

    source_hashes = {}
    source_counts = {}

    for table in TABLES:
        path = source / f"{table}.csv"

        source_hashes[table] = file_sha256(path)
        source_counts[table] = count_csv_rows(path)

    output.parent.mkdir(
        parents=True,
        exist_ok=True,
    )

    temporary = Path(
        tempfile.mkdtemp(
            prefix=f".{output.name}-",
            dir=output.parent,
        )
    )

    manifest = {
        "format_version": 1,
        "factor": factor,
        "identifier_domains": plan,
        "tables": {},
    }

    try:
        for table in TABLES:

            original = source / f"{table}.csv"
            destination = temporary / f"{table}.csv"

            shared = table in SHARED_TABLES

            if shared:
                shutil.copyfile(
                    original,
                    destination,
                )
                actual = count_csv_rows(destination)
            else:
                actual = replicate_table(
                    original,
                    destination,
                    factor,
                    column_strides(plan, table),
                )

            expected = (
                source_counts[table]
                if shared
                else source_counts[table] * factor
            )

            if actual != expected:
                raise ValueError(
                    f"Row count mismatch for {table}: "
                    f"{actual} != {expected}"
                )

            manifest["tables"][table] = {
                "treatment": (
                    "shared" if shared else "replicated"
                ),
                "source_rows": source_counts[table],
                "expected_rows": expected,
                "written_rows": actual,
                "source_sha256": source_hashes[table],
                "output_sha256": file_sha256(destination),
                "output_bytes": destination.stat().st_size,
            }

            print(
                f"PASS | {table}: {actual:,} records"
            )

        for table in TABLES:
            current = file_sha256(
                source / f"{table}.csv"
            )

            if current != source_hashes[table]:
                raise ValueError(
                    f"Source changed during generation: {table}"
                )

        manifest["total_rows"] = sum(
            table["written_rows"]
            for table in manifest["tables"].values()
        )

        manifest["status"] = "GENERATED"

        (temporary / "manifest.json").write_text(
            json.dumps(manifest, indent=2) + "\n",
            encoding="utf-8",
        )

        temporary.rename(output)

    except BaseException:
        shutil.rmtree(
            temporary,
            ignore_errors=True,
        )
        raise

    print(f"Total records: {manifest['total_rows']:,}")
    print(f"Output: {output}")
    print("GENERATION COMPLETE")

    return manifest


def main():
    parser = argparse.ArgumentParser(
        description=__doc__
    )

    parser.add_argument(
        "--source",
        type=Path,
        default=DEFAULT_SOURCE,
    )

    parser.add_argument(
        "--factor",
        type=int,
        default=4,
    )

    mode = parser.add_mutually_exclusive_group(
        required=True
    )

    mode.add_argument(
        "--preflight",
        action="store_true",
        help="Inspect identifiers without generating data",
    )

    mode.add_argument(
        "--generate",
        action="store_true",
        help="Generate a scaled dataset",
    )

    parser.add_argument(
        "--output",
        type=Path,
        help="New output directory for generated files",
    )

    args = parser.parse_args()

    try:
        plan = inspect_domains(
            args.source,
            args.factor,
        )

        if args.generate:
            if args.output is None:
                parser.error(
                    "--generate requires --output"
                )

            generate_dataset(
                args.source,
                args.output,
                args.factor,
                plan,
            )
            return
    except (ValueError, OverflowError, OSError) as exc:
        parser.exit(
            1,
            f"PREFLIGHT FAILED: {exc}\n"
        )

    print(json.dumps({
        "status": "PASS",
        "factor": args.factor,
        "postgres_integer_max": PG_INT_MAX,
        "domains": plan,
    }, indent=2))


if __name__ == "__main__":
    main()
