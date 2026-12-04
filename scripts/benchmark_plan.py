"""Capture isolated PostgreSQL execution plans."""

import argparse
import hashlib
import json
import subprocess
import time
import uuid

from datetime import datetime, timezone
from pathlib import Path

from benchmark_sql import (
    ROOT,
    QUERIES,
    DATABASES,
    prepare_sql,
    parameter_args,
)


def docker_exec(*args, **kwargs):
    return subprocess.run(
        [
            "docker", "compose", "exec", "-T",
            "-e", "PGOPTIONS=-c statement_timeout=300000",
            "db", *args,
        ],
        cwd=ROOT,
        **kwargs,
    )


def git_commit():
    return subprocess.check_output(
        ["git", "rev-parse", "HEAD"],
        cwd=ROOT,
        text=True,
    ).strip()


def postgres_settings(database):
    sql = """
    SELECT json_build_object(
        'server_version', current_setting('server_version'),
        'max_parallel_workers',
            current_setting('max_parallel_workers'),
        'max_parallel_workers_per_gather',
            current_setting('max_parallel_workers_per_gather'),
        'shared_buffers', current_setting('shared_buffers'),
        'effective_cache_size',
            current_setting('effective_cache_size'),
        'work_mem', current_setting('work_mem'),
        'jit', current_setting('jit'),
        'jit_above_cost', current_setting('jit_above_cost'),
        'statement_timeout',
            current_setting('statement_timeout'),
        'shared_preload_libraries',
            current_setting('shared_preload_libraries')
    )::text;
    """

    result = docker_exec(
        "psql", "-X", "-qAt",
        "-v", "ON_ERROR_STOP=1",
        "-U", "healthtech",
        "-d", database,
        "-c", sql,
        capture_output=True,
        timeout=30,
        check=True,
    )

    return json.loads(result.stdout.decode().strip())


def capture_plan(query, factor, output_dir):

    if query not in QUERIES:
        raise ValueError(f"Unknown query: {query}")

    if factor not in DATABASES:
        raise ValueError(f"Unknown factor: {factor}")

    output_dir = Path(output_dir).resolve()
    output_dir.mkdir(parents=True, exist_ok=False)

    database = DATABASES[factor]

    remote_plan = (
        f"/tmp/healthtech_plan_{uuid.uuid4().hex}.json"
    )

    sql = prepare_sql(query, "plan")

    instrumented_sql = (
        "\\set VERBOSITY verbose\n"
        + f"\\o {remote_plan}\n"
        + sql
        + "\\o\n"
    )

    (output_dir / "executed.sql").write_text(
        instrumented_sql,
        encoding="utf-8",
    )

    source = (
        ROOT / "sql/baseline" / QUERIES[query].filename
    )

    metadata = {
        "query": query,
        "factor": factor,
        "database": database,
        "git_commit": git_commit(),
        "parameters": dict(QUERIES[query].parameters),
        "sql_sha256": hashlib.sha256(
            source.read_bytes()
        ).hexdigest(),
        "started_at": datetime.now(
            timezone.utc
        ).isoformat(),
        "statement_timeout_ms": 300000,
        "status": "running",
    }

    metadata_path = output_dir / "metadata.json"

    def save():
        metadata_path.write_text(
            json.dumps(metadata, indent=2) + "\n",
            encoding="utf-8",
        )

    try:
        metadata["postgres_settings"] = (
            postgres_settings(database)
        )

        with (
            (output_dir / "stdout.txt").open("wb") as stdout,
            (output_dir / "stderr.txt").open("wb") as stderr,
        ):
            started = time.perf_counter()

            process = docker_exec(
                "psql",
                "-X", "-q", "-A", "-t",
                "-v", "ON_ERROR_STOP=1",
                "-U", "healthtech",
                "-d", database,
                *parameter_args(query),
                input=instrumented_sql.encode("utf-8"),
                stdout=stdout,
                stderr=stderr,
                timeout=360,
            )

            metadata["script_wall_ms"] = round(
                (time.perf_counter() - started) * 1000,
                3,
            )

        metadata["psql_exit_code"] = process.returncode

        stderr_text = (
            output_dir / "stderr.txt"
        ).read_text(errors="replace")

        metadata["sqlstate_53100"] = (
            "53100" in stderr_text
        )

        if process.returncode != 0:
            raise RuntimeError(
                f"Plan execution failed: {process.returncode}"
            )

        plan_path = output_dir / "plan.json"

        with plan_path.open("wb") as plan_file:
            docker_exec(
                "cat", remote_plan,
                stdout=plan_file,
                timeout=30,
                check=True,
            )

        plan = json.loads(
            plan_path.read_text(encoding="utf-8")
        )

        if not isinstance(plan, list) or not plan:
            raise ValueError("Unexpected JSON plan structure")

        root_plan = plan[0]["Plan"]

        metadata["plan"] = {
            "root_node_type": root_plan["Node Type"],
            "total_cost": root_plan.get("Total Cost"),
            "plan_rows_estimate": root_plan.get("Plan Rows"),
            "actual_rows": root_plan.get("Actual Rows"),
            "planning_time_ms": plan[0].get("Planning Time"),
            "execution_time_ms": plan[0].get("Execution Time"),
            "jit_present": "JIT" in plan[0],
            "json_sha256": hashlib.sha256(
                plan_path.read_bytes()
            ).hexdigest(),
        }

        metadata["status"] = "pass"

    except Exception as exc:
        metadata["status"] = "fail"
        metadata["error"] = str(exc)
        raise

    finally:
        metadata["finished_at"] = datetime.now(
            timezone.utc
        ).isoformat()

        save()

        try:
            cleanup = docker_exec(
                "rm", "-f", remote_plan,
                capture_output=True,
                timeout=30,
            )

            if cleanup.returncode != 0:
                metadata["cleanup_warning"] = (
                    cleanup.stderr.decode(
                        "utf-8", errors="replace"
                    )
                )

        except Exception as exc:
            metadata["cleanup_warning"] = str(exc)

        save()

    return metadata


def main():
    parser = argparse.ArgumentParser()

    parser.add_argument(
        "--query",
        required=True,
        choices=QUERIES,
    )

    parser.add_argument(
        "--factor",
        required=True,
        type=int,
        choices=DATABASES,
    )

    parser.add_argument(
        "--output-dir",
        required=True,
        type=Path,
    )

    args = parser.parse_args()

    result = capture_plan(
        args.query,
        args.factor,
        args.output_dir,
    )

    print(json.dumps(result, indent=2))


if __name__ == "__main__":
    main()
