#!/usr/bin/env bash

set -euo pipefail

cd "$(dirname "${BASH_SOURCE[0]}")/.."

DB="healthtech_q04_test_${BASHPID}_${RANDOM}"
WORKDIR="$(mktemp -d)"
CREATED=0

cleanup() {
    local status=$?

    trap - EXIT
    set +e

    if [[ "$CREATED" -eq 1 ]]; then
        docker compose exec -T db psql \
            -X -q -v ON_ERROR_STOP=1 \
            -U healthtech -d postgres \
            -c "DROP DATABASE IF EXISTS \"$DB\";"

        if [[ $? -ne 0 ]]; then
            echo "FAIL: Scratch database cleanup"
            status=1
        else
            echo "PASS: Scratch database removed: $DB"
        fi
    fi

    rm -rf -- "$WORKDIR"
    exit "$status"
}

trap cleanup EXIT
trap 'exit 130' INT
trap 'exit 143' TERM

echo "Creating scratch database: $DB"

docker compose exec -T db \
    createdb -U healthtech "$DB"

CREATED=1

docker compose exec -T db psql \
    -X -q -v ON_ERROR_STOP=1 \
    -U healthtech -d "$DB" <<'SQL'

CREATE SCHEMA clinical;

CREATE TABLE clinical.specialties (
    specialty_id integer PRIMARY KEY,
    specialty_name text
);

CREATE TABLE clinical.encounters (
    encounter_id integer PRIMARY KEY,
    specialty_id integer
);

CREATE TABLE clinical.billing (
    billing_id integer PRIMARY KEY,
    encounter_id integer,
    charge_amount numeric(12,2),
    payer_type text,
    billed_at date,
    paid_amount numeric(12,2),
    payment_status text
);

INSERT INTO clinical.specialties
VALUES (1, 'Cardiology'), (2, 'Neurology');

INSERT INTO clinical.encounters
VALUES (10, 1), (11, NULL), (12, 999);

SQL

python tests/validate_q04_synthetic.py "$DB" "$WORKDIR"

echo "ALL Q04 SYNTHETIC TESTS PASSED"
