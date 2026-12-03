"""Validate and fingerprint benchmark reporting results."""

import csv
import hashlib
import json

from collections import Counter
from datetime import date
from decimal import Decimal
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]

REFERENCE_ROOT = (
    ROOT / "dev_notes/evidence/scaled_queries"
)

TEXT_COLUMNS = {
    "specialty_name",
    "specialty",
    "visit_type",
    "icd10_code",
    "cpt_code",
    "duplicate_policy",
}

DATE_COLUMNS = {
    "report_month",
    "billing_month",
    "observation_cutoff",
}

BOOLEAN_COLUMNS = {
    "lift_eligible",
    "include_planned",
}

DECIMAL_COLUMNS = {
    "support_pct",
    "lift",
    "primary_lift",
    "headline_rate_pct",
    "headline_ci_lower_pct",
    "headline_ci_upper_pct",
    "b_all_rate_pct",
    "b_excl_rate_pct",
    "planned_exclusion_delta_pp",
    "c_rate_pct",
    "a_rate_pct",
    "total_charged",
    "total_paid",
    "charge_payment_difference",
    "suspected_excess_charges",
    "suspected_excess_payments",
    "hypothetical_dedup_charges",
    "hypothetical_dedup_payments",
    "headline_charges",
    "headline_payments",
}

INTEGER_COLUMNS = {
    "specialty_id",
    "encounter_count",
    "distinct_patients",
    "referenced_distinct_patients",
    "unmatched_patient_encounters",
    "distinct_patient_gap",
    "all_count",
    "primary_count",
    "eligible_encounters",
    "dx_encounters",
    "primary_dx_encounters",
    "px_encounters",
    "min_support_count",
    "frequency_rank",
    "primary_rank",
    "lift_rank",
    "is_network_total",
    "headline_numerator",
    "headline_denominator",
    "headline_rank",
    "b_all_numerator",
    "b_all_denominator",
    "b_all_rank",
    "b_excl_numerator",
    "b_excl_denominator",
    "b_excl_rank",
    "c_numerator",
    "c_denominator",
    "a_numerator",
    "a_denominator",
    "billing_records",
    "missing_encounter_records",
    "orphan_encounter_records",
    "missing_specialty_records",
    "unmapped_specialty_records",
    "suspected_excess_records",
    "hypothetical_dedup_records",
    "headline_billing_records",
}

NULLABLE_COLUMNS = {
    "specialty_id",
    "headline_rank",
    "b_all_rank",
    "b_excl_rank",
    "lift_rank",
    "primary_lift",
    "lift",
}

KEY_COLUMNS = {
    "q01": (
        "report_month",
        "specialty_id",
        "visit_type",
    ),
    "q02": (
        "icd10_code",
        "cpt_code",
    ),
    "q03": (
        "is_network_total",
        "specialty_id",
    ),
    "q04": (
        "billing_month",
        "specialty_id",
    ),
}


def reference_path(query, factor):
    paths = {
        "q01": f"q01/factor{factor}_golden.csv",
        "q02": f"q02/factor{factor}_default.csv",
        "q03": f"q03/factor{factor}/q03_included.csv",
        "q04": (
            f"q04/contract/factor{factor}/as_recorded.csv"
        ),
    }

    return REFERENCE_ROOT / paths[query]


def normalize(column, value):
    """Convert known SQL output types without rounding."""

    if value == "":
        if column in NULLABLE_COLUMNS:
            return None

        raise ValueError(
            f"Unexpected empty value: {column}"
        )

    if column in TEXT_COLUMNS:
        return value

    if column in DATE_COLUMNS:
        return date.fromisoformat(value).isoformat()

    if column in BOOLEAN_COLUMNS:
        mapping = {
            "t": True,
            "true": True,
            "f": False,
            "false": False,
        }

        if value.lower() not in mapping:
            raise ValueError(
                f"Invalid boolean: {column}={value}"
            )

        return mapping[value.lower()]

    if column in INTEGER_COLUMNS:
        number = Decimal(value)

        if not number.is_finite():
            raise ValueError(f"Non-finite integer: {column}")

        if number != number.to_integral_value():
            raise ValueError(
                f"Non-integral value: {column}={value}"
            )

        return int(number)

    if column in DECIMAL_COLUMNS:
        number = Decimal(value)

        if not number.is_finite():
            raise ValueError(
                f"Non-finite decimal: {column}"
            )

        return number

    raise ValueError(f"Unknown output column: {column}")


def read_result(path):
    """Read and validate a CSV result."""

    with Path(path).open(
        newline="", encoding="utf-8"
    ) as f:

        reader = csv.DictReader(f, strict=True)
        columns = reader.fieldnames

        if not columns:
            raise ValueError(f"Missing header: {path}")

        if len(columns) != len(set(columns)):
            raise ValueError(f"Duplicate columns: {path}")

        rows = []

        for row in reader:
            if None in row or any(
                value is None for value in row.values()
            ):
                raise ValueError(
                    f"Malformed CSV row: {path}"
                )

            rows.append({
                column: normalize(column, row[column])
                for column in columns
            })

    if not rows:
        raise ValueError(f"Empty result: {path}")

    return columns, rows


def row_key(query, row):
    return tuple(
        row[column]
        for column in KEY_COLUMNS[query]
    )


