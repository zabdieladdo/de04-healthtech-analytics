"""Test benchmark result acceptance and rejection."""

import csv
import sys
import tempfile
import unittest

from decimal import Decimal
from pathlib import Path

sys.path.insert(
    0, str(Path(__file__).resolve().parents[1])
)

from scripts.benchmark_results import (
    reference_path,
    read_result,
    order_key,
    compare_result,
    canonical_hash,
)


class BenchmarkResultTests(unittest.TestCase):

    def setUp(self):
        self.directory = tempfile.TemporaryDirectory()
        self.addCleanup(self.directory.cleanup)

        self.target = (
            Path(self.directory.name) / "result.csv"
        )

    def load(self, query):
        source = reference_path(query, 1)

        columns, normalized = read_result(source)

        with source.open(newline="") as f:
            rows = list(csv.DictReader(f))

        indices = sorted(
            range(len(rows)),
            key=lambda i: order_key(
                query, normalized[i]
            ),
        )

        return columns, [rows[i] for i in indices]

    def write(self, columns, rows):
        with self.target.open("w", newline="") as f:
            writer = csv.DictWriter(
                f, fieldnames=columns
            )
            writer.writeheader()
            writer.writerows(rows)

    def test_m01_incorrect_count(self):
        columns, rows = self.load("q01")

        rows[0]["encounter_count"] = str(
            int(rows[0]["encounter_count"]) + 1
        )

        self.write(columns, rows)

        with self.assertRaisesRegex(
            ValueError, "Value mismatch"
        ):
            compare_result("q01", 1, self.target)

    def test_m02_incorrect_order(self):
        columns, rows = self.load("q02")

        rows[0], rows[1] = rows[1], rows[0]

        self.write(columns, rows)

        with self.assertRaisesRegex(
            ValueError, "ordering mismatch"
        ):
            compare_result("q02", 1, self.target)

    def test_m03_duplicate_key(self):
        columns, rows = self.load("q01")

        rows[1] = rows[0].copy()

        self.write(columns, rows)

        with self.assertRaisesRegex(
            ValueError, "Duplicate reporting key"
        ):
            compare_result("q01", 1, self.target)

    def test_m04_missing_row(self):
        columns, rows = self.load("q01")

        self.write(columns, rows[:-1])

        with self.assertRaisesRegex(
            ValueError, "row-count mismatch"
        ):
            compare_result("q01", 1, self.target)

    def test_m05_financial_cent_difference(self):
        columns, rows = self.load("q04")

        rows[0]["total_charged"] = str(
            Decimal(rows[0]["total_charged"])
            + Decimal("0.01")
        )

        self.write(columns, rows)

        with self.assertRaisesRegex(
            ValueError, "Value mismatch"
        ):
            compare_result("q04", 1, self.target)

    def test_m06_missing_column(self):
        columns, rows = self.load("q01")

        columns.remove("encounter_count")

        for row in rows:
            del row["encounter_count"]

        self.write(columns, rows)

        with self.assertRaisesRegex(
            ValueError, "column mismatch"
        ):
            compare_result("q01", 1, self.target)

    def test_m07_nonfinite_financial_value(self):
        columns, rows = self.load("q04")

        rows[0]["total_paid"] = "NaN"

        self.write(columns, rows)

        with self.assertRaisesRegex(
            ValueError, "Non-finite decimal"
        ):
            compare_result("q04", 1, self.target)

    def test_m08_confidence_interval_change(self):
        columns, rows = self.load("q03")

        column = "headline_ci_lower_pct"

        rows[0][column] = str(
            Decimal(rows[0][column])
            + Decimal("0.0001")
        )

        self.write(columns, rows)

        with self.assertRaisesRegex(
            ValueError, "Value mismatch"
        ):
            compare_result("q03", 1, self.target)

    def test_m09_equivalent_decimal_format(self):
        columns, rows = self.load("q04")

        self.write(columns, rows)

        original = compare_result(
            "q04", 1, self.target
        )

        rows[0]["total_charged"] += "00"

        self.write(columns, rows)

        changed = compare_result(
            "q04", 1, self.target
        )

        self.assertEqual(
            original["ordered_sha256"],
            changed["ordered_sha256"],
        )

        self.assertNotEqual(
            original["raw_sha256"],
            changed["raw_sha256"],
        )

    def test_m10_ordered_and_sorted_hashes(self):
        columns, rows = read_result(
            reference_path("q02", 1)
        )

        reordered = list(reversed(rows))

        self.assertNotEqual(
            canonical_hash(columns, rows),
            canonical_hash(columns, reordered),
        )

        self.assertEqual(
            canonical_hash(
                columns, rows, sort_rows=True
            ),
            canonical_hash(
                columns, reordered, sort_rows=True
            ),
        )


if __name__ == "__main__":
    unittest.main(verbosity=2)
