"""Check the health of all reporting databases."""

import json
import subprocess
import sys

DATABASES = {
    "1x": "healthtech_reporting_1x",
    "4x": "healthtech_reporting_4x",
    "12x": "healthtech_reporting_12x",
}

SQL = """
SELECT row_to_json(h)::text
FROM reporting.v_reporting_health h;
"""


def check_database(label, database):
    result = subprocess.run(
        [
            "docker", "compose", "exec", "-T", "db",
            "psql", "-X", "-qAt",
            "-v", "ON_ERROR_STOP=1",
            "-U", "healthtech",
            "-d", database,
            "-c", SQL,
        ],
        capture_output=True,
        text=True,
        timeout=30,
    )

    if result.returncode != 0:
        print(f"FAIL: {database}: database check failed")
        print(result.stderr.strip())
        return False

    data = json.loads(result.stdout.strip())
    status = data["health_status"]

    print(f"\n========== {label} ==========")
    print(f"Database: {database}")
    print(f"Health: {status}")
    print(f"Refresh: {data['refresh_status']}")
    print(f"Run ID: {data['refresh_run_id']}")
    print(f"Duration: {data['duration_minutes']} minutes")
    print(f"Hours since refresh: {data['hours_since_refresh']}")
    print(f"Reconciliation: {data['reconciliation_passed']}")
    print(f"Retained exceptions: {data['retained_count']}")
    print(f"Collapsed exceptions: {data['collapsed_count']}")
    print(f"Excluded exceptions: {data['excluded_count']}")

    return status == "PASS"


def main():
    print("========== REPORTING HEALTH CHECK ==========")

    results = {}

    for label, database in DATABASES.items():
        try:
            results[label] = check_database(label, database)
        except (
            subprocess.SubprocessError,
            json.JSONDecodeError,
            KeyError,
            TypeError,
        ) as error:
            print(f"FAIL: {database}: {error}")
            results[label] = False

    print("\n========== FINAL HEALTH SUMMARY ==========")

    for label, passed in results.items():
        print(f"{label}: {'PASS' if passed else 'FAIL'}")

    if all(results.values()):
        print("\nALL REPORTING DATABASES HEALTHY.")
        return 0

    print("\nREPORTING HEALTH CHECK FAILED OR NEEDS ATTENTION.")
    return 1


if __name__ == "__main__":
    sys.exit(main())
