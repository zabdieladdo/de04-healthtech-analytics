"""Database integration tests for Q04 streaming extraction."""

import unittest

from q04_streaming import stream_rows

DATABASE = "healthtech_baseline"


class ExtractionTests(unittest.TestCase):

    def test_ordered_specialties(self):
        with stream_rows(
            DATABASE,
            """
            COPY (
                SELECT specialty_id
                FROM clinical.specialties
                ORDER BY specialty_id
            ) TO STDOUT WITH (FORMAT csv, HEADER true);
            """
        ) as rows:
            identifiers = [
                int(row["specialty_id"]) for row in rows
            ]

        self.assertEqual(len(identifiers), 12)
        self.assertEqual(
            identifiers, sorted(set(identifiers))
        )

    def test_complete_billing_stream(self):
        count = 0
        previous = None

        with stream_rows(
            DATABASE,
            """
            COPY (
                SELECT billing_id
                FROM clinical.billing
                ORDER BY billing_id
            ) TO STDOUT WITH (FORMAT csv, HEADER true);
            """
        ) as rows:
            for row in rows:
                current = int(row["billing_id"])

                if previous is not None:
                    self.assertGreater(current, previous)

                previous = current
                count += 1

        self.assertEqual(count, 136612)

    def test_database_error_detected(self):
        with self.assertRaises(RuntimeError):
            with stream_rows(
                DATABASE,
                "SELECT 1 / 0;"
            ) as rows:
                for _ in rows:
                    pass

    def test_empty_result(self):
        with stream_rows(
            DATABASE,
            """
            COPY (
                SELECT billing_id
                FROM clinical.billing
                WHERE FALSE
            ) TO STDOUT WITH (FORMAT csv, HEADER true);
            """
        ) as rows:
            self.assertEqual(list(rows), [])

    def test_early_consumer_exit(self):
        with stream_rows(
            DATABASE,
            """
            COPY (
                SELECT generate_series(1, 10000) AS id
            ) TO STDOUT WITH (FORMAT csv, HEADER true);
            """
        ) as rows:
            self.assertEqual(next(rows)["id"], "1")

    def test_consumer_exception(self):
        with self.assertRaisesRegex(
            ValueError, "Synthetic consumer failure"
        ):
            with stream_rows(
                DATABASE,
                """
                COPY (
                    SELECT generate_series(1, 10000) AS id
                ) TO STDOUT WITH (FORMAT csv, HEADER true);
                """
            ) as rows:
                next(rows)
                raise ValueError("Synthetic consumer failure")


if __name__ == "__main__":
    unittest.main()
