# Baseline Benchmark Measurement Contract

Date: 2026-12-03
Status: Frozen
Implementation checkpoint: f4eaff6

## Purpose

Establish a reproducible clinical baseline against
which the reporting layer can be evaluated.

## Workload

| Scale | Factor | Encounters | Database |
|---|---:|---:|---|
| Reference | 1 | 138688 | healthtech_baseline |
| Default | 4 | 554752 | healthtech_default |
| Stress | 12 | 1664256 | healthtech_stress |

Queries Q01 through Q04 execute at each scale.

The workload uses deterministic replication.
Patient histories retain their original density.

## Resource Configuration

- PostgreSQL 16.15.
- CPU limit: 1 CPU.
- Memory limit: 1 GiB.
- Shared buffers: 128 MiB.
- Shared memory: 64 MiB.
- Work memory: 4 MiB.
- Parallel workers per gather: 2.
- JIT enabled.
- Autovacuum enabled.
- Other planner settings unchanged from preflight.

The original configuration passed 24 qualification
executions without failure.

## Engineering Acceptance Targets

| Scenario | Target per query |
|---|---:|
| Default warm median | <= 2000 ms |
| Stress warm median | <= 5000 ms |
| Stress restart-cold | <= 10000 ms |

These are learner-approved reporting-layer
engineering targets, not client-confirmed SLAs.

The clinical baseline establishes the performance
gap and is not required to satisfy these targets.

## Correctness Gate

Before formal measurement, execute fresh Layer 2
validation for each workload and required policy.

Every measured execution must pass:

- Successful psql exit status.
- Expected query identity and parameters.
- Expected database identity.
- Frozen SQL checksum verification.
- Expected output schema and row count.
- Unique reporting keys.
- Contractual output ordering.
- Frozen ordered canonical fingerprint.
- Frozen sorted canonical fingerprint.

Raw output fingerprints are retained as evidence.

The frozen reference manifest is:
evidence/benchmark_references.json

Manifest SHA256:
28c69bd86188ecd4f5615ec1268abc5d040806764d8ee79457e6153e667d6c4b

## Measurement Procedure

For each query-scale scenario:

1. Confirm resource configuration and readiness.
2. Confirm no competing active database workloads.
3. Restart the PostgreSQL container without
   removing volumes or changing configuration.
4. Wait until the database is healthy and ready.
5. Execute one restart-cold measurement.
6. Execute five consecutive warm measurements.
7. Execute one separate instrumented plan.
8. Preserve all raw evidence.

Each execution uses a fresh psql process.

The restart clears PostgreSQL shared buffers.
Operating system filesystem caches are not cleared.

Restart-cold therefore does not mean fully cold
physical storage.

Q04 performs validation scans before its main
SELECT. These may warm relevant data during the
restart-cold script. Preserve those guards and
report this limitation.

## Timing

Primary:
Main SELECT psql timing in milliseconds.

Secondary:
Complete psql invocation wall-clock milliseconds.

The primary timing includes query execution and
result retrieval by psql. It is not identical to
server-only execution time.

Measure SELECT 1 invocation overhead separately.
Do not subtract overhead from measured latency.

Report all raw measurements.

For five warm repetitions, report:
- Minimum.
- Median.
- Maximum.

Do not report p95 from five observations.

## Execution Plans

Capture separately using:

EXPLAIN (ANALYZE, BUFFERS, TIMING OFF, FORMAT JSON)

Preserve the full reporting statement, parameters,
guards and transaction context.

Do not replace the reporting projection with
COUNT(*) or add LIMIT.

Plan execution time is diagnostic evidence and is
not substituted for the primary timing.

## Operational Safeguards

- PostgreSQL statement timeout: 300 seconds.
- Complete invocation timeout: 360 seconds.
- Result retrieval timeout: 30 seconds.
- Cleanup timeout: 30 seconds.

Stop and investigate unexpected failures.

Preserve failed runs and their evidence.
Do not silently discard or replace outliers.

If resource configuration changes become necessary,
document the reason and repeat affected scenarios
under a consistent configuration.

## Execution Count

- 12 scenarios.
- 12 restart-cold measurements.
- 60 warm measurements.
- 12 separate plan executions.
- 84 total formal query executions.

Correctness gates and overhead measurements are
additional.

## Comparison Requirements

The reporting layer must use the same workload,
resource limits, business definitions and output
correctness requirements.

Any differences in implementation or measurement
conditions must be disclosed.

## Limitations

- Sequential workload only.
- No concurrent user simulation.
- Replicated data is not independently generated
  clinical activity.
- Patient history density remains unchanged.
- Restart-cold measurements retain OS cache effects.
- Five warm runs do not support reliable tail
  latency estimation.
- Engineering targets are not contractual SLAs.
