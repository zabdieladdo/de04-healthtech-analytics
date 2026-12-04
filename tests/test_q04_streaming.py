"""Synthetic tests for streaming Q04 duplicate detection."""

import unittest

from decimal import Decimal
from q04_streaming import flag_duplicates


def bill(billing_id, encounter_id="1001", **changes):
    row = {
        "billing_id": str(billing_id),
        "encounter_id": encounter_id,
        "charge_amount": "100.00",
        "paid_amount": "80.00",
        "payer_type": "Insurance",
        "payer_is_null": "f",
        "billed_at": "2026-01-01",
        "payment_status": "partial",
        "status_is_null": "f",
    }

    row.update(changes)
    return row


def process(rows):
    return list(flag_duplicates(
        (row, "101", None) for row in rows
    ))


def flags(rows):
    return [result[-1] for result in process(rows)]


class DuplicateTests(unittest.TestCase):

    def test_exact_duplicate(self):
        self.assertEqual(
            flags([bill(1), bill(2)]),
            [False, True],
        )

    def test_different_encounters(self):
        self.assertEqual(
            flags([bill(1), bill(2, "1002")]),
            [False, False],
        )

    def test_nonconsecutive_duplicate(self):
        self.assertEqual(
            flags([
                bill(1),
                bill(2, charge_amount="200.00"),
                bill(3),
            ]),
            [False, False, True],
        )

    def test_decimal_equivalence(self):
        self.assertEqual(
            flags([
                bill(1),
                bill(2, charge_amount="100.0"),
            ]),
            [False, True],
        )

    def test_negative_charge(self):
        rows = [
            bill(1, charge_amount="-100.00"),
            bill(2, charge_amount="-100.00"),
        ]

        result = process(rows)

        self.assertEqual(result[0][3], Decimal("-100.00"))
        self.assertTrue(result[1][-1])

    def test_null_encounter_duplicates(self):
        self.assertEqual(
            flags([bill(1, ""), bill(2, "")]),
            [False, True],
        )

    def test_null_and_empty_payer(self):
        self.assertEqual(
            flags([
                bill(1, payer_type="", payer_is_null="t"),
                bill(2, payer_type="", payer_is_null="f"),
                bill(3, payer_type="", payer_is_null="t"),
            ]),
            [False, False, True],
        )

    def test_null_and_empty_status(self):
        self.assertEqual(
            flags([
                bill(1, payment_status="", status_is_null="t"),
                bill(2, payment_status="", status_is_null="f"),
            ]),
            [False, False],
        )

    def test_different_billing_dates(self):
        self.assertEqual(
            flags([
                bill(1),
                bill(2, billed_at="2026-01-02"),
            ]),
            [False, False],
        )

    def test_different_payments(self):
        self.assertEqual(
            flags([
                bill(1),
                bill(2, paid_amount="90.00"),
            ]),
            [False, False],
        )

    def test_unordered_encounters(self):
        with self.assertRaises(ValueError):
            flags([bill(1, "1002"), bill(2, "1001")])

    def test_unordered_billing_ids(self):
        with self.assertRaises(ValueError):
            flags([bill(2), bill(1)])

    def test_null_encounter_must_be_last(self):
        with self.assertRaises(ValueError):
            flags([bill(1, ""), bill(2, "1001")])

    def test_empty_stream(self):
        self.assertEqual(flags([]), [])




class AttributionTests(unittest.TestCase):

    def setUp(self):
        self.specialties = {
            "101": "Cardiology",
            "108": "Oncology",
        }

        self.encounters = [
            {"encounter_id": "1001", "specialty_id": "101"},
            {"encounter_id": "1003", "specialty_id": "108"},
            {"encounter_id": "1004", "specialty_id": ""},
            {"encounter_id": "1005", "specialty_id": "999"},
        ]

    def attribute(self, rows, encounters=None):
        from q04_streaming import attribute_bills

        if encounters is None:
            encounters = self.encounters

        return [
            (row["billing_id"], specialty, reason)
            for row, specialty, reason in attribute_bills(
                encounters, rows, self.specialties
            )
        ]

    def test_matched_encounter(self):
        self.assertEqual(
            self.attribute([bill(1)]),
            [("1", "101", None)],
        )

    def test_multiple_bills(self):
        self.assertEqual(
            self.attribute([bill(1), bill(2)]),
            [("1", "101", None), ("2", "101", None)],
        )

    def test_orphan_between_encounters(self):
        self.assertEqual(
            self.attribute([bill(1, "1002")]),
            [("1", "", "orphan_encounter_records")],
        )

    def test_advance_to_next_match(self):
        self.assertEqual(
            self.attribute([bill(1, "1003")]),
            [("1", "108", None)],
        )

    def test_missing_specialty(self):
        self.assertEqual(
            self.attribute([bill(1, "1004")]),
            [("1", "", "missing_specialty_records")],
        )

    def test_unmapped_specialty(self):
        self.assertEqual(
            self.attribute([bill(1, "1005")]),
            [("1", "", "unmapped_specialty_records")],
        )

    def test_orphan_after_last_encounter(self):
        self.assertEqual(
            self.attribute([bill(1, "1006")]),
            [("1", "", "orphan_encounter_records")],
        )

    def test_null_encounter(self):
        self.assertEqual(
            self.attribute([bill(1, "")]),
            [("1", "", "missing_encounter_records")],
        )

    def test_unordered_encounters(self):
        with self.assertRaises(ValueError):
            self.attribute(
                [bill(1)],
                list(reversed(self.encounters)),
            )

    def test_unordered_bills(self):
        with self.assertRaises(ValueError):
            self.attribute([bill(2), bill(1)])

    def test_empty_encounter_stream(self):
        self.assertEqual(
            self.attribute([bill(1)], []),
            [("1", "", "orphan_encounter_records")],
        )

    def test_empty_billing_stream(self):
        self.assertEqual(self.attribute([]), [])

    def test_duplicate_encounter_identifier(self):
        with self.assertRaises(ValueError):
            self.attribute(
                [bill(1)],
                [self.encounters[0], self.encounters[0]],
            )

    def test_duplicate_billing_identifier_in_group(self):
        with self.assertRaises(ValueError):
            self.attribute([bill(1), bill(1)])


if __name__ == "__main__":
    unittest.main()
