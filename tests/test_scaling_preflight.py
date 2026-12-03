"""Regression tests for scaling preflight safeguards."""

import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from scripts.scale_up import (
    PG_INT_MIN,
    PG_INT_MAX,
    choose_stride,
    validate_domain,
    inspect_column,
)


class TestScalingPreflight(unittest.TestCase):

    def inspect_fixture(self, content):
        with tempfile.TemporaryDirectory() as directory:
            source = Path(directory)

            (source / "sample.csv").write_text(
                content,
                encoding="utf-8",
            )

            return inspect_column(
                source,
                "sample",
                "identifier",
            )

    def test_valid_identifier_domain(self):
        self.assertEqual(
            validate_domain(
                700001, 999996, 999997, 12
            ),
            (700001, 11999963),
        )

    def test_stride_selection(self):
        self.assertEqual(
            choose_stride(700001, 999996),
            999997,
        )

    def test_overlapping_stride(self):
        with self.assertRaisesRegex(
            ValueError, "overlapping blocks"
        ):
            validate_domain(100, 200, 100, 2)

    def test_integer_overflow(self):
        with self.assertRaisesRegex(
            OverflowError, "integer maximum"
        ):
            validate_domain(
                PG_INT_MAX - 10,
                PG_INT_MAX,
                11,
                2,
            )

    def test_integer_underflow(self):
        with self.assertRaisesRegex(
            OverflowError, "integer minimum"
        ):
            validate_domain(
                PG_INT_MIN - 1,
                PG_INT_MIN,
                2,
                1,
            )

    def test_zero_factor(self):
        with self.assertRaisesRegex(
            ValueError, "at least 1"
        ):
            validate_domain(100, 200, 201, 0)

    def test_negative_factor(self):
        with self.assertRaisesRegex(
            ValueError, "at least 1"
        ):
            validate_domain(100, 200, 201, -1)

    def test_reversed_range(self):
        with self.assertRaisesRegex(
            ValueError, "Invalid identifier range"
        ):
            validate_domain(200, 100, 201, 2)

    def test_unquoted_null_identifier(self):
        result = self.inspect_fixture(
            "identifier,label\n"
            "100,valid\n"
            ",missing\n"
            "200,valid\n"
        )

        self.assertEqual(result["rows"], 3)
        self.assertEqual(result["nulls"], 1)
        self.assertEqual(result["non_null"], 2)
        self.assertEqual(result["minimum"], 100)
        self.assertEqual(result["maximum"], 200)

    def test_quoted_empty_identifier(self):
        with self.assertRaisesRegex(
            ValueError, "Invalid identifier"
        ):
            self.inspect_fixture(
                'identifier,label\n'
                '"",invalid\n'
            )

    def test_non_numeric_identifier(self):
        with self.assertRaisesRegex(
            ValueError, "Invalid identifier"
        ):
            self.inspect_fixture(
                "identifier,label\n"
                "abc,invalid\n"
            )

    def test_source_integer_overflow(self):
        with self.assertRaisesRegex(
            OverflowError, "outside integer bounds"
        ):
            self.inspect_fixture(
                f"identifier,label\n"
                f"{PG_INT_MAX + 1},invalid\n"
            )

    def test_missing_identifier_column(self):
        with self.assertRaisesRegex(
            ValueError, "Missing column"
        ):
            self.inspect_fixture(
                "wrong_column,label\n"
                "100,invalid\n"
            )


if __name__ == "__main__":
    unittest.main(verbosity=2)