def indexed_rows(query, rows):
    result = {}

    for row in rows:
        key = row_key(query, row)

        if key in result:
            raise ValueError(
                f"Duplicate reporting key: {query}"
            )

        result[key] = row

    return result


def nullable_order(value):
    """Represent SQL ascending NULLS LAST ordering."""

    return (value is None, value)


def order_key(query, row):

    if query == "q01":
        return (
            row["report_month"],
            nullable_order(row["specialty_id"]),
            row["visit_type"],
        )

    if query == "q02":
        return (row["frequency_rank"],)

    if query == "q03":
        return (
            -row["is_network_total"],
            nullable_order(row["headline_rank"]),
            nullable_order(row["specialty_id"]),
        )

    if query == "q04":
        return (
            row["billing_month"],
            nullable_order(row["specialty_id"]),
        )

    raise ValueError(f"Unknown query: {query}")


def validate_order(query, rows):

    observed = [
        order_key(query, row)
        for row in rows
    ]

    if observed != sorted(observed):
        raise ValueError(
            f"SQL result ordering mismatch: {query}"
        )

    if query == "q02":
        ranks = [
            row["frequency_rank"]
            for row in rows
        ]

        if ranks != list(range(1, len(rows) + 1)):
            raise ValueError(
                "Q02 frequency ranks are not sequential"
            )


def canonical_value(value):
    """Canonical decimal formatting without rounding."""

    if isinstance(value, Decimal):
        if value == 0:
            return "0"

        text = format(value, "f")

        if "." in text:
            text = text.rstrip("0").rstrip(".")

        return text

    return value


def canonical_rows(columns, rows):

    return [
        json.dumps(
            [
                canonical_value(row[column])
                for column in columns
            ],
            ensure_ascii=False,
            separators=(",", ":"),
            allow_nan=False,
        )
        for row in rows
    ]


def canonical_hash(columns, rows, sort_rows=False):

    encoded_rows = canonical_rows(columns, rows)

    if sort_rows:
        encoded_rows.sort()

    payload = (
        json.dumps(
            columns,
            ensure_ascii=False,
            separators=(",", ":"),
        )
        + "\n"
        + "\n".join(encoded_rows)
        + "\n"
    )

    return hashlib.sha256(
        payload.encode("utf-8")
    ).hexdigest()


def compare_result(query, factor, actual_path):

    expected_path = reference_path(query, factor)

    expected_columns, expected_rows = read_result(
        expected_path
    )

    actual_columns, actual_rows = read_result(
        actual_path
    )

    if actual_columns != expected_columns:
        raise ValueError("Result column mismatch")

    if len(actual_rows) != len(expected_rows):
        raise ValueError("Result row-count mismatch")

    expected = indexed_rows(query, expected_rows)
    actual = indexed_rows(query, actual_rows)

    if expected.keys() != actual.keys():
        raise ValueError("Reporting key mismatch")

    comparisons = 0

    for key, expected_row in expected.items():

        for column in expected_columns:

            if actual[key][column] != expected_row[column]:
                raise ValueError(
                    f"Value mismatch: {query}, "
                    f"factor={factor}, column={column}"
                )

            comparisons += 1

    validate_order(query, actual_rows)

    return {
        "query": query,
        "factor": factor,
        "rows": len(expected_rows),
        "columns": expected_columns,
        "field_comparisons": comparisons,
        "reference_sha256": hashlib.sha256(
            expected_path.read_bytes()
        ).hexdigest(),
        "raw_sha256": hashlib.sha256(
            Path(actual_path).read_bytes()
        ).hexdigest(),
        "ordered_sha256": canonical_hash(
            actual_columns, actual_rows
        ),
        "sorted_sha256": canonical_hash(
            actual_columns, actual_rows,
            sort_rows=True,
        ),
    }


def verify_frozen_result(
    query, factor, actual_path, sql_sha256,
    database, parameters,
):
    """Verify actual output against the frozen manifest."""

    manifest_path = (
        ROOT / "evidence/benchmark_references.json"
    )

    manifest_bytes = manifest_path.read_bytes()
    manifest = json.loads(manifest_bytes)

    if manifest["version"] != 1:
        raise ValueError("Unsupported reference version")

    scenario = f"{query}_factor{factor}"
    expected = manifest["scenarios"][scenario]

    context = {
        "query": query,
        "factor": factor,
        "database": database,
        "parameters": parameters,
        "sql_sha256": sql_sha256,
    }

    for field, value in context.items():
        if expected[field] != value:
            raise ValueError(
                f"Frozen context mismatch: {field}"
            )

    columns, rows = read_result(actual_path)

    indexed_rows(query, rows)
    validate_order(query, rows)

    observed = {
        "rows": len(rows),
        "columns": columns,
        "ordered_sha256": canonical_hash(
            columns, rows
        ),
        "sorted_sha256": canonical_hash(
            columns, rows, sort_rows=True
        ),
    }

    for field, value in observed.items():
        if expected[field] != value:
            raise ValueError(
                f"Frozen result mismatch: {field}"
            )

    return {
        "status": "pass",
        "scenario": scenario,
        **observed,
        "raw_sha256": hashlib.sha256(
            Path(actual_path).read_bytes()
        ).hexdigest(),
        "manifest_sha256": hashlib.sha256(
            manifest_bytes
        ).hexdigest(),
    }
