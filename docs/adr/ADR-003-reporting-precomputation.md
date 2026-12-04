# ADR-003: Reporting Pre-computation Strategy

- Date: 4 December 2026
- Status: Accepted
- Decision owner: Zabdiel

## 1. Context

The clinical database is optimized for transactional
recording rather than repeated analytical queries.

The four leadership questions require different
relationships and calculations.

Repeatedly rebuilding these relationships from the
clinical source would increase query complexity and
place unnecessary demand on the source system.

## 2. Decision

Precompute and persist the reporting structures
during the controlled reporting refresh.

The refresh builds:

- Reporting dimensions.
- Provider assignment snapshots.
- Provider department evidence.
- Versioned provider dimension records.
- Encounter facts.
- Billing facts.
- Encounter-diagnosis bridges.
- Encounter-procedure bridges.

The reporting layer is refreshed through a controlled
transactional process.

## 3. What is deliberately not precomputed

The current implementation does not persist separate
monthly aggregate tables for Q01-Q04.

Instead, the reporting queries calculate their
requested groupings and measures from the persisted
facts, dimensions and bridges.

This preserves flexibility when management changes
filters, definitions or reporting requirements.

## 4. Alternatives considered

### Query the clinical source directly

Rejected because analytical workloads previously
interfered with clinical operations.

### Persist every possible report aggregation

Rejected because it would introduce additional
refresh logic, storage requirements and risks of
inconsistent summaries.

### Persist reusable reporting structures

Accepted because facts, dimensions and bridges
provide reusable structures for all four questions.

## 5. Consequences

Benefits:
- Analytical queries operate against a separate
  reporting database.
- Reusable relationships are established during refresh.
- Source and reporting responsibilities are separated.
- Multiple analytical questions use the same model.

Costs:
- Additional storage.
- Refresh processing time.
- Data freshness depends on refresh scheduling.
- More reconciliation and operational monitoring.

## 6. Performance evidence

Reporting benchmark results:

| Query | 1x median (ms) | 4x median (ms) | 12x median (ms) |
|---|---:|---:|---:|
| Q01 | 276.586 | 1,321.286 | 4,508.616 |
| Q02 | 1,294.621 | 3,749.326 | 11,722.995 |
| Q03 planned | 421.857 | 1,907.022 | 5,825.524 |
| Q04 as recorded | 622.048 | 1,094.938 | 5,346.984 |

Measurements represent medians of three measured
executions following one warm-up.

These are reporting-layer measurements, not proof
of a before-and-after improvement over the original
clinical queries.

## 7. Limitations

The current design does not establish a production
freshness SLA.

Monthly summary tables and incremental refresh
optimizations have not been demonstrated as part
of this implementation.

Performance at larger production concurrency
remains unverified.

## 8. References

- docs/reporting_model.md
- docs/measurement_report.md
- scripts/refresh_reporting.py
- sql/reporting/refresh/
- sql/reporting/queries/
- dev_notes/evidence/reporting_benchmark/
