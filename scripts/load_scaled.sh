#!/usr/bin/env bash

set -Eeuo pipefail

cd "$(dirname "${BASH_SOURCE[0]}")/.."

factor="${1:-}"

case "$factor" in
    1) database="healthtech_baseline" ;;
    2) database="healthtech_mutation" ;;
    4) database="healthtech_default" ;;
    12) database="healthtech_stress" ;;
    *)
        echo "Usage: $0 {1|2|4|12}" >&2
        exit 1
        ;;
esac

if [[ "$factor" == "2" ]]; then
    dataset="generated/factor2_mutation"
else
    dataset="generated/factor${factor}"
fi

psql_db() {
    docker compose exec -T db psql \
        -X \
        -v ON_ERROR_STOP=1 \
        -U healthtech \
        "$@"
}

echo "=== LOAD FACTOR ${factor} ==="
echo "Target database: ${database}"

echo "=== VERIFY SOURCE FILES ==="

sha256sum -c \
    evidence/source_checksums.sha256

echo "=== VERIFY GENERATED DATASET ==="

python - "$factor" "$dataset" <<'PY'
import json
import sys
from pathlib import Path
from scripts.scale_up import file_sha256

factor = int(sys.argv[1])
dataset = Path(sys.argv[2])

manifest = json.loads(
    (dataset / "manifest.json").read_text()
)

tables = {
    "specialties", "departments", "providers",
    "patients", "encounters", "diagnoses",
    "procedures", "billing",
}

assert manifest["factor"] == factor
assert manifest["status"] == "GENERATED"
assert set(manifest["tables"]) == tables

for table, entry in manifest["tables"].items():

    path = dataset / f"{table}.csv"

    assert file_sha256(path) == entry["output_sha256"]

    print(f"PASS | Checksum: {path.name}")
PY

echo "=== CHECK TARGET DATABASE ==="

exists="$(psql_db -d postgres -Atc \
    "SELECT count(*)
     FROM pg_database
     WHERE datname = '${database}';")"

if [[ "$exists" != "0" ]]; then
    echo "STOP: Database already exists: ${database}" >&2
    exit 1
fi

trap 'echo "LOAD FAILED: Inspect target database." >&2' ERR

echo "=== CREATE DATABASE ==="

psql_db -d postgres -c \
    "CREATE DATABASE ${database} TEMPLATE template0;"

echo "=== ATOMIC SCHEMA AND DATA LOAD ==="

python scripts/build_load_stream.py \
    "$factor" "$database" \
    | psql_db -d "$database"

echo "=== POST-LOAD MAINTENANCE ==="

psql_db -d "$database" \
    -c "VACUUM (ANALYZE);"

echo "=== DATABASE SIZE ==="

psql_db -d "$database" -c "
SELECT
    current_database(),
    pg_database_size(current_database()) AS bytes,
    pg_size_pretty(
        pg_database_size(current_database())
    ) AS size;
"

echo "=== MAINTENANCE STATISTICS ==="

psql_db -d "$database" -c "
SELECT
    relname,
    n_live_tup,
    n_dead_tup,
    last_vacuum,
    last_analyze,
    last_autovacuum
FROM pg_stat_user_tables
WHERE schemaname = 'clinical'
ORDER BY relname;
"

echo "LOAD COMPLETE: ${database}"
