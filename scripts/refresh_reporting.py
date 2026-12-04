
"""Driver-managed atomic HealthTech reporting refresh.

T1: Register pending attempt and commit.
T2: Acquire advisory lock, abandon stale runs, mark running.
T3: Clear dependent reporting data and rebuild all reporting
    relations atomically.
T4: On failure, roll back T3 and record failure separately.

A persistent PostgreSQL session keeps the advisory lock alive
across transaction boundaries.
"""

import argparse
import subprocess
import sys
import uuid

from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]

DEFAULT_DATABASE = "healthtech"

LOCK_NAMESPACE = 84031
LOCK_KEY = 1


REFRESH_FILES = [
    ROOT / "sql/reporting/refresh/001_capture_provider_snapshots.sql",
    ROOT / "sql/reporting/refresh/002_build_provider_evidence.sql",
    ROOT / "sql/reporting/refresh/003_build_provider_versions.sql",
    ROOT / "sql/reporting/refresh/004_reconcile_provider_history.sql",
    ROOT / "sql/reporting/refresh/005_load_fact_encounter.sql",
    ROOT / "sql/reporting/refresh/006_load_fact_billing.sql",
    ROOT / "sql/reporting/refresh/007_load_bridge_diagnosis.sql",
    ROOT / "sql/reporting/refresh/008_load_bridge_procedure.sql",
    ROOT / "sql/reporting/refresh/009_reconcile_facts_and_bridges.sql",
]


# Foreign-key-safe deletion order.
# These operations are part of T3 and therefore roll back together.
CLEAR_DEPENDENT_REPORTING_DATA = """
    DELETE FROM reporting.bridge_encounter_diagnosis;

    DELETE FROM reporting.bridge_encounter_procedure;

    DELETE FROM reporting.fact_billing;

    DELETE FROM reporting.fact_encounter;
"""


class PsqlSession:
    """Persistent psql session for advisory locking and transactions."""

    def __init__(self, database):
        self.process = subprocess.Popen(
            [
                "docker", "compose", "exec", "-T",
                "db", "psql",
                "-X", "-qAt",
                "-v", "ON_ERROR_STOP=0",
                "-U", "healthtech",
                "-d", database,
            ],
            cwd=ROOT,
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            text=True,
            bufsize=1,
        )

    def execute(self, sql):
        """Execute SQL and wait for a unique completion marker."""

        if self.process.poll() is not None:
            raise RuntimeError(
                "PostgreSQL session has terminated."
            )

        marker = "REFRESH_DONE_" + uuid.uuid4().hex

        self.process.stdin.write(
            sql + ("" if sql.endswith("\n") else "\n")
        )

        self.process.stdin.write(
            f"\\echo {marker}\n"
        )

        self.process.stdin.flush()

        lines = []

        while True:
            line = self.process.stdout.readline()

            if line == "":
                raise RuntimeError(
                    "PostgreSQL session ended unexpectedly:\n"
                    + "\n".join(lines)
                )

            line = line.rstrip("\r\n")

            if line == marker:
                return lines

            lines.append(line)

    @staticmethod
    def has_error(lines):
        return any(
            line.startswith(("ERROR:", "FATAL:"))
            for line in lines
        )

    def checked(self, sql):
        """Execute SQL and raise if PostgreSQL reports an error."""

        lines = self.execute(sql)

        if self.has_error(lines):
            raise RuntimeError("\n".join(lines))

        return lines

    def execute_checked(self, sql):
        """Compatibility method used by lifecycle tests."""
        return self.checked(sql)

    def acquire_lock(self):
        output = self.checked(
            f"""
            SELECT pg_try_advisory_lock(
                {LOCK_NAMESPACE},
                {LOCK_KEY}
            );
            """
        )

        return bool(output) and output[-1].strip() == "t"

    def release_lock(self):
        output = self.checked(
            f"""
            SELECT pg_advisory_unlock(
                {LOCK_NAMESPACE},
                {LOCK_KEY}
            );
            """
        )

        return bool(output) and output[-1].strip() == "t"

    def lock(self):
        return self.acquire_lock()

    def unlock(self):
        return self.release_lock()

    def close(self):
        """Close session and release remaining session-level locks."""

        if self.process.poll() is None:
            try:
                self.process.stdin.close()
            except (BrokenPipeError, OSError):
                pass

            try:
                self.process.wait(timeout=15)
            except subprocess.TimeoutExpired:
                self.process.terminate()

                try:
                    self.process.wait(timeout=5)
                except subprocess.TimeoutExpired:
                    self.process.kill()
                    self.process.wait()

        if self.process.stdout and not self.process.stdout.closed:
            self.process.stdout.close()

    def __enter__(self):
        return self

    def __exit__(self, *_):
        self.close()
        return False

    def register_pending(self, cutoff):
        """T1: Register and commit a pending attempt."""

        output = self.checked(
            f"""
            INSERT INTO reporting.refresh_run (
                started_at,
                observation_cutoff,
                status
            )
            VALUES (
                clock_timestamp(),
                DATE '{cutoff}',
                'pending'
            )
            RETURNING refresh_run_id;
            """
        )

        ids = [
            line.strip()
            for line in output
            if line.strip().isdigit()
        ]

        if len(ids) != 1:
            raise RuntimeError(
                "Could not read refresh_run_id:\n"
                + "\n".join(output)
            )

        return int(ids[0])

    def set_skipped(self, run_id):
        """Record a refresh rejected by the advisory lock."""

        self.checked(
            f"""
            UPDATE reporting.refresh_run
            SET
                status = 'skipped_locked',
                completed_at = clock_timestamp(),
                error_message =
                    'Another refresh holds the advisory lock.'
            WHERE refresh_run_id = {run_id}
              AND status = 'pending';
            """
        )

    def set_running(self, run_id):
        """T2: Abandon stale runs and mark this attempt running."""

        output = self.checked(
            f"""
            BEGIN;

            UPDATE reporting.refresh_run
            SET
                status = 'abandoned',
                completed_at = clock_timestamp(),
                error_message =
                    'Abandoned after a subsequent refresh acquired the advisory lock.'
            WHERE status = 'running'
              AND refresh_run_id <> {run_id};

            UPDATE reporting.refresh_run
            SET
                status = 'running',
                error_message = NULL
            WHERE refresh_run_id = {run_id}
              AND status = 'pending'
            RETURNING refresh_run_id;

            COMMIT;
            """
        )

        if str(run_id) not in [
            line.strip() for line in output
        ]:
            self.execute("ROLLBACK;")

            raise RuntimeError(
                "Could not transition pending attempt to running."
            )

    def mark_running(self, run_id):
        return self.set_running(run_id)

    def mark_skipped_locked(self, run_id):
        return self.set_skipped(run_id)

    def record_failure(self, run_id, message):
        """T4: Record failure after the T3 rollback."""

        safe_message = message.replace("'", "''")[:4000]

        self.checked(
            f"""
            BEGIN;

            UPDATE reporting.refresh_run
            SET
                status = 'failed',
                completed_at = clock_timestamp(),
                reconciliation_passed = FALSE,
                error_message = '{safe_message}'
            WHERE refresh_run_id = {run_id}
              AND status = 'running';

            COMMIT;
            """
        )


