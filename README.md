# DE-04 — HealthTech Analytics Reporting Platform

## Project overview

This project designs, implements and evaluates a PostgreSQL reporting layer for HealthTech Analytics. The reporting layer answers four management questions while keeping the clinical source schema unchanged.

1. Monthly encounter volume and distinct patients by specialty and visit type.
2. Diagnosis/procedure combinations.
3. Thirty-day readmission rates by specialty.
4. Monthly billing charges and recorded payments by specialty.

## Architecture

The solution uses PostgreSQL 16 and a separate `reporting` schema containing dimensions, encounter and billing facts, and diagnosis/procedure bridge tables. Supporting relations retain provider assignment snapshots and evidence, refresh audit records, and data-quality exceptions.

The encounter fact grain is one row per source encounter. The billing fact grain is one row per source billing record. Keeping these grains separate prevents billing amounts from being multiplied by multiple clinical associations.

Provider department history is represented using recorded observations and explicitly labelled inference. Missing or conflicting historical evidence is not silently converted into verified fact.

## Repository layout

- `sql/` — baseline, diagnostic, reporting migration, query and refresh SQL.
- `scripts/` — refresh, validation, health-monitoring and benchmark utilities.
- `tests/` — independent and reporting acceptance tests.
- `docs/` — reporting model, measurement report, findings, ADRs, diagrams, client memo, improvement proposal and storage recommendation.
- `evidence/` — reviewer-facing checksums and selected validation/benchmark evidence.
- `dev_notes/` — working notes and detailed local evidence; not part of the committed deliverable set.
- `docker-compose.yml` — local PostgreSQL service definition.
- `.env.example` — environment-variable template.

## Prerequisites

- Docker Desktop or Docker Engine with Docker Compose.
- Python 3.14 (the development environment used for the recorded acceptance run).
- The original lab resource files mounted at `M04_Resources/` when initializing a fresh clinical database.
- A local `.env` file containing a locally chosen `POSTGRES_PASSWORD` and optional `POSTGRES_PORT`.

Never commit or distribute `.env`. Create it locally from `.env.example` and supply a new local password.

## Local setup

From the repository root:

```bash
cp .env.example .env
# Edit .env and set POSTGRES_PASSWORD to a new local password.
docker compose config --quiet
docker compose up -d
docker compose ps
```

The Compose service binds PostgreSQL to localhost and applies the documented one-CPU, 1-GiB memory and 128-MB shared-buffer settings.

### Python environment

```bash
python3 -m venv .venv
source .venv/bin/activate
python -m pip install --upgrade pip
pip install -r requirements.txt
```

Install any additional test dependencies required by the relevant test modules if they are not already present in the environment.

## Running the project

### Master acceptance runner

```bash
./scripts/run_de04.sh
```

The runner compiles Python files, checks Docker/database connectivity, runs Q01–Q04 reporting acceptance validators, checks reporting health, verifies benchmark evidence, checks required documentation and runs `git diff --check`.

The runner expects the reporting databases and their evidence to have already been prepared. It does **not** initialize source data, recreate databases, run the reporting refresh, or repeat the 63-execution benchmark.

Its log is written under `dev_notes/evidence/final_acceptance/`.

### Reporting refresh

After the source and reporting databases have been prepared according to the project setup and migration/refresh procedures, use:

```bash
python scripts/refresh_reporting.py --help
```

Follow the script's supported arguments and the reporting model/refresh contracts. Do not run schema-reset or source-load operations against a database containing data that must be preserved.

### Individual acceptance validators

```bash
python tests/validate_reporting_q01.py
python tests/validate_reporting_q02.py --help
python scripts/validate_reporting_q03.py
python tests/validate_reporting_q04.py
python scripts/check_reporting_health.py
```

Q02 requires explicit database, factor and output arguments. Use `--help` for the exact interface.

### Benchmarks

The reporting benchmark runner is:

```bash
python scripts/benchmark_reporting.py --help
```

Benchmark runs are expensive and are not part of the default master acceptance run. Preserve the run metadata, medians, raw results and plan analysis together. The recorded reporting benchmark contains 63 measured executions across 1x, 4x and 12x scales.

## Recorded verification

The supplied project archive includes a master acceptance log reporting 12 passed stages and zero failed stages. The recorded run includes successful Q01–Q04 reporting validation, reporting database connectivity, reporting health checks and benchmark-evidence verification.

These are results from the supplied development environment and existing databases. They do not prove a fresh installation from this archive, production concurrency, contractual SLA compliance, or independent hardware isolation.

## Performance and operational limitations

- Q02 is the most expensive reporting query at 12x in the recorded reporting benchmark.
- Query-plan analysis identifies expensive intermediate joins, sorting, temporary storage activity and cardinality-estimation errors.
- The reporting benchmark is not a controlled before/after speedup comparison against the clinical workload.
- The database's reporting schema shares CPU, memory and storage resources with the same PostgreSQL instance.
- Provider history cannot be independently verified where source history is absent.
- Orphan billing records are retained and reported; their financial materiality is not established.
- Q04 amounts are charges and recorded payments, not confirmed recognized revenue. Finance must approve currency, period and revenue-recognition definitions.
- Suspected duplicate billing records are presented as an explicit hypothetical policy, not an approved financial adjustment.
- Monitoring thresholds are initial policies, not approved production SLAs.

## Key documentation

- `docs/reporting_model.md` — model and refresh contracts.
- `docs/data_findings.md` — source-data investigation.
- `docs/measurement_report.md` — measurement methodology, results and limitations.
- `docs/benchmark_contract.md` — formal benchmark contract.
- `docs/adr/` — architecture decisions.
- `docs/client_memo.md` — client delivery memo.
- `docs/nosql_storage_recommendation.md` — final storage recommendation.
- `docs/improvement.md` — reporting health-monitoring improvement.
- `docs/diagrams/` — clinical and combined ERD exports.

## Submission and reproducibility notes

The submitted source archive must not contain `.env`, passwords, private keys, local virtual environments or cache files. The original lab resources are not included in this review archive; obtain them from the authorized course materials before attempting a fresh source-database initialization. The course `templates.md` should be checked separately against the final deliverables before submission.
