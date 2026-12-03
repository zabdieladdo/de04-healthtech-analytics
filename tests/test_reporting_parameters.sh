#!/usr/bin/env bash

set -euo pipefail

cd "$(dirname "${BASH_SOURCE[0]}")/.."

DB="${1:-healthtech}"

Q02="sql/baseline/q02_diagnosis_procedure_combinations.sql"
Q03="sql/baseline/q03_readmission_rates.sql"
Q04="sql/baseline/q04_monthly_revenue.sql"

WORKDIR="$(mktemp -d)"
trap 'rm -rf -- "$WORKDIR"' EXIT

passed=0
failed=0

run_sql() {
    local file="$1"
    shift

    docker compose exec -T db psql \
        -X -q --csv \
        -v ON_ERROR_STOP=1 \
        -v VERBOSITY=verbose \
        -U healthtech -d "$DB" \
        "$@" < "$file"
}

expect_rejection() {
    local label="$1"
    local file="$2"
    local sqlstate="$3"
    local message="$4"
    shift 4

    local status=0

    run_sql "$file" "$@" \
        > "$WORKDIR/stdout" \
        2> "$WORKDIR/stderr" || status=$?

    if [[ "$status" -eq 3 ]] &&
       grep -qF "$sqlstate: $message" "$WORKDIR/stderr" &&
       ! grep -qi 'division by zero' "$WORKDIR/stderr" &&
       [[ ! -s "$WORKDIR/stdout" ]]
    then
        printf 'PASS | %s\n' "$label"
        passed=$((passed + 1))
    else
        printf 'FAIL | %s | exit=%s\n' "$label" "$status"
        cat "$WORKDIR/stderr"
        failed=$((failed + 1))
    fi
}

expect_success() {
    local label="$1"
    local file="$2"
    local expected_rows="$3"
    shift 3

    local status=0

    run_sql "$file" "$@" \
        > "$WORKDIR/stdout" \
        2> "$WORKDIR/stderr" || status=$?

    if [[ "$status" -eq 0 ]] &&
       python - "$WORKDIR/stdout" "$expected_rows" <<'PY'
import csv
import sys

with open(sys.argv[1], newline="") as f:
    reader = csv.DictReader(f)
    rows = list(reader)

expected = int(sys.argv[2])

if not reader.fieldnames or len(rows) != expected:
    print(f"Expected {expected} rows, got {len(rows)}")
    sys.exit(1)
PY
    then
        printf 'PASS | %s\n' "$label"
        passed=$((passed + 1))
    else
        printf 'FAIL | %s | exit=%s\n' "$label" "$status"
        cat "$WORKDIR/stderr"
        failed=$((failed + 1))
    fi
}

echo "=== Q02: SUPPORT THRESHOLD ==="

for value in 5 -0.01 1.01 NaN Infinity -Infinity abc ''
do
    expect_rejection \
        "Q02 rejects [$value]" \
        "$Q02" \
        "22023" \
        "min_support_share must be numeric and between 0 and 1" \
        -v "min_support_share=$value"
done

for value in 0 0.001 0.01 1
do
    expect_success \
        "Q02 accepts [$value]" \
        "$Q02" 300 \
        -v "min_support_share=$value"
done

expect_success "Q02 default parameter" "$Q02" 300

echo
echo "=== Q03: PLANNED ADMISSION POLICY ==="

for value in invalid 2 ''
do
    expect_rejection \
        "Q03 rejects include_planned=[$value]" \
        "$Q03" \
        "22023" \
        "include_planned must be a valid boolean" \
        -v "include_planned=$value"
done

for value in true false
do
    expect_success \
        "Q03 accepts include_planned=[$value]" \
        "$Q03" 13 \
        -v "include_planned=$value"
done

echo
echo "=== Q03: OBSERVATION CUTOFF ==="

for value in invalid 2026-02-30 infinity -infinity ''
do
    expect_rejection \
        "Q03 rejects observation_cutoff=[$value]" \
        "$Q03" \
        "22023" \
        "observation_cutoff must be a valid finite date" \
        -v "observation_cutoff=$value"
done

expect_success \
    "Q03 accepts valid observation cutoff" \
    "$Q03" 13 \
    -v observation_cutoff=2026-08-31

expect_success "Q03 default parameters" "$Q03" 13

echo
echo "=== Q04: DUPLICATE POLICY ==="

for value in invalid NET ''
do
    expect_rejection \
        "Q04 rejects duplicate_policy=[$value]" \
        "$Q04" \
        "22023" \
        "duplicate_policy must be as_recorded or net" \
        -v "duplicate_policy=$value"
done

for value in as_recorded net
do
    expect_success \
        "Q04 accepts duplicate_policy=[$value]" \
        "$Q04" 312 \
        -v "duplicate_policy=$value"
done

expect_success "Q04 default policy" "$Q04" 312

echo
echo "=== FINAL RESULT ==="
echo "Passed: $passed"
echo "Failed: $failed"
echo "Total: $((passed + failed))"

if [[ "$failed" -ne 0 ]]; then
    exit 1
fi

echo "ALL REPORTING PARAMETER TESTS PASSED"
