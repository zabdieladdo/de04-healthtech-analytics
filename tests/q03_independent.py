"""Independent patient-local readmission classification."""

from bisect import bisect_right
from collections import defaultdict
from datetime import date, timedelta
from itertools import groupby


COUNT_FIELDS = (
    "b_all_numerator",
    "b_all_denominator",
    "b_excl_numerator",
    "b_excl_denominator",
    "c_numerator",
    "c_denominator",
    "a_numerator",
    "a_denominator",
)

NETWORK = None


def parse_date(value):
    return date.fromisoformat(value) if value else None


def has_return(admissions, discharge):
    """Return True if an admission occurs on days 1–30."""

    position = bisect_right(admissions, discharge)

    return (
        position < len(admissions)
        and admissions[position]
        <= discharge + timedelta(days=30)
    )


def classify_patient(history, cutoff):
    """Yield one classification per eligible index encounter."""

    any_admissions = []
    inpatient_admissions = []

    for row in history:
        admission = parse_date(row["admission_date"])

        if admission is None:
            continue

        any_admissions.append(admission)

        if row["visit_type"] == "inpatient":
            inpatient_admissions.append(admission)

    any_admissions.sort()
    inpatient_admissions.sort()

    for row in history:
        admission = parse_date(row["admission_date"])
        discharge = parse_date(row["discharge_date"])

        if admission is None or discharge is None:
            continue

        if discharge < admission:
            continue

        if row["discharge_disposition"] == "expired":
            continue

        if discharge > cutoff - timedelta(days=30):
            continue

        inpatient = row["visit_type"] == "inpatient"

        not_planned = (
            row["discharge_disposition"]
            != "planned_readmission"
        )

        any_return = has_return(
            any_admissions, discharge
        )

        inpatient_return = has_return(
            inpatient_admissions, discharge
        )

        yield row["specialty_id"], {
            "b_all_numerator":
                int(inpatient and inpatient_return),
            "b_all_denominator":
                int(inpatient),
            "b_excl_numerator":
                int(inpatient and not_planned
                    and inpatient_return),
            "b_excl_denominator":
                int(inpatient and not_planned),
            "c_numerator":
                int(inpatient and any_return),
            "c_denominator":
                int(inpatient),
            "a_numerator":
                int(any_return),
            "a_denominator": 1,
        }


def aggregate_readmissions(patients, encounters, cutoff):
    """Match patient master and process ordered histories."""

    patients = iter(patients)
    previous_master = None

    def advance():
        nonlocal previous_master

        row = next(patients, None)

        if row is None:
            return None

        identifier = int(row["patient_id"])

        if (
            previous_master is not None
            and identifier <= previous_master
        ):
            raise ValueError("Unordered patient master")

        previous_master = identifier
        return identifier

    master = advance()

    results = defaultdict(
        lambda: dict.fromkeys(COUNT_FIELDS, 0)
    )

    results[NETWORK]

    audit = {
        "streamed_encounters": 0,
        "matched_encounters": 0,
        "orphan_encounters": 0,
        "null_patient_encounters": 0,
        "eligible_indexes": 0,
        "max_patient_history": 0,
    }

    previous_key = None

    def checked_encounters():
        nonlocal previous_key

        for row in encounters:
            raw = row["patient_id"]
            pid = int(raw) if raw else None

            key = (
                pid is None,
                pid if pid is not None else 0,
                int(row["encounter_id"]),
            )

            if previous_key is not None and key <= previous_key:
                raise ValueError("Unordered encounter stream")

            previous_key = key
            yield row

    for raw_pid, rows in groupby(
        checked_encounters(),
        key=lambda row: row["patient_id"],
    ):
        if not raw_pid:
            for _ in rows:
                audit["streamed_encounters"] += 1
                audit["null_patient_encounters"] += 1
            continue

        pid = int(raw_pid)

        while master is not None and master < pid:
            master = advance()

        if master != pid:
            for _ in rows:
                audit["streamed_encounters"] += 1
                audit["orphan_encounters"] += 1
            continue

        history = list(rows)

        audit["streamed_encounters"] += len(history)
        audit["matched_encounters"] += len(history)

        audit["max_patient_history"] = max(
            audit["max_patient_history"], len(history)
        )

        for specialty, counts in classify_patient(
            history, cutoff
        ):
            audit["eligible_indexes"] += 1

            for key in (specialty, NETWORK):
                for field in COUNT_FIELDS:
                    results[key][field] += counts[field]

    while master is not None:
        master = advance()

    return dict(results), audit
