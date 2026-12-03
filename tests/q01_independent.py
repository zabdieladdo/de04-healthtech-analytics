"""Independent streaming aggregation for Q01."""

from collections import defaultdict


METRICS = (
    "encounter_count",
    "distinct_patients",
    "referenced_distinct_patients",
    "unmatched_patient_encounters",
    "distinct_patient_gap",
)


def aggregate_encounters(patients, encounters, specialties):
    """Aggregate encounters ordered by patient ID, NULLs last."""

    patients = iter(patients)
    previous_master_id = None

    def advance_patient():
        nonlocal previous_master_id

        row = next(patients, None)

        if row is None:
            return None

        patient_id = int(row["patient_id"])

        if (
            previous_master_id is not None
            and patient_id <= previous_master_id
        ):
            raise ValueError("Patient master is not strictly ordered")

        previous_master_id = patient_id
        return patient_id

    master_id = advance_patient()

    groups = defaultdict(
        lambda: dict.fromkeys(METRICS, 0)
    )

    network = {
        "encounters": 0,
        "referenced_patients": 0,
        "matched_patients": 0,
        "orphan_encounters": 0,
        "null_patient_encounters": 0,
    }

    previous_key = None
    previous_patient = object()
    visited_groups = set()
    matched = False

    for row in encounters:
        raw_id = row["patient_id"]
        patient_id = int(raw_id) if raw_id else None

        order_key = (
            patient_id is None,
            patient_id if patient_id is not None else 0,
            int(row["encounter_id"]),
        )

        if previous_key is not None and order_key <= previous_key:
            raise ValueError("Encounter stream is not strictly ordered")

        previous_key = order_key

        if patient_id != previous_patient:
            visited_groups.clear()
            previous_patient = patient_id
            matched = False

            if patient_id is not None:
                while (
                    master_id is not None
                    and master_id < patient_id
                ):
                    master_id = advance_patient()

                matched = master_id == patient_id

                network["referenced_patients"] += 1

                if matched:
                    network["matched_patients"] += 1

        admission = row["admission_date"]
        month = admission[:7] + "-01" if admission else ""

        specialty = row["specialty_id"]

        key = (
            month,
            specialty,
            specialties.get(specialty, ""),
            row["visit_type"],
        )

        group = groups[key]

        group["encounter_count"] += 1
        network["encounters"] += 1

        if patient_id is None:
            network["null_patient_encounters"] += 1
            continue

        if not matched:
            group["unmatched_patient_encounters"] += 1
            network["orphan_encounters"] += 1

        if key not in visited_groups:
            visited_groups.add(key)

            group["referenced_distinct_patients"] += 1

            if matched:
                group["distinct_patients"] += 1
            else:
                group["distinct_patient_gap"] += 1

    # Validate remaining patient master ordering.
    while master_id is not None:
        master_id = advance_patient()

    network["orphan_ids"] = (
        network["referenced_patients"]
        - network["matched_patients"]
    )

    return dict(groups), network
