"""Synthetic tests for independent Q01 aggregation."""

import unittest

from q01_independent import aggregate_encounters


def encounter(eid, pid, **changes):
    row = {
        "encounter_id": str(eid),
        "patient_id": str(pid) if pid is not None else "",
        "admission_date": "2026-01-15",
        "specialty_id": "101",
        "visit_type": "outpatient",
    }
    row.update(changes)
    return row


class AggregationTests(unittest.TestCase):

    def aggregate(self, rows, patient_ids=(1, 2)):
        patients = (
            {"patient_id": str(pid)}
            for pid in patient_ids
        )

        return aggregate_encounters(
            patients,
            rows,
            {"101": "Cardiology", "108": "Oncology"},
        )

    def test_repeated_patient_same_group(self):
        groups, network = self.aggregate([
            encounter(1, 1),
            encounter(2, 1),
        ])

        group = next(iter(groups.values()))

        self.assertEqual(group["encounter_count"], 2)
        self.assertEqual(group["distinct_patients"], 1)
        self.assertEqual(network["matched_patients"], 1)

    def test_patient_across_months(self):
        groups, network = self.aggregate([
            encounter(1, 1),
            encounter(2, 1, admission_date="2026-02-01"),
        ])

        self.assertEqual(len(groups), 2)
        self.assertEqual(
            sum(g["distinct_patients"] for g in groups.values()),
            2,
        )
        self.assertEqual(network["matched_patients"], 1)

    def test_patient_across_specialties(self):
        groups, network = self.aggregate([
            encounter(1, 1),
            encounter(2, 1, specialty_id="108"),
        ])

        self.assertEqual(len(groups), 2)
        self.assertEqual(network["matched_patients"], 1)

    def test_patient_across_visit_types(self):
        groups, network = self.aggregate([
            encounter(1, 1),
            encounter(2, 1, visit_type="emergency"),
        ])

        self.assertEqual(len(groups), 2)
        self.assertEqual(network["matched_patients"], 1)

    def test_two_patients_same_group(self):
        groups, _ = self.aggregate([
            encounter(1, 1),
            encounter(2, 2),
        ])

        group = next(iter(groups.values()))
        self.assertEqual(group["distinct_patients"], 2)

    def test_repeated_orphan(self):
        groups, network = self.aggregate([
            encounter(1, 99),
            encounter(2, 99),
        ])

        group = next(iter(groups.values()))

        self.assertEqual(group["distinct_patients"], 0)
        self.assertEqual(group["referenced_distinct_patients"], 1)
        self.assertEqual(group["unmatched_patient_encounters"], 2)
        self.assertEqual(group["distinct_patient_gap"], 1)
        self.assertEqual(network["orphan_ids"], 1)

    def test_null_patient(self):
        groups, network = self.aggregate([
            encounter(1, None),
            encounter(2, None),
        ])

        group = next(iter(groups.values()))

        self.assertEqual(group["encounter_count"], 2)
        self.assertEqual(group["referenced_distinct_patients"], 0)
        self.assertEqual(group["distinct_patients"], 0)
        self.assertEqual(group["unmatched_patient_encounters"], 0)
        self.assertEqual(network["null_patient_encounters"], 2)

    def test_unused_patient(self):
        _, network = self.aggregate([encounter(1, 1)])
        self.assertEqual(network["matched_patients"], 1)

    def test_orphan_between_master_ids(self):
        _, network = self.aggregate(
            [encounter(1, 2)],
            patient_ids=(1, 3),
        )
        self.assertEqual(network["orphan_ids"], 1)

    def test_empty_patient_master(self):
        _, network = self.aggregate(
            [encounter(1, 1)],
            patient_ids=(),
        )
        self.assertEqual(network["orphan_ids"], 1)

    def test_empty_encounters(self):
        groups, network = self.aggregate([])
        self.assertEqual(groups, {})
        self.assertEqual(network["encounters"], 0)

    def test_unordered_patients(self):
        with self.assertRaises(ValueError):
            self.aggregate([], patient_ids=(2, 1))

    def test_duplicate_master_id(self):
        with self.assertRaises(ValueError):
            self.aggregate([], patient_ids=(1, 1))

    def test_unordered_encounters(self):
        with self.assertRaises(ValueError):
            self.aggregate([
                encounter(1, 2),
                encounter(2, 1),
            ])

    def test_duplicate_encounter_within_patient(self):
        with self.assertRaises(ValueError):
            self.aggregate([
                encounter(1, 1),
                encounter(1, 1),
            ])

    def test_null_patient_must_be_last(self):
        with self.assertRaises(ValueError):
            self.aggregate([
                encounter(1, None),
                encounter(2, 1),
            ])


if __name__ == "__main__":
    unittest.main()
