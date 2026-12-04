#!/usr/bin/env bash

set -uo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$ROOT"

LOG_DIR="dev_notes/evidence/final_acceptance"
mkdir -p "$LOG_DIR"

RUN_ID="$(date -u +%Y%m%dT%H%M%SZ)"
LOG_FILE="$LOG_DIR/run_${RUN_ID}.log"

PASS=0
FAIL=0
FAILED_STAGES=()

run_stage() {
    local name="$1"
    shift

    echo
    echo "=================================================="
    echo "RUNNING: $name"
    echo "=================================================="

    if "$@" 2>&1 | tee -a "$LOG_FILE"; then
        echo "PASS: $name" | tee -a "$LOG_FILE"
        PASS=$((PASS + 1))
    else
        echo "FAIL: $name" | tee -a "$LOG_FILE"
        FAIL=$((FAIL + 1))
        FAILED_STAGES+=("$name")
    fi
}

echo "=================================================="
echo "       DE-04 HEALTH TECHNOLOGY PROJECT"
echo "             MASTER ACCEPTANCE RUN"
echo "=================================================="

echo "Started: $(date -Is)"
echo "Branch: $(git branch --show-current)"
echo "Commit: $(git rev-parse --short HEAD)"

# 1. Python environment
run_stage "Python environment" \
    python --version

# 2. Python compilation
compile_python() {
    while IFS= read -r -d '' file; do
        python -m py_compile "$file" || return 1
    done < <(
        find scripts tests -type f -name '*.py' \
        -not -path '*/__pycache__/*' -print0
    )
}

run_stage "Python compilation" compile_python

# 3. Docker availability
run_stage "Docker database availability" \
    docker compose ps --status running

# 4. Reporting database connectivity
check_databases() {
    for db in healthtech_reporting_1x \
              healthtech_reporting_4x \
              healthtech_reporting_12x
    do
        echo "Checking $db"

        docker compose exec -T db \
            pg_isready -U healthtech -d "$db" \
            || return 1
    done
}

run_stage "Reporting database connectivity" check_databases

# 5. Reporting query acceptance
run_stage "Q01 reporting acceptance" \
    python tests/validate_reporting_q01.py

run_stage "Q02 reporting acceptance" \
    python tests/validate_reporting_q02.py

run_stage "Q03 reporting acceptance" \
    python scripts/validate_reporting_q03.py

run_stage "Q04 reporting acceptance" \
    python tests/validate_reporting_q04.py

# 6. Operational health monitoring
run_stage "Reporting health monitor" \
    python scripts/check_reporting_health.py

# 7. Benchmark evidence verification
check_benchmarks() {
    python - <<'PY'
import json
from pathlib import Path

root = Path("dev_notes/evidence/reporting_benchmark")
runs = sorted(root.glob("run_*"))

if not runs:
    raise SystemExit("No reporting benchmark runs found")

run = runs[-1]
metadata = json.loads((run / "metadata.json").read_text())

if metadata.get("status") != "completed":
    raise SystemExit("Benchmark run is not completed")

if metadata.get("measured_executions") != 63:
    raise SystemExit("Unexpected benchmark execution count")

if not (run / "benchmark_medians.csv").exists():
    raise SystemExit("Benchmark medians missing")

if not (run / "plan_analysis.csv").exists():
    raise SystemExit("Plan analysis missing")

if not (run / "plan_findings.md").exists():
    raise SystemExit("Plan findings missing")

print("Benchmark run:", metadata["run_id"])
print("Measured executions:", metadata["measured_executions"])
print("Benchmark evidence: PASS")
PY
}

run_stage "Benchmark evidence integrity" check_benchmarks

# 8. Deliverable inventory
check_documents() {
    for file in \
        docs/client_memo.md \
        docs/improvement.md \
        docs/nosql_storage_recommendation.md \
        docs/reporting_model.md \
        docs/measurement_report.md \
        docs/data_findings.md
    do
        if [[ ! -s "$file" ]]; then
            echo "Missing or empty: $file"
            return 1
        fi
    done

    for file in docs/adr/*.md docs/diagrams/*
    do
        [[ -f "$file" ]] || continue
        echo "Found: $file"
    done

    echo "Core deliverables present."
}

run_stage "Deliverable inventory" check_documents

# 9. Git whitespace validation
run_stage "Git whitespace validation" \
    git diff --check

# 10. Final summary
echo
echo "=================================================="
echo "              FINAL ACCEPTANCE"
echo "=================================================="

echo "Passed stages: $PASS"
echo "Failed stages: $FAIL"

if (( FAIL > 0 )); then
    echo
    echo "FAILED STAGES:"
    printf '%s\n' "${FAILED_STAGES[@]}"
    echo
    echo "Review log: $LOG_FILE"
    exit 1
fi

echo
echo "ALL MASTER ACCEPTANCE STAGES PASSED."
echo "Log: $LOG_FILE"
echo "=================================================="