def check_connection(database):
    """Check persistent database connectivity."""

    with PsqlSession(database) as db:
        output = db.checked(
            """
            SELECT
                current_database(),
                current_user,
                version();
            """
        )

        print("=== REPORTING DATABASE CONNECTION ===")
        print("\n".join(output))
        print("PASS: Persistent PostgreSQL session established.")


def check_lock(database):
    """Verify concurrent refresh advisory locking."""

    with PsqlSession(database) as first:
        with PsqlSession(database) as second:

            if not first.acquire_lock():
                raise RuntimeError(
                    "First session could not acquire advisory lock."
                )

            try:
                second_first = second.acquire_lock()

                first_released = first.release_lock()

                second_retry = second.acquire_lock()

                if second_retry:
                    second.release_lock()

                if (
                    second_first
                    or not first_released
                    or not second_retry
                ):
                    raise RuntimeError(
                        "Advisory lock test failed."
                    )

                print("PASS: Advisory locking works correctly.")

            finally:
                first.close()


def build_source_counts(run_id):
    """Capture source row counts for the refresh audit."""

    return f"""
        UPDATE reporting.refresh_run
        SET source_counts = jsonb_build_object(
            'providers',
            (SELECT COUNT(*) FROM clinical.providers),

            'encounters',
            (SELECT COUNT(*) FROM clinical.encounters),

            'billing',
            (SELECT COUNT(*) FROM clinical.billing),

            'diagnoses',
            (SELECT COUNT(*) FROM clinical.diagnoses),

            'procedures',
            (SELECT COUNT(*) FROM clinical.procedures)
        )
        WHERE refresh_run_id = {run_id};
    """


