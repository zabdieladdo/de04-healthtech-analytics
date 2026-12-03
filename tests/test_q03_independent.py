"""Synthetic tests for independent Q03 classification."""

import unittest

from datetime import date, timedelta

from q03_independent import (
    classify_patient,
    aggregate_readmissions,
    has_return,
    NETWORK,
)


CUTOFF = date(2026, 8, 31)


def encounter(eid, pid=1, **changes):
    row = {
        "encounter_id": str(eid),
        "patient_id": str(pid) if pid is not None else "",
        "specialty_id": "101",
        "visit_type": "inpatient",
        "admission_date": "2026-06-01",
        "discharge_date": "2026-06-05",
        "discharge_disposition": "home",
    }

    row.update(changes)
    return row


class ReadmissionTests(unittest.TestCase):

    def index_flags(self, *rows):
        result = list(classify_patient(rows, CUTOFF))
        return result[0][1]

    def test_return_window_boundaries(self):
        discharge = date(2026, 6, 5)

        for day, expected in [
            (0, False),
            (1, True),
            (15, True),
            (30, True),
            (31, False),
        ]:
            with self.subTest(day=day):
                self.assertEqual(
                    has_return(
                        [discharge + timedelta(days=day)],
                        discharge,
                    ),
                    expected,
                )

    def test_no_return(self):
        flags = self.index_flags(encounter(1))
        self.assertEqual(flags["b_all_numerator"], 0)

    def test_inpatient_return(self):
        flags = self.index_flags(
            encounter(1),
            encounter(
                2,
                admission_date="2026-06-06",
                discharge_date="2026-06-08",
            ),
        )

        self.assertEqual(flags["b_all_numerator"], 1)
        self.assertEqual(flags["c_numerator"], 1)
        self.assertEqual(flags["a_numerator"], 1)

    def test_outpatient_return(self):
        flags = self.index_flags(
            encounter(1),
            encounter(
                2,
                visit_type="outpatient",
                admission_date="2026-06-06",
                discharge_date="2026-06-06",
            ),
        )

        self.assertEqual(flags["b_all_numerator"], 0)
        self.assertEqual(flags["c_numerator"], 1)

    def test_outpatient_index(self):
        flags = self.index_flags(
            encounter(1, visit_type="outpatient")
        )

        self.assertEqual(flags["a_denominator"], 1)
        self.assertEqual(flags["b_all_denominator"], 0)

    def test_planned_index(self):
        flags = self.index_flags(
            encounter(
                1,
                discharge_disposition="planned_readmission",
            ),
            encounter(
                2,
                admission_date="2026-06-06",
                discharge_date="2026-06-08",
            ),
        )

        self.assertEqual(flags["b_all_numerator"], 1)
        self.assertEqual(flags["b_excl_numerator"], 0)
        self.assertEqual(flags["b_excl_denominator"], 0)

    def test_expired_index(self):
        rows = [
            encounter(1, discharge_disposition="expired")
        ]

        self.assertEqual(
            list(classify_patient(rows, CUTOFF)), []
        )

    def test_missing_discharge(self):
        rows = [encounter(1, discharge_date="")]

        self.assertEqual(
            list(classify_patient(rows, CUTOFF)), []
        )

    def test_missing_admission(self):
        rows = [encounter(1, admission_date="")]

        self.assertEqual(
            list(classify_patient(rows, CUTOFF)), []
        )

    def test_invalid_discharge(self):
        rows = [
            encounter(1, discharge_date="2026-05-31")
        ]

        self.assertEqual(
            list(classify_patient(rows, CUTOFF)), []
        )

    def test_complete_observation_boundary(self):
        rows = [
            encounter(1, discharge_date="2026-08-01")
        ]

        self.assertEqual(
            len(list(classify_patient(rows, CUTOFF))), 1
        )

    def test_incomplete_observation(self):
        rows = [
            encounter(1, discharge_date="2026-08-02")
        ]

        self.assertEqual(
            list(classify_patient(rows, CUTOFF)), []
        )

    def test_ineligible_index_can_be_return(self):
        flags = self.index_flags(
            encounter(1),
            encounter(
                2,
                admission_date="2026-06-06",
                discharge_date="",
            ),
        )

        self.assertEqual(flags["b_all_numerator"], 1)

    def test_multiple_returns_count_once(self):
        flags = self.index_flags(
            encounter(1),
            encounter(
                2,
                admission_date="2026-06-06",
                discharge_date="2026-06-07",
            ),
            encounter(
                3,
                admission_date="2026-06-10",
                discharge_date="2026-06-11",
            ),
        )

        self.assertEqual(flags["b_all_numerator"], 1)

    def test_cross_specialty_return(self):
        flags = self.index_flags(
            encounter(1),
            encounter(
                2,
                specialty_id="108",
                admission_date="2026-06-06",
                discharge_date="2026-06-08",
            ),
        )

        self.assertEqual(flags["b_all_numerator"], 1)

    def test_null_disposition(self):
        flags = self.index_flags(
            encounter(1, discharge_disposition="")
        )

        self.assertEqual(flags["b_excl_denominator"], 1)


class AggregationTests(unittest.TestCase):

    def aggregate(self, rows, patient_ids=(1, 2)):
        patients = (
            {"patient_id": str(pid)}
            for pid in patient_ids
        )

        return aggregate_readmissions(
            patients, rows, CUTOFF
        )

    def test_different_patients_not_returns(self):
        results, _ = self.aggregate([
            encounter(1, 1),
            encounter(
                2, 2,
                admission_date="2026-06-06",
                discharge_date="2026-06-08",
            ),
        ])

        self.assertEqual(
            results[NETWORK]["b_all_numerator"], 0
        )

    def test_orphan_and_null_patients(self):
        results, audit = self.aggregate([
            encounter(1, 99),
            encounter(2, None),
        ])

        self.assertEqual(
            results[NETWORK]["a_denominator"], 0
        )
        self.assertEqual(audit["orphan_encounters"], 1)
        self.assertEqual(audit["null_patient_encounters"], 1)

    def test_network_reconciliation(self):
        results, audit = self.aggregate([
            encounter(1, 1),
            encounter(2, 2, specialty_id="108"),
        ])

        self.assertEqual(
            results[NETWORK]["a_denominator"], 2
        )
        self.assertEqual(
            results["101"]["a_denominator"], 1
        )
        self.assertEqual(
            results["108"]["a_denominator"], 1
        )
        self.assertEqual(audit["eligible_indexes"], 2)

    def test_unordered_encounters(self):
        with self.assertRaises(ValueError):
            self.aggregate([
                encounter(1, 2),
                encounter(2, 1),
            ])

    def test_unordered_patient_master(self):
        with self.assertRaises(ValueError):
            self.aggregate([], patient_ids=(2, 1))

    def test_empty_encounters(self):
        results, audit = self.aggregate([])

        self.assertEqual(
            results[NETWORK]["a_denominator"], 0
        )
        self.assertEqual(audit["streamed_encounters"], 0)


if __name__ == "__main__":
    unittest.main()
