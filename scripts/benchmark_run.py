"""Execute and validate one instrumented baseline query."""

import argparse
import hashlib
import json
import re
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

from benchmark_results import (
    compare_result,
    reference_path,
    verify_frozen_result,
)


TIMING_PATTERN = re.compile(
    r"^Time:\s+(\d+(?:\.\d+)?)\s+ms"
    r"(?:\s+\([^\r\n]*\))?\s*$",
    re.MULTILINE,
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


def write_metadata(path, metadata):
    path.write_text(
        json.dumps(metadata, indent=2) + "\n",
        encoding="utf-8",
    )


def run_query(query, factor, output_dir, label):

    sql = prepare_sql(query, "timing")

    output_dir = Path(output_dir).resolve()
    output_dir.mkdir(parents=True, exist_ok=False)

    database = DATABASES[factor]

    remote_result = (
        f"/tmp/healthtech_benchmark_{uuid.uuid4().hex}.csv"
    )

    instrumented_sql = (
        "\\set VERBOSITY verbose\n"
        + f"\\o {remote_result}\n"
        + sql
        + "\\o\n"
    )

    (output_dir / "executed.sql").write_text(
        instrumented_sql,
        encoding="utf-8",
    )

    metadata = {
        "query": query,
        "factor": factor,
        "database": database,
        "label": label,
        "git_commit": git_commit(),
        "parameters": dict(QUERIES[query].parameters),
        "started_at": datetime.now(
            timezone.utc
        ).isoformat(),
        "status": "running",
        "statement_timeout_ms": 300000,
        "invocation_timeout_seconds": 360,
    }

    source = (
        ROOT / "sql/baseline" / QUERIES[query].filename
    )

    metadata["sql_sha256"] = hashlib.sha256(
        source.read_bytes()
    ).hexdigest()

    metadata_path = output_dir / "metadata.json"
    write_metadata(metadata_path, metadata)

    try:
        with (
            (output_dir / "stdout.txt").open("wb") as stdout,
            (output_dir / "stderr.txt").open("wb") as stderr,
        ):
            started = time.perf_counter()

            process = docker_exec(
                "psql",
                "-X",
                "-q",
                "--csv",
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

        stdout_text = (
            output_dir / "stdout.txt"
        ).read_text()

        stderr_text = (
            output_dir / "stderr.txt"
        ).read_text()

        metadata["sqlstate_53100"] = (
            "53100" in stderr_text
        )

        if process.returncode != 0:
            raise RuntimeError(
                f"psql failed with exit code "
                f"{process.returncode}; inspect stderr.txt"
            )

        timings = TIMING_PATTERN.findall(stdout_text)

        if len(timings) != 1:
            raise ValueError(
                f"Expected exactly one timing; "
                f"found {len(timings)}"
            )

        metadata["main_select_ms"] = float(timings[0])

        result_path = output_dir / "result.csv"

        with result_path.open("wb") as result_file:
            docker_exec(
                "cat", remote_result,
                stdout=result_file,
                check=True,
                timeout=30,
            )

        metadata["frozen_correctness"] = verify_frozen_result(
            query,
            factor,
            result_path,
            metadata["sql_sha256"],
            database,
            metadata["parameters"],
        )

        if reference_path(query, factor).is_file():
            metadata["correctness"] = compare_result(
                query, factor, result_path
            )
        else:
            metadata["historical_comparison"] = (
                "Reference unavailable; frozen check passed"
            )

        metadata["status"] = "pass"

    except Exception as exc:
        metadata["status"] = "fail"
        metadata["error"] = str(exc)
        raise

    finally:
        metadata["finished_at"] = datetime.now(
            timezone.utc
        ).isoformat()

        write_metadata(metadata_path, metadata)

        try:
            cleanup = docker_exec(
                "rm", "-f", remote_result,
                capture_output=True,
                timeout=30,
            )

            if cleanup.returncode != 0:
                metadata["cleanup_warning"] = (
                    cleanup.stderr.decode(
                        "utf-8", errors="replace"
                    )
                )

        except Exception as cleanup_error:
            metadata["cleanup_warning"] = str(
                cleanup_error
            )

        write_metadata(metadata_path, metadata)

    return metadata


def main():

    parser = argparse.ArgumentParser()

    parser.add_argument(
        "--query", required=True,
        choices=QUERIES,
    )

    parser.add_argument(
        "--factor", required=True,
        type=int,
        choices=DATABASES,
    )

    parser.add_argument(
        "--output-dir",
        required=True,
        type=Path,
    )

    parser.add_argument(
        "--label",
        default="qualification",
    )

    args = parser.parse_args()

    result = run_query(
        args.query,
        args.factor,
        args.output_dir,
        args.label,
    )

    print(json.dumps(result, indent=2))


if __name__ == "__main__":
    main()
