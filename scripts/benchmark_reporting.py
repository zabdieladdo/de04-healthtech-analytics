#!/usr/bin/env python3
"""Independent performance benchmark for the HealthTech reporting model."""

import csv
import hashlib
import json
import subprocess
import sys
import time

from datetime import datetime, timezone
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
QUERY_DIR = ROOT / "sql/reporting/queries"
EVIDENCE = ROOT / "dev_notes/evidence/reporting_benchmark"

DATABASES = {
    1: "healthtech_reporting_1x",
    4: "healthtech_reporting_4x",
    12: "healthtech_reporting_12x",
}

REPEATS = 3
WARMUPS = 1
TIMEOUT = 600

SCENARIOS = [
    ("q01", "standard", {}),
    ("q02", "support_0p001", {"min_support_share": "0.001"}),
    ("q02", "support_0p01", {"min_support_share": "0.01"}),
    ("q03", "planned_true", {
        "include_planned": "true",
        "observation_cutoff": "2026-08-31",
    }),
    ("q03", "planned_false", {
        "include_planned": "false",
        "observation_cutoff": "2026-08-31",
    }),
    ("q04", "as_recorded", {"duplicate_policy": "as_recorded"}),
    ("q04", "net", {"duplicate_policy": "net"}),
]


def git_commit():
    return subprocess.check_output(
        ["git", "rev-parse", "HEAD"],
        cwd=ROOT,
        text=True,
    ).strip()


def extract_query(query_id):
    filenames = {
        "q01": "q01_monthly_encounters.sql",
        "q02": "q02_diagnosis_procedure_combinations.sql",
        "q03": "q03_readmission_rates.sql",
        "q04": "q04_monthly_revenue.sql",
    }

    if query_id not in filenames:
        raise ValueError(f"Unknown query: {query_id}")

    path = QUERY_DIR / filenames[query_id]
    source = path.read_text(encoding="utf-8")
    lines = source.splitlines(keepends=True)

    if query_id == "q01":
        start = next(
            i for i, line in enumerate(lines)
            if line.strip().upper() == "SELECT"
        )
        end = len(lines)
    else:
        marker = {
            "q02": "WITH SETTINGS AS",
            "q03": "WITH SETTINGS AS",
            "q04": "WITH ATTRIBUTED AS",
        }[query_id]

        start = next(
            i for i, line in enumerate(lines)
            if line.strip().upper().startswith(marker)
        )

        end = next(
            (
                i for i in range(len(lines) - 1, start, -1)
                if lines[i].strip().upper() == "COMMIT;"
            ),
            len(lines),
        )

    sql = "".join(lines[start:end]).strip()

    if not sql.endswith(";"):
        raise ValueError(
            f"{query_id}: SQL statement is not terminated"
        )

    return sql, hashlib.sha256(
        source.encode("utf-8")
    ).hexdigest()


def docker_psql(database, sql, parameters):
    command = [
        "docker", "compose", "exec", "-T",
        "-e", "PGOPTIONS=-c statement_timeout=600000",
        "db", "psql",
        "-X", "-q", "-A", "-t",
        "-v", "ON_ERROR_STOP=1",
        "-U", "healthtech",
        "-d", database,
    ]

    for name, value in parameters.items():
        command.extend(["-v", f"{name}={value}"])

    result = subprocess.run(
        command,
        input=sql,
        text=True,
        capture_output=True,
        cwd=ROOT,
        timeout=TIMEOUT,
    )

    if result.returncode != 0:
        raise RuntimeError(
            f"PostgreSQL failed for {database}:\n"
            f"{result.stderr}\n{result.stdout}"
        )

    return result.stdout.strip()


def database_metadata(database):
    sql = """
    SELECT json_build_object(
        'database', current_database(),
        'postgres_version', current_setting('server_version'),
        'database_size_bytes',
            pg_database_size(current_database()),
        'shared_buffers', current_setting('shared_buffers'),
        'work_mem', current_setting('work_mem'),
        'effective_cache_size',
            current_setting('effective_cache_size'),
        'max_parallel_workers',
            current_setting('max_parallel_workers'),
        'max_parallel_workers_per_gather',
            current_setting('max_parallel_workers_per_gather'),
        'jit', current_setting('jit')
    )::text;
    """

    return json.loads(docker_psql(database, sql, {}))


def inspect_plan(plan):
    root = plan["Plan"]
    nodes = []

    def walk(node):
        nodes.append(node)
        for child in node.get("Plans", []):
            walk(child)

    walk(root)

    return {
        "planning_ms": plan.get("Planning Time", 0),
        "execution_ms": plan.get("Execution Time", 0),
        "shared_hit_blocks": root.get("Shared Hit Blocks", 0),
        "shared_read_blocks": root.get("Shared Read Blocks", 0),
        "temp_read_blocks": root.get("Temp Read Blocks", 0),
        "temp_written_blocks": root.get("Temp Written Blocks", 0),
        "estimated_rows": root.get("Plan Rows", 0),
        "actual_rows": root.get("Actual Rows", 0),
        "plan_nodes": len(nodes),
        "node_types": ",".join(
            sorted({n.get("Node Type", "") for n in nodes})
        ),
    }


def execute_plan(database, query, parameters):
    sql = (
        "EXPLAIN (ANALYZE, BUFFERS, "
        "TIMING ON, FORMAT JSON)\n"
        + query
    )

    started = time.perf_counter()

    output = docker_psql(database, sql, parameters)

    wall_ms = (time.perf_counter() - started) * 1000

    parsed = json.loads(output)
    if not parsed:
        raise RuntimeError("Empty EXPLAIN result")

    metrics = inspect_plan(parsed[0])
    metrics["client_wall_ms"] = round(wall_ms, 3)

    return metrics, parsed