def build_final_audit(run_id):
    """Record loaded counts and successful reconciliation."""

    return f"""
        UPDATE reporting.refresh_run
        SET
            loaded_counts = jsonb_build_object(

                'snapshots',
                (
                    SELECT COUNT(*)
                    FROM reporting.provider_assignment_snapshot
                    WHERE refresh_run_id = {run_id}
                ),

                'evidence',
                (
                    SELECT COUNT(*)
                    FROM reporting.provider_department_evidence
                ),

                'provider_versions',
                (
                    SELECT COUNT(*)
                    FROM reporting.dim_provider
                ),

                'encounters',
                (
                    SELECT COUNT(*)
                    FROM reporting.fact_encounter
                ),

                'billing',
                (
                    SELECT COUNT(*)
                    FROM reporting.fact_billing
                ),

                'diagnosis_pairs',
                (
                    SELECT COUNT(*)
                    FROM reporting.bridge_encounter_diagnosis
                ),

                'procedure_pairs',
                (
                    SELECT COUNT(*)
                    FROM reporting.bridge_encounter_procedure
                )
            ),

            exception_counts = jsonb_build_object(

                'providers_without_evidence',
                GREATEST(
                    0,
                    (
                        SELECT COUNT(*)
                        FROM clinical.providers
                    )
                    -
                    (
                        SELECT COUNT(DISTINCT provider_id)
                        FROM reporting.provider_department_evidence
                    )
                ),

                'excluded_billing',
                (
                    SELECT COUNT(*)
                    FROM reporting.data_quality_exception
                    WHERE source_table = 'billing'
                      AND disposition = 'excluded'
                ),

                'excluded_procedures',
                (
                    SELECT COUNT(*)
                    FROM reporting.data_quality_exception
                    WHERE source_table = 'procedures'
                      AND disposition = 'excluded'
                )
            ),

            reconciliation_passed = TRUE,
            status = 'succeeded',
            completed_at = clock_timestamp(),
            error_message = NULL

        WHERE refresh_run_id = {run_id}
          AND status = 'running';
    """


def run_refresh(database):
    """Execute the complete atomic reporting refresh."""

    with PsqlSession(database) as db:

        cutoff_output = db.checked(
            """
            SELECT COALESCE(
                MAX(admission_date),
                CURRENT_DATE
            )::DATE
            FROM clinical.encounters;
            """
        )

        cutoff = cutoff_output[-1].strip()

        # T1: Register pending attempt.
        run_id = db.register_pending(cutoff)

        print(
            f"Registered pending refresh {run_id}; "
            f"cutoff={cutoff}"
        )

        # Acquire session-level advisory lock.
        if not db.acquire_lock():
            db.set_skipped(run_id)

            print(
                f"Refresh {run_id} recorded as skipped_locked."
            )

            return 2

        try:
            # T2: Mark running and recover stale attempts.
            db.set_running(run_id)

            print(
                "T2 complete: running state committed; "
                "stale runs abandoned."
            )

            # Validate all nine SQL files before starting T3.
            for path in REFRESH_FILES:
                if not path.is_file():
                    raise RuntimeError(
                        f"Missing refresh SQL: {path}"
                    )

            # T3: One atomic transaction.
            chunks = [
                "BEGIN;",

                f"SET LOCAL app.refresh_run_id = '{run_id}';",

                build_source_counts(run_id),

                # IMPORTANT:
                # Clear child tables before rebuilding provider history.
                CLEAR_DEPENDENT_REPORTING_DATA,
            ]

            print(
                "T3: Existing dependent reporting data cleared "
                "in foreign-key-safe order."
            )

            for path in REFRESH_FILES:
                print(f"Loading: {path.name}")

                chunks.append(
                    path.read_text(encoding="utf-8")
                )

            # Record successful outcome in the same transaction.
            chunks.append(
                build_final_audit(run_id)
            )

            chunks.append("COMMIT;")

            output = db.checked("\n".join(chunks))

            meaningful_output = [
                line for line in output
                if line.strip()
            ]

            if meaningful_output:
                print("\n".join(meaningful_output))

            print(
                f"PASS: Refresh {run_id} committed successfully."
            )

        except Exception as exc:
            # T4: Roll back all reporting changes.
            try:
                db.execute("ROLLBACK;")
            except Exception:
                pass

            # Audit failure separately.
            db.record_failure(run_id, str(exc))

            raise RuntimeError(
                f"Refresh {run_id} failed and was audited: {exc}"
            ) from exc

        finally:
            # Always release the session-level advisory lock.
            if not db.release_lock():
                raise RuntimeError(
                    "Could not release reporting advisory lock."
                )

            print("Advisory lock released.")

    return 0


def main():
    parser = argparse.ArgumentParser(
        description="HealthTech reporting refresh driver."
    )

    parser.add_argument(
        "--database",
        default=DEFAULT_DATABASE,
        help="Target PostgreSQL database.",
    )

    modes = parser.add_mutually_exclusive_group(
        required=True
    )

    modes.add_argument(
        "--check",
        action="store_true",
        help="Check persistent database connectivity.",
    )

    modes.add_argument(
        "--check-lock",
        action="store_true",
        help="Test concurrent advisory locking.",
    )

    modes.add_argument(
        "--run",
        action="store_true",
        help="Execute the complete atomic reporting refresh.",
    )

    args = parser.parse_args()

    try:
        if args.check:
            check_connection(args.database)

        elif args.check_lock:
            check_lock(args.database)

        else:
            return run_refresh(args.database)

    except (
        RuntimeError,
        subprocess.SubprocessError,
        OSError,
    ) as exc:
        print(
            f"ERROR: {exc}",
            file=sys.stderr,
        )

        return 1

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
