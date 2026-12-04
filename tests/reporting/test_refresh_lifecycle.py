
"""Integration tests for the reporting refresh lifecycle."""

import sys
import unittest

from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

from scripts.refresh_reporting import PsqlSession


DATABASE = "healthtech_reporting_test"
OBSERVATION_CUTOFF = "2026-08-31"


class TestRefreshLifecycle(unittest.TestCase):

    @classmethod
    def setUpClass(cls):
        cls.session = PsqlSession(DATABASE)

        result = cls.session.execute_checked(
            "SELECT current_database();"
        )

        if result[-1].strip() != DATABASE:
            raise RuntimeError("Wrong integration-test database.")

    @classmethod
    def tearDownClass(cls):
        cls.session.close()

    def create_pending(self):
        return self.session.register_pending(
            OBSERVATION_CUTOFF
        )

    def finish_attempt(self, run_id, status="abandoned"):
        result = self.session.execute_checked(f"""
            UPDATE reporting.refresh_run
            SET
                status = '{status}',
                completed_at = clock_timestamp(),
                error_message = 'Integration test completed.'
            WHERE refresh_run_id = {int(run_id)}
              AND status IN ('pending', 'running')
            RETURNING refresh_run_id;
        """)

        self.assertTrue(
            any(line.strip() == str(run_id) for line in result)
        )

    def test_01_pending_registration(self):
        """T1 commits a new pending attempt."""

        run_id = self.create_pending()

        try:
            result = self.session.execute_checked(f"""
                SELECT status, observation_cutoff
                FROM reporting.refresh_run
                WHERE refresh_run_id = {run_id};
            """)

            self.assertTrue(result)

            fields = result[-1].split("|")

            self.assertEqual(fields[0].strip(), "pending")
            self.assertEqual(fields[1].strip(), OBSERVATION_CUTOFF)

        finally:
            self.finish_attempt(run_id)

    def test_02_concurrent_lock_rejection(self):
        """A competing refresh is recorded as skipped_locked."""

        first = PsqlSession(DATABASE)
        second = PsqlSession(DATABASE)

        first_id = None
        second_id = None
        acquired = False

        try:
            first_id = first.register_pending(
                OBSERVATION_CUTOFF
            )

            acquired = first.acquire_lock()
            self.assertTrue(acquired)

            second_id = second.register_pending(
                OBSERVATION_CUTOFF
            )

            self.assertFalse(second.acquire_lock())

            second.mark_skipped_locked(second_id)

            result = second.execute_checked(f"""
                SELECT status
                FROM reporting.refresh_run
                WHERE refresh_run_id = {second_id};
            """)

            self.assertIn("skipped_locked", result)

        finally:
            if acquired:
                first.release_lock()

            if first_id is not None:
                self.finish_attempt(first_id)

            first.close()
            second.close()

    def test_03_running_transition(self):
        """T2 transitions pending to running after lock acquisition."""

        run_id = self.create_pending()
        acquired = False

        try:
            acquired = self.session.acquire_lock()
            self.assertTrue(acquired)

            self.session.mark_running(run_id)

            result = self.session.execute_checked(f"""
                SELECT status
                FROM reporting.refresh_run
                WHERE refresh_run_id = {run_id};
            """)

            self.assertIn("running", result)

        finally:
            if acquired:
                self.session.release_lock()

            self.finish_attempt(run_id)

    def test_04_stale_run_recovery(self):
        """A subsequent lock holder abandons a stale running attempt."""

        first = PsqlSession(DATABASE)
        second = PsqlSession(DATABASE)

        first_id = None
        second_id = None
        second_locked = False

        try:
            first_id = first.register_pending(
                OBSERVATION_CUTOFF
            )

            self.assertTrue(first.acquire_lock())

            first.mark_running(first_id)

            # Simulate an interrupted process.
            # Closing its session releases its advisory lock.
            first.close()

            second_locked = second.acquire_lock()
            self.assertTrue(second_locked)

            second_id = second.register_pending(
                OBSERVATION_CUTOFF
            )

            second.mark_running(second_id)

            result = second.execute_checked(f"""
                SELECT refresh_run_id, status
                FROM reporting.refresh_run
                WHERE refresh_run_id IN (
                    {first_id},
                    {second_id}
                )
                ORDER BY refresh_run_id;
            """)

            rows = [
                line.split("|")
                for line in result
            ]

            statuses = {
                int(row[0].strip()): row[1].strip()
                for row in rows
            }

            self.assertEqual(
                statuses[first_id],
                "abandoned"
            )

            self.assertEqual(
                statuses[second_id],
                "running"
            )

        finally:
            if second_locked:
                second.release_lock()

            if second_id is not None:
                self.finish_attempt(second_id)

            first.close()
            second.close()

    def test_05_unique_running_guard(self):
        """The partial unique index prevents two running attempts."""

        first_id = self.create_pending()
        second_id = self.create_pending()

        try:
            self.session.execute_checked(f"""
                UPDATE reporting.refresh_run
                SET status = 'running'
                WHERE refresh_run_id = {first_id};
            """)

            with self.assertRaises(RuntimeError):
                self.session.execute_checked(f"""
                    BEGIN;

                    UPDATE reporting.refresh_run
                    SET status = 'running'
                    WHERE refresh_run_id = {second_id};

                    COMMIT;
                """)

            self.session.execute_checked("ROLLBACK;")

        finally:
            self.finish_attempt(first_id)
            self.finish_attempt(second_id)

    def test_06_pending_survives_separate_rollback(self):
        """T1 remains committed when a later transaction rolls back."""

        run_id = self.create_pending()

        try:
            self.session.execute("""
                BEGIN;

                CREATE TEMP TABLE refresh_rollback_probe (
                    value INTEGER
                );

                INSERT INTO refresh_rollback_probe VALUES (1);

                ROLLBACK;
            """)

            result = self.session.execute_checked(f"""
                SELECT status
                FROM reporting.refresh_run
                WHERE refresh_run_id = {run_id};
            """)

            self.assertIn("pending", result)

        finally:
            self.finish_attempt(run_id)


if __name__ == "__main__":
    unittest.main(verbosity=2)
