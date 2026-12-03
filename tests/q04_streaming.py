"""Streaming source extraction for Q04 validation."""

import csv
import subprocess
import tempfile

from contextlib import contextmanager
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


@contextmanager
def stream_rows(database, sql):
    """Yield CSV records without buffering the full result."""

    command = [
        "docker", "compose", "exec", "-T", "db",
        "psql", "-X", "-q", "--csv",
        "-v", "ON_ERROR_STOP=1",
        "-U", "healthtech",
        "-d", database,
        "-c", sql,
    ]

    with tempfile.TemporaryFile(mode="w+b") as errors:
        process = subprocess.Popen(
            command,
            cwd=ROOT,
            stdout=subprocess.PIPE,
            stderr=errors,
            text=True,
            encoding="utf-8",
        )

        try:
            reader = csv.DictReader(process.stdout)

            yield reader

            # Drain remaining records if the consumer
            # finishes before reaching the end.
            for _ in reader:
                pass

            returncode = process.wait()

            if returncode != 0:
                errors.seek(0)

                message = errors.read().decode(
                    "utf-8", errors="replace"
                )

                raise RuntimeError(
                    f"Source extraction failed: "
                    f"{message}"
                )

        finally:
            if process.poll() is None:
                process.kill()

            process.stdout.close()
            process.wait()


def attribute_bills(encounters, bills, specialty_names):
    """Attribute ordered billing records using a streaming merge."""

    encounters = iter(encounters)
    previous_encounter_id = None
    previous_bill_key = None

    def advance():
        nonlocal previous_encounter_id

        row = next(encounters, None)

        if row is None:
            return None

        current_id = int(row["encounter_id"])

        if (
            previous_encounter_id is not None
            and current_id <= previous_encounter_id
        ):
            raise ValueError(
                "Encounter stream is not strictly ordered"
            )

        previous_encounter_id = current_id
        return row

    current = advance()

    for bill in bills:
        raw_id = bill["encounter_id"]

        encounter_id = (
            int(raw_id) if raw_id else None
        )

        bill_key = (
            encounter_id is None,
            encounter_id if encounter_id is not None else 0,
            int(bill["billing_id"]),
        )

        if (
            previous_bill_key is not None
            and bill_key <= previous_bill_key
        ):
            raise ValueError(
                "Billing stream is not strictly ordered"
            )

        previous_bill_key = bill_key

        if encounter_id is None:
            yield bill, "", "missing_encounter_records"
            continue

        while (
            current is not None
            and int(current["encounter_id"]) < encounter_id
        ):
            current = advance()

        if (
            current is None
            or int(current["encounter_id"]) != encounter_id
        ):
            yield bill, "", "orphan_encounter_records"
            continue

        specialty = current["specialty_id"]

        if not specialty:
            yield bill, "", "missing_specialty_records"

        elif specialty not in specialty_names:
            yield bill, "", "unmapped_specialty_records"

        else:
            yield bill, specialty, None

    # Validate ordering of remaining encounters.
    while current is not None:
        current = advance()


def flag_duplicates(attributed_bills):
    """Detect identical payloads within ordered encounter groups."""

    from decimal import Decimal

    previous_encounter = object()
    previous_key = None
    seen_payloads = set()

    for bill, specialty, reason in attributed_bills:
        encounter_id = bill["encounter_id"]

        key = (
            not bool(encounter_id),
            int(encounter_id) if encounter_id else 0,
            int(bill["billing_id"]),
        )

        if previous_key is not None and key <= previous_key:
            raise ValueError(
                "Duplicate detection requires ordered billing"
            )

        previous_key = key

        if encounter_id != previous_encounter:
            seen_payloads.clear()
            previous_encounter = encounter_id

        charge = Decimal(bill["charge_amount"])
        paid = Decimal(bill["paid_amount"])

        payer = (
            None if bill["payer_is_null"] == "t"
            else bill["payer_type"]
        )

        status = (
            None if bill["status_is_null"] == "t"
            else bill["payment_status"]
        )

        payload = (
            encounter_id,
            charge,
            paid,
            payer,
            bill["billed_at"],
            status,
        )

        duplicate = payload in seen_payloads
        seen_payloads.add(payload)

        yield (
            bill,
            specialty,
            reason,
            charge,
            paid,
            duplicate,
        )
