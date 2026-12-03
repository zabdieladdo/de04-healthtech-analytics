"""Restart PostgreSQL safely for restart-cold benchmarking."""

import argparse
import json
import subprocess
import time

from datetime import datetime, timezone
from pathlib import Path


CONTAINER = "healthtech-db"

DATABASES = {
    1: "healthtech_baseline",
    4: "healthtech_default",
    12: "healthtech_stress",
}

EXPECTED_RESOURCES = {
    "NanoCpus": 1000000000,
    "Memory": 1073741824,
    "ShmSize": 67108864,
}

EXPECTED_VOLUME = "healthtech_healthtech_pgdata"


def utc_now():
    return datetime.now(timezone.utc).isoformat()


def run_command(args, timeout=30):
    result = subprocess.run(
        args,
        capture_output=True,
        text=True,
        timeout=timeout,
    )

    if result.returncode != 0:
        raise RuntimeError(
            f"Command failed: {args}\n"
            f"{result.stderr}"
        )

    return result.stdout.strip()


def inspect_container():
    return json.loads(
        run_command(["docker", "inspect", CONTAINER])
    )[0]


def psql(database, sql):
    return run_command([
        "docker", "compose", "exec", "-T",
        "db", "psql",
        "-X", "-qAt",
        "-v", "ON_ERROR_STOP=1",
        "-U", "healthtech",
        "-d", database,
        "-c", sql,
    ])


def snapshot():
    info = inspect_container()

    mounts = [
        mount for mount in info["Mounts"]
        if mount["Destination"] ==
        "/var/lib/postgresql/data"
    ]

    if len(mounts) != 1:
        raise RuntimeError(
            "Expected exactly one PostgreSQL data mount"
        )

    mount = mounts[0]

    return {
        "container_id": info["Id"],
        "started_at": info["State"]["StartedAt"],
        "status": info["State"]["Status"],
        "health": info["State"]["Health"]["Status"],
        "volume": mount.get("Name"),
        "mount_type": mount["Type"],
        "mount_rw": mount["RW"],
        "resources": {
            key: info["HostConfig"][key]
            for key in EXPECTED_RESOURCES
        },
    }


def verify_configuration(state):
    if state["resources"] != EXPECTED_RESOURCES:
        raise RuntimeError("Resource configuration changed")

    if state["volume"] != EXPECTED_VOLUME:
        raise RuntimeError("Unexpected PostgreSQL volume")

    if state["mount_type"] != "volume":
        raise RuntimeError("Expected named Docker volume")

    if not state["mount_rw"]:
        raise RuntimeError("Data volume is not writable")

    if state["status"] != "running":
        raise RuntimeError("Container is not running")

    if state["health"] != "healthy":
        raise RuntimeError("Container is not healthy")


def verify_isolation(database):
    active = int(psql(database, """
        SELECT COUNT(*)
        FROM pg_stat_activity
        WHERE pid <> pg_backend_pid()
          AND (
              state = 'active'
              OR state LIKE 'idle in transaction%'
              OR backend_type = 'autovacuum worker'
          );
    """))

    if active != 0:
        raise RuntimeError(
            f"Competing database workloads: {active}"
        )

    return active


def wait_until_healthy(timeout=120):
    deadline = time.monotonic() + timeout

    while time.monotonic() < deadline:
        info = inspect_container()
        state = info["State"]

        if (
            state["Status"] == "running"
            and state["Health"]["Status"] == "healthy"
        ):
            return

        time.sleep(1)

    raise TimeoutError(
        "Container did not become healthy within 120 seconds"
    )


def restart_database(factor, output_dir):
    database = DATABASES[factor]

    output_dir.mkdir(parents=True, exist_ok=False)

    evidence = {
        "factor": factor,
        "database": database,
        "started_utc": utc_now(),
        "status": "started",
    }

    started = time.perf_counter()

    try:
        before = snapshot()
        evidence["before"] = before

        verify_configuration(before)

        evidence["active_before"] = verify_isolation(
            database
        )

        before_pg = psql(
            database,
            "SELECT pg_postmaster_start_time();"
        )

        evidence["postgres_start_before"] = before_pg

        run_command(
            ["docker", "compose", "restart", "db"],
            timeout=90,
        )

        wait_until_healthy()

        after = snapshot()
        evidence["after"] = after

        verify_configuration(after)

        if before["container_id"] != after["container_id"]:
            raise RuntimeError("Container identity changed")

        if before["volume"] != after["volume"]:
            raise RuntimeError("Volume identity changed")

        if before["started_at"] == after["started_at"]:
            raise RuntimeError("Container did not restart")

        evidence["readiness"] = run_command([
            "docker", "compose", "exec", "-T",
            "db", "pg_isready",
            "-U", "healthtech",
            "-d", database,
        ])

        after_pg = psql(
            database,
            "SELECT pg_postmaster_start_time();"
        )

        evidence["postgres_start_after"] = after_pg

        if before_pg == after_pg:
            raise RuntimeError("PostgreSQL did not restart")

        evidence["active_after"] = verify_isolation(
            database
        )

        evidence["status"] = "pass"

        print(f"PASS: restart verified for factor {factor}")
        print(f"Container ID: {after['container_id'][:12]}")
        print(f"Volume: {after['volume']}")
        print(f"PostgreSQL before: {before_pg}")
        print(f"PostgreSQL after:  {after_pg}")
        print("Resource configuration unchanged")
        print("Competing active workloads: 0")

        return evidence

    except Exception as exc:
        evidence["status"] = "fail"
        evidence["error"] = str(exc)
        raise

    finally:
        evidence["finished_utc"] = utc_now()
        evidence["elapsed_seconds"] = round(
            time.perf_counter() - started, 3
        )

        (output_dir / "restart.json").write_text(
            json.dumps(evidence, indent=2) + "\n"
        )

        print(
            f"Restart duration: "
            f"{evidence['elapsed_seconds']:.3f} seconds"
        )

        print(f"Evidence: {output_dir / 'restart.json'}")


def main():
    parser = argparse.ArgumentParser(
        description=__doc__
    )

    parser.add_argument(
        "--factor",
        type=int,
        choices=DATABASES,
        required=True,
    )

    parser.add_argument(
        "--output-dir",
        type=Path,
        required=True,
    )

    args = parser.parse_args()

    restart_database(args.factor, args.output_dir)


if __name__ == "__main__":
    main()
