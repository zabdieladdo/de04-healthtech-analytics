# HealthTech Analytics — Storage Recommendation

**To:** Dr Efua Mensah, Director of Clinical Informatics  
**From:** Data Engineering  
**Date:** 4 December 2026  
**Status:** Final recommendation

## 1. Executive recommendation

Retain PostgreSQL for both the clinical database and the separate reporting layer. Do not introduce MongoDB or another NoSQL platform for this engagement.

This recommendation is based on the reporting requirements, the existing PostgreSQL infrastructure, the requirement to leave the clinical database unchanged, and the implemented reporting model.

The four business questions depend on relationships between patients, encounters, providers, specialties, diagnoses, procedures and billing. PostgreSQL supports these relationships through relational constraints, joins, transactions and structured reporting tables.

## 2. Evaluation of the relational approach

The implemented reporting architecture uses a separate `reporting` schema on PostgreSQL 16.

It includes:

- Dimensions for specialties, departments, diagnoses, procedures and providers.
- An encounter fact containing one row per source encounter.
- A separate billing fact containing one row per source billing record.
- Diagnosis and procedure bridge tables for many-to-many clinical associations.
- Provider assignment snapshots and evidence for historical department tracking.
- Persistent refresh-run and data-quality audit records.

This model preserves source identifiers, supports reconciliation and avoids multiplying billing amounts when encounters have multiple diagnoses or procedures.

The implementation was tested against three dataset scales: 1x, 4x and 12x. All three reporting refreshes completed successfully, and the four reporting queries passed their respective acceptance checks, with the final master acceptance run reporting all 12 stages passed, including Q03's frozen-golden comparison.

## 3. Evaluation of NoSQL

MongoDB could be appropriate for a different workload, such as storing patient questionnaires with highly variable fields where each questionnaire is primarily retrieved as a complete document.

However, that is an illustrative alternative workload, not an established requirement in the current HealthTech brief.

Using MongoDB for the current reporting workload would introduce:

- Another database platform to administer.
- Additional infrastructure and operational complexity.
- Cross-system data movement and reconciliation.
- More complicated consistency and refresh responsibilities.
- Additional skills and maintenance requirements.

A document database would not remove the need to define encounter, billing and reporting relationships correctly.

## 4. Performance evidence

The reporting benchmark used PostgreSQL 16.15, one warm-up, three measured repetitions and 63 measured executions.

At 12x dataset scale, the reporting query median execution times were:

| Reporting query | Median |
|---|---:|
| Q01 — Monthly encounters | 4.51 seconds |
| Q02 — Diagnosis/procedure combinations | 11.72 seconds |
| Q03 — Readmission rates, planned included | 5.83 seconds |
| Q04 — Monthly revenue, as recorded | 5.35 seconds |

The results show that PostgreSQL can execute the reporting workloads at substantially larger volumes, but Q02 and other expensive operations still require optimization.

The evidence does not establish that every query meets an unspecified production latency target. Nor does the reporting-only benchmark establish a direct before-and-after speedup over the clinical database.

## 5. Costs and trade-offs

Retaining PostgreSQL does not mean the reporting layer is free.

The organization must account for:

- Additional storage for reporting facts, dimensions and bridges.
- Scheduled refresh execution and monitoring.
- Database maintenance and statistics updates.
- Data-quality reconciliation.
- Engineering ownership and recovery procedures.
- Shared CPU, memory and disk resources if both schemas use the same PostgreSQL instance.

Logical schema separation protects the clinical schema from reporting-table changes, but does not provide independent hardware resources.

## 6. Final decision

**Decision: Retain PostgreSQL and continue with the separate reporting layer.**

This is the simplest approach that satisfies the present requirements and existing technology constraints.

MongoDB should only be reconsidered if HealthTech establishes a genuine document-oriented workload that benefits from its data model and justifies the additional operating cost.

The recommendation should be revisited if reporting growth, workload isolation requirements or measured performance demonstrate that the existing PostgreSQL infrastructure is no longer sufficient.

## 7. Evidence references

- `docs/reporting_model.md`
- `docs/measurement_report.md`
- `docs/data_findings.md`
- `docs/benchmark_contract.md`
- `docs/adr/ADR-001-reporting-grain.md`
- `docs/adr/ADR-002-diagnosis-procedure-bridge.md`
- `docs/adr/ADR-003-reporting-precomputation.md`
- `docs/adr/ADR-004-provider-department-history.md`