def main():
    EVIDENCE.mkdir(parents=True, exist_ok=True)

    run_id = datetime.now(timezone.utc).strftime(
        "%Y%m%dT%H%M%SZ"
    )

    output_dir = EVIDENCE / f"run_{run_id}"
    output_dir.mkdir(parents=True, exist_ok=False)

    commit = git_commit()

    summary = []
    metadata = {
        "run_id": run_id,
        "git_commit": commit,
        "started_at": datetime.now(timezone.utc).isoformat(),
        "warmups": WARMUPS,
        "measured_repetitions": REPEATS,
        "timeout_seconds": TIMEOUT,
        "databases": {},
    }

    print("========== REPORTING BENCHMARK ==========")
    print(f"Git commit: {commit}")
    print(f"Output: {output_dir}")

    try:
        for factor, database in DATABASES.items():
            print(f"\n========== DATABASE {factor}x ==========")

            metadata["databases"][database] = (
                database_metadata(database)
            )

            for query_id, variant, parameters in SCENARIOS:
                print(
                    f"\nRunning {query_id.upper()} | "
                    f"{variant} | {factor}x"
                )

                query, digest = extract_query(query_id)

                scenario_dir = (
                    output_dir
                    / f"{factor}x"
                    / f"{query_id}_{variant}"
                )
                scenario_dir.mkdir(parents=True)

                results = []

                for iteration in range(WARMUPS + REPEATS):
                    metrics, plan = execute_plan(
                        database, query, parameters
                    )

                    is_warmup = iteration < WARMUPS

                    if not is_warmup:
                        run_number = iteration - WARMUPS + 1

                        plan_path = (
                            scenario_dir / f"run_{run_number}.json"
                        )
                        plan_path.write_text(
                            json.dumps(plan, indent=2) + "\n"
                        )

                        results.append(metrics)

                        summary.append({
                            "factor": factor,
                            "database": database,
                            "query": query_id,
                            "variant": variant,
                            "run": run_number,
                            "planning_ms": metrics["planning_ms"],
                            "execution_ms": metrics["execution_ms"],
                            "client_wall_ms": metrics["client_wall_ms"],
                            "shared_hit_blocks": metrics["shared_hit_blocks"],
                            "shared_read_blocks": metrics["shared_read_blocks"],
                            "temp_read_blocks": metrics["temp_read_blocks"],
                            "temp_written_blocks": metrics["temp_written_blocks"],
                            "estimated_rows": metrics["estimated_rows"],
                            "actual_rows": metrics["actual_rows"],
                            "plan_nodes": metrics["plan_nodes"],
                            "node_types": metrics["node_types"],
                            "sql_sha256": digest,
                        })

                        print(
                            f"  Run {run_number}: "
                            f"{metrics['execution_ms']:.3f} ms"
                        )
                    else:
                        print(
                            f"  Warm-up: "
                            f"{metrics['execution_ms']:.3f} ms"
                        )

                scenario_metadata = {
                    "database": database,
                    "factor": factor,
                    "query": query_id,
                    "variant": variant,
                    "parameters": parameters,
                    "sql_sha256": digest,
                    "results": results,
                }

                (scenario_dir / "metadata.json").write_text(
                    json.dumps(scenario_metadata, indent=2) + "\n"
                )

                times = sorted(
                    r["execution_ms"] for r in results
                )

                print(
                    f"  Median: {times[len(times) // 2]:.3f} ms"
                )

    except Exception as exc:
        metadata["status"] = "failed"
        metadata["error"] = str(exc)
        (output_dir / "metadata.json").write_text(
            json.dumps(metadata, indent=2) + "\n"
        )
        raise

    columns = list(summary[0].keys())

    with (output_dir / "benchmark_results.csv").open(
        "w", newline=""
    ) as f:
        writer = csv.DictWriter(f, fieldnames=columns)
        writer.writeheader()
        writer.writerows(summary)

    # Consolidated median summary.
    grouped = {}

    for row in summary:
        key = (
            row["factor"],
            row["query"],
            row["variant"],
        )
        grouped.setdefault(key, []).append(row)

    with (output_dir / "benchmark_medians.csv").open(
        "w", newline=""
    ) as f:
        fields = [
            "factor", "query", "variant",
            "median_planning_ms",
            "median_execution_ms",
            "min_execution_ms",
            "max_execution_ms",
        ]
        writer = csv.DictWriter(f, fieldnames=fields)
        writer.writeheader()

        for (factor, query, variant), rows in sorted(
            grouped.items()
        ):
            executions = sorted(
                r["execution_ms"] for r in rows
            )
            planning = sorted(
                r["planning_ms"] for r in rows
            )

            writer.writerow({
                "factor": factor,
                "query": query,
                "variant": variant,
                "median_planning_ms": planning[len(planning) // 2],
                "median_execution_ms": executions[len(executions) // 2],
                "min_execution_ms": min(executions),
                "max_execution_ms": max(executions),
            })

    metadata["status"] = "completed"
    metadata["completed_at"] = datetime.now(
        timezone.utc
    ).isoformat()
    metadata["measured_executions"] = len(summary)

    (output_dir / "metadata.json").write_text(
        json.dumps(metadata, indent=2) + "\n"
    )

    print("\n========== BENCHMARK COMPLETE ==========")
    print(f"Measured executions: {len(summary)}")
    print(f"Evidence directory: {output_dir}")
    print("PASS: All reporting benchmarks completed.")

    return 0


if __name__ == "__main__":
    sys.exit(main())
