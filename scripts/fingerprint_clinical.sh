#!/usr/bin/env bash

set -Eeuo pipefail

cd "$(dirname "${BASH_SOURCE[0]}")/.."

database="${1:-healthtech}"

table_keys=(
    specialties:specialty_id
    departments:department_id
    providers:provider_id
    patients:patient_id
    encounters:encounter_id
    diagnoses:diagnosis_id
    procedures:procedure_id
    billing:billing_id
)

for entry in "${table_keys[@]}"; do

    table="${entry%%:*}"
    key="${entry##*:}"

    digest="$(
        docker compose exec -T db psql \
            -X -q \
            -v ON_ERROR_STOP=1 \
            -U healthtech \
            -d "$database" \
            -c "COPY (
                    SELECT *
                    FROM clinical.${table}
                    ORDER BY ${key}
                ) TO STDOUT
                WITH (FORMAT csv, HEADER true, NULL '');" \
        | sha256sum | awk '{print $1}'
    )"

    printf '%s %s\n' "$digest" "$table"

done
