"""Prepare checksum-verified SQL for controlled benchmarking."""

import hashlib
from dataclasses import dataclass
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]

MANIFEST = (
    ROOT
    / "evidence/baseline_queries.sha256"
)


@dataclass(frozen=True)
class QuerySpec:
    filename: str
    total_lines: int
    main_start: int
    main_end: int
    parameters: tuple


QUERIES = {
    "q01": QuerySpec(
        "q01_monthly_encounters.sql",
        47, 10, 47,
        (),
    ),
    "q02": QuerySpec(
        "q02_diagnosis_procedure_combinations.sql",
        200, 37, 198,
        (("min_support_share", "0.001"),),
    ),
    "q03": QuerySpec(
        "q03_readmission_rates.sql",
        319, 58, 317,
        (
            ("include_planned", "true"),
            ("observation_cutoff", "2026-08-31"),
        ),
    ),
    "q04": QuerySpec(
        "q04_monthly_revenue.sql",
        327, 83, 325,
        (("duplicate_policy", "as_recorded"),),
    ),
}


DATABASES = {
    1: "healthtech_baseline",
    4: "healthtech_default",
    12: "healthtech_stress",
}


def load_verified_sql(query_id):
    """Load SQL only if its frozen checksum matches."""

    spec = QUERIES[query_id]

    relative_path = f"sql/baseline/{spec.filename}"
    path = ROOT / relative_path

    checksums = {}

    for line in MANIFEST.read_text().splitlines():
        digest, filename = line.split(maxsplit=1)
        checksums[filename.lstrip("*")] = digest

    if relative_path not in checksums:
        raise ValueError(
            f"Missing frozen checksum: {relative_path}"
        )

    content = path.read_bytes()
    actual = hashlib.sha256(content).hexdigest()

    if actual != checksums[relative_path]:
        raise ValueError(
            f"Baseline checksum mismatch: {relative_path}"
        )

    lines = content.decode("utf-8").splitlines(
        keepends=True
    )

    if len(lines) != spec.total_lines:
        raise ValueError(
            f"Unexpected line count: {relative_path}"
        )

    prefix = "".join(lines[:spec.main_start - 1])

    main = "".join(
        lines[spec.main_start - 1:spec.main_end]
    )

    suffix = "".join(lines[spec.main_end:])

    if not main.lstrip().startswith(("SELECT ", "SELECT\n", "WITH ")):
        raise ValueError("Unexpected main statement start")

    if not main.rstrip().endswith(";"):
        raise ValueError("Main statement is not terminated")

    return prefix, main, suffix


def parameter_args(query_id):
    """Return explicit psql reporting parameters."""

    args = []

    for name, value in QUERIES[query_id].parameters:
        args.extend(["-v", f"{name}={value}"])

    return args


def prepare_sql(query_id, mode):
    """Generate instrumentation without changing SQL logic."""

    prefix, main, suffix = load_verified_sql(query_id)

    main = main.rstrip("\n") + "\n"

    if mode == "timing":
        return (
            prefix
            + "\\timing on\n"
            + main
            + "\\timing off\n"
            + suffix
        )

    if mode == "plan":
        return (
            prefix
            + "EXPLAIN (ANALYZE, BUFFERS, "
              "TIMING OFF, FORMAT JSON)\n"
            + main
            + suffix
        )

    if mode == "original":
        return prefix + main + suffix

    raise ValueError(f"Unsupported mode: {mode}")
