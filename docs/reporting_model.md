# HealthTech Reporting Model

## Document control

- Date: 2026-12-04
- Phase: 04 — Reporting model
- Status: Implemented and validated in the supplied development environment; production deployment remains subject to operational approval
- Database: PostgreSQL 16.15
- Reporting schema: reporting
- Decision references: D-MODEL-01 through D-MODEL-05

## 1. Purpose and scope

Build an analytical reporting layer that answers:

1. Monthly encounter volume and distinct patients by
   specialty and visit type.
2. Common diagnosis and procedure combinations.
3. Thirty-day readmission rates by specialty.
4. Monthly financial amounts by specialty.

The clinical schema remains unchanged.

The reporting layer uses detailed facts, dimensions and
bridges, with selective precomputation justified by
measured query performance.

All four headline reports use recorded encounter specialty
rather than reconstructed provider department assignments.

## 2. Architecture

- Separate reporting schema on existing PostgreSQL infrastructure.
- Batch refresh outside normal operational hours.
- Read-only access to clinical source relations.
- Transactional publication of reporting data.
- Separate administrative, refresh and reporting-reader roles.
- Preserve source identifiers and unresolved records.
- Do not copy unnecessary patient demographics.

Logical schema isolation does not provide independent CPU,
memory, disk or I/O resources.

## 3. Modelling conventions

- Source natural identifiers use INTEGER.
- Provider versions and refresh identifiers use BIGINT.
- Clinical dates use DATE.
- Snapshot and operational timestamps use TIMESTAMPTZ.
- Provider reporting validity uses half-open DATE intervals.
- Snapshot timestamps are converted to UTC dates explicitly.
- Financial amounts use exact NUMERIC.
- Missing values remain NULL.
- Raw source identifiers are retained separately from
  resolved foreign keys where necessary.
- Provider-version identifiers are internal and may change
  during transactional rebuilds.

PK = primary key.
FK = foreign key.
NN = NOT NULL.
UQ = unique constraint.
Columns are nullable unless otherwise constrained.

## 4. Dimension contracts

### 4.1 dim_specialty

Grain: one source specialty.

| Column | Type | Constraint |
|---|---|---|
| specialty_id | INTEGER | PK |
| specialty_name | TEXT | Nullable |

### 4.2 dim_department

Grain: one source department.

| Column | Type | Constraint |
|---|---|---|
| department_id | INTEGER | PK |
| department_name | TEXT | Nullable |
| hospital_id | INTEGER | Nullable |
| hospital_name | TEXT | Nullable |

Hospital attributes remain in the department dimension.

### 4.3 dim_diagnosis

Grain: one canonical diagnosis code.

| Column | Type | Constraint |
|---|---|---|
| icd10_code | TEXT | PK |
| icd10_description | TEXT | Nullable |

Canonical codes are determined by a controlled mapping.

### 4.4 dim_procedure

Grain: one procedure code.

| Column | Type | Constraint |
|---|---|---|
| cpt_code | TEXT | PK |
| cpt_description | TEXT | Nullable |

### 4.5 dim_provider

Grain: one resolved or inferred provider version.

| Column | Type | Constraint |
|---|---|---|
| provider_version_id | BIGINT | PK |
| provider_id | INTEGER | NN |
| department_id | INTEGER | Nullable FK |
| specialty_id | INTEGER | Nullable FK |
| valid_from | DATE | NN |
| valid_to | DATE | Nullable |
| provenance | TEXT | NN, CHECK |
| confidence | TEXT | NN, CHECK |

Department references dim_department.
Specialty references dim_specialty.

Integrity rules:

- valid_to must exceed valid_from when present.
- No overlapping validity intervals for a provider.
- At most one open-ended version per provider.
- Unique pair of provider_version_id and provider_id.
- Use btree_gist and a daterange exclusion constraint.
- Use a partial unique index for open-ended versions.
- Historical specialty remains unknown where unsupported.

Provenance domain:

- recorded_observation
- recorded_snapshot
- inferred_backward (reserved, not populated by default)

Confidence domain:

- moderate
- low
- unknown
- recorded

Recorded confidence describes direct source observation,
not independently verified organizational accuracy.

## 5. Fact contracts

### 5.1 fact_encounter

Grain: exactly one source encounter.

| Column | Type | Constraint |
|---|---|---|
| encounter_id | INTEGER | PK |
| patient_id | INTEGER | Nullable |
| patient_matched | BOOLEAN | NN |
| provider_id | INTEGER | Raw identifier |
| provider_version_id | BIGINT | Nullable FK |
| source_specialty_id | INTEGER | Raw identifier |
| specialty_id | INTEGER | Nullable FK |
| source_department_id | INTEGER | Raw identifier |
| department_id | INTEGER | Nullable FK |
| encounter_specialty_status | TEXT | NN, CHECK |
| specialty_comparison | TEXT | NN, CHECK |
| encounter_department_status | TEXT | NN, CHECK |
| visit_type | TEXT | Nullable |
| admission_date | DATE | Nullable |
| discharge_date | DATE | Nullable |
| admission_source | TEXT | Nullable |
| discharge_disposition | TEXT | Nullable |

Integrity rules:

- Matched patients must have a non-null patient_id.
- Resolved specialty must equal its raw source identifier.
- Resolved department must equal its raw source identifier.
- Use null-safe comparisons in CHECK constraints.
- A resolved provider version must belong to the same
  provider as the encounter's raw provider identifier.
- Use a composite FK for provider-version ownership.
- Preserve invalid clinical dates for eligibility filtering.

Encounter specialty and department status domains:

- recorded
- missing
- unmapped

Specialty comparison domain:

- agrees
- differs
- unavailable

Specialty comparison uses the provider source record at
refresh time. It is not verified historical attribution.

Provider department status is exposed through a reporting
view using resolved version provenance and historical
evidence classification:

- recorded_observation
- recorded_snapshot
- unresolved
- unknown

The encounter department and provider assignment department
are separate concepts.

### 5.2 fact_billing

Grain: exactly one source billing record.

| Column | Type | Constraint |
|---|---|---|
| billing_id | INTEGER | PK |
| source_encounter_id | INTEGER | Nullable |
| encounter_id | INTEGER | Nullable FK |
| charge_amount | NUMERIC(12,2) | NN |
| paid_amount | NUMERIC(12,2) | NN |
| payer_type | TEXT | Nullable |
| billed_at | DATE | NN |
| payment_status | TEXT | Nullable |
| is_duplicate_candidate | BOOLEAN | NN |

Resolved encounter_id references fact_encounter.

A resolved encounter identifier must equal the source
identifier using a null-safe CHECK.

Duplicate candidate identifies excess records in identical
non-ID payload groups. The lowest billing_id is retained
as the representative.

All source billing records remain present.

Do not reject negative charges, overpayments or inconsistent
payment statuses.

If future extracts violate mandatory financial fields,
fail the refresh explicitly rather than silently omit rows.

## 6. Bridge contracts

### 6.1 bridge_encounter_diagnosis

Grain: one encounter and canonical diagnosis pair.

| Column | Type | Constraint |
|---|---|---|
| encounter_id | INTEGER | Composite PK, FK |
| icd10_code | TEXT | Composite PK, FK |
| is_primary | BOOLEAN | NN |
| source_row_count | BIGINT | NN, positive |

References fact_encounter and dim_diagnosis.

Aggregate repeated canonical pairs using BOOL_OR(is_primary).
Preserve source row counts for reconciliation.

Missing primary flags require an explicit quality policy.
Do not silently convert unknown primary status to false.

### 6.2 bridge_encounter_procedure

Grain: one encounter and procedure code pair.

| Column | Type | Constraint |
|---|---|---|
| encounter_id | INTEGER | Composite PK, FK |
| cpt_code | TEXT | Composite PK, FK |
| source_row_count | BIGINT | NN, positive |

References fact_encounter and dim_procedure.

Orphan or unmapped bridge records are excluded explicitly
and reconciled against distinct excluded source records.

## 7. Historical provider department policy

### 7.1 Evidence

Total encounters: 138688.

- Recorded encounter department: 81254 (58.59%).
- Missing encounter department: 57434 (41.41%).
- Recorded department with unmatched provider: 148.
- Recorded department with matched provider: 81106.

Department coverage is absent from September 2024 through
June 2025 and complete from July 2025 through August 2026.

| Evidence pattern | Providers | Encounters |
|---|---:|---:|
| Single observed department | 289 | 73719 |
| Single chronological transition | 2 | 489 |
| Repeated switching | 7 | 1706 |
| Same-day conflict | 20 | 5192 |
| Total | 318 | 81106 |

Candidate assignment-inference evidence covers 74208
encounters (53.51% of all encounters).

This is not a verified historical assignment accuracy
or recoverability percentage.

No independent historical assignment records are available.

### 7.2 Default policy: B1

Use evidence-bounded historical inference.

- Preserve original encounter departments.
- Infer assignments only within supported observation bounds.
- Leave uncertain transition intervals unresolved.
- Leave repeated switching and same-day conflicts unresolved.
- Do not extend assignments before available evidence.
- Do not substitute current departments for missing history.
- Do not invent historical specialty assignments.

### 7.3 Alternative scenario: B2

Qualified backward extension is a separate analytical scenario.

Eligibility requires:

- Stable observed provider department.
- Agreement with the current department.
- Compliance with recorded hire-date boundaries.
- Explicit inferred_backward provenance.

B2 is not populated in the default provider dimension.

If implemented, use a separate analytical relation.
Measure additional coverage and report sensitivity.

Actual historical assignment error cannot be measured
without independent ground truth.

### 7.4 Future tracking

Capture changes in provider department and specialty.

Preserve exact snapshot observation timestamps.

Derived reporting versions use UTC calendar dates.
Multiple conflicting assignments captured on the same
calendar day make that day's assignment unresolved.

Snapshot dates establish when changes were observed,
not necessarily when organizational transfers occurred.

## 8. Supporting relation contracts

### 8.1 provider_assignment_snapshot

Grain: one captured provider attribute change.

| Column | Type | Constraint |
|---|---|---|
| provider_id | INTEGER | Composite PK |
| observed_at | TIMESTAMPTZ | Composite PK |
| department_id | INTEGER | Raw identifier |
| specialty_id | INTEGER | Raw identifier |
| refresh_run_id | BIGINT | NN, FK |

References refresh_run.

Persistent, append-only business-history relation.

Refresh role receives SELECT and INSERT only.
It must not own the table or inherit destructive privileges.

Capture changes using IS DISTINCT FROM.

Initial refresh seeds 318 providers per workload database.
An unchanged second refresh adds no snapshots.

Snapshots are inserted inside the refresh transaction.
Rolled-back refreshes leave no new snapshots.

Include snapshots in backups. They cannot be reconstructed
from the current clinical provider table.

### 8.2 provider_department_evidence

Grain: one provider and observed department pair.

| Column | Type | Constraint |
|---|---|---|
| provider_id | INTEGER | Composite PK |
| department_id | INTEGER | Composite PK, FK |
| first_observed_date | DATE | NN |
| last_observed_date | DATE | NN |
| observed_encounters | BIGINT | NN, positive |
| observed_days | INTEGER | NN, positive |
| evidence_pattern | TEXT | NN, CHECK |
| conflicting_days | INTEGER | NN, non-negative |
| confidence | TEXT | NN, CHECK |

Evidence pattern domain:

- single_department
- single_transition
- repeated_switching
- same_day_conflict

Confidence domain follows dim_provider.

First observation must not follow the last observation.

Provider-level classifications are deliberately
denormalized in this rebuildable relation.
Refresh validation must verify their consistency.

### 8.3 diagnosis_code_map

Grain: one raw diagnosis code mapping.

| Column | Type | Constraint |
|---|---|---|
| raw_code | TEXT | PK |
| canonical_code | TEXT | NN, FK |
| mapping_reason | TEXT | NN |
| source_row_count | BIGINT | NN, non-negative |

Canonical code references dim_diagnosis.

Seed mapping rules from a version-controlled file.
Recalculate affected source counts during refresh.

Every distinct raw code must be mapped or explicitly
recorded as an exception.

Do not automatically merge unfamiliar codes by removing
punctuation.

### 8.4 refresh_run

Grain: one refresh attempt.

| Column | Type | Constraint |
|---|---|---|
| refresh_run_id | BIGINT | PK |
| started_at | TIMESTAMPTZ | NN |
| completed_at | TIMESTAMPTZ | Nullable |
| observation_cutoff | DATE | NN |
| status | TEXT | NN, CHECK |
| source_counts | JSONB | Nullable |
| loaded_counts | JSONB | Nullable |
| exception_counts | JSONB | Nullable |
| reconciliation_passed | BOOLEAN | Nullable |
| error_message | TEXT | Nullable |

Status domain:

- pending
- running
- succeeded
- failed
- skipped_locked
- abandoned

Persistent operational audit relation.

A partial unique index permits only one running row.

Unknown or uncalculated counts remain NULL, not zero.

### 8.5 data_quality_exception

Grain: one quality issue for one source record.

| Column | Type | Constraint |
|---|---|---|
| source_table | TEXT | Composite PK |
| source_record_id | INTEGER | Composite PK |
| exception_code | TEXT | Composite PK |
| disposition | TEXT | NN, CHECK |
| details | JSONB | Nullable |

Disposition domain:

- retained
- collapsed
- excluded

Rebuildable and derived automatically.
No manual exception resolution is supported.

Exception entries are references, not additional fact rows.
A record can have multiple exceptions.

## 9. Refresh transaction contract

Use a driver script with explicit transaction management.

T1:
Register attempt as pending and commit.

Acquire a session-level advisory lock.

If lock is unavailable:
Record skipped_locked, commit and exit.

T2:
After acquiring the lock, mark stale running attempts
abandoned and mark the current attempt running.

T3:
Load reporting relations, capture snapshots, reconcile
and mark success in one atomic transaction.

T4:
On failure, roll back T3 and record failed status in a
separate transaction using available diagnostic counts.

Release the advisory lock after final outcome recording.

A stale running attempt is abandoned only when another
driver acquires the same advisory lock.

All refresh writers must follow the locking protocol.

Pending attempts abandoned before lock acquisition require
a separate audit cleanup policy.

## 10. Persistence and recovery

Persistent:

- provider_assignment_snapshot
- refresh_run
- Version-controlled normalization rules

Rebuildable:

- Dimensions
- Facts
- Bridges
- Provider department evidence
- Data quality exceptions
- Normalization impact counts
- Implemented summaries

Rebuild provider versions and dependent facts atomically.

Provider-version keys need not survive a rebuild.

Include persistent business and operational history in
reporting-layer backups and recovery verification.

## 11. Conditional summary contracts

Do not implement summaries before detail-only measurement.

| Report | Grain | Policy representation |
|---|---|---|
| Q01 | Month, specialty, visit type | Matched and referenced patient counts |
| Q02 | Canonical diagnosis, procedure | Paired all-diagnosis and primary counts |
| Q03 | Specialty plus network | Paired eligibility and return counts |
| Q04 | Billing month, specialty | Paired financial policy amounts |

Q01 distinct patient counts are non-additive.

Q02 retains eligible population and marginal counts.
Calculate support, lift and rankings from stored counts.

Q03 results must be associated with the observation cutoff.
Changing the cutoff requires recalculation.

Q04 preserves as-recorded and duplicate-excluded policies.

## 12. Expected acceptance counts

| Relation or metric | Factor 1 | Factor 4 | Factor 12 |
|---|---:|---:|---:|
| Specialty dimension | 12 | 12 | 12 |
| Department dimension | 33 | 33 | 33 |
| Diagnosis dimension | 20 | 20 | 20 |
| Procedure dimension | 15 | 15 | 15 |
| Initial snapshots | 318 | 318 | 318 |
| Encounter fact | 138688 | 554752 | 1664256 |
| Billing fact | 136612 | 546448 | 1639344 |
| Diagnosis bridge | 253512 | 1014048 | 3042144 |
| Procedure bridge | 126377 | 505508 | 1516524 |
| Unmatched provider encounters | 240 | 960 | 2880 |
| Unmatched patient encounters | 95 | 380 | 1140 |
| Orphan billing records | 311 | 1244 | 3732 |
| Excess diagnosis rows | 2100 | 8400 | 25200 |
| Excess billing duplicate candidates | 420 | 1680 | 5040 |
| Missing encounter departments | 57434 | 229736 | 689208 |
| Candidate Q01 summary | 864 | 864 | 864 |
| Candidate Q02 summary | 300 | 300 | 300 |
| Candidate Q03 summary | 13 | 13 | 13 |
| Candidate Q04 summary | 312 | 312 | 312 |

Provider-version and exception relation counts are determined
by implemented resolution rules.

Summary counts assume the frozen report definitions and
paired policy columns.

## 13. Reconciliation requirements

- Source encounter rows equal encounter fact rows.
- Source billing rows equal billing fact rows.
- Diagnosis source rows equal bridge source-row counts
  plus distinct excluded diagnosis records.
- Procedure source rows equal bridge source-row counts
  plus distinct excluded procedure records.
- Source financial totals equal fact financial totals
  using exact NUMERIC equality.
- Snapshot growth equals newly detected attribute changes.
- Summary results equal corresponding detailed results.
- Final Q01-Q04 outputs match validated baseline results.

Do not count retained exceptions as excluded records.

## 14. Verified source preflight

Date: 2026-12-04
Database: healthtech
Status: PASS

Diagnostic:
sql/diagnostics/reporting_contract_preflight.sql

| Metric | Actual |
|---|---:|
| Billing rows | 136612 |
| Missing charge amounts | 0 |
| Missing paid amounts | 0 |
| Missing billed dates | 0 |
| Diagnosis rows | 255612 |
| Missing primary flags | 0 |
| Diagnosis missing encounter identifiers | 0 |
| Diagnosis orphan encounters | 0 |
| Missing diagnosis codes | 0 |
| Procedure rows | 126377 |
| Procedure missing encounter identifiers | 0 |
| Procedure orphan encounters | 0 |
| Missing procedure codes | 0 |
| Raw diagnosis codes | 37 |
| Candidate canonical codes | 20 |
| Diagnosis equivalence groups | 17 |
| Conflicting description groups | 0 |
| Distinct procedure codes | 15 |
| Distinct procedure code-description pairs | 15 |

Exact factor-1 financial targets:

- Charges: 265274207.01
- Recorded payments: 183612932.65
- Difference: 81661274.36

Diagnosis reconciliation:

255612 source rows = 253512 bridge rows
                   + 2100 collapsed excess rows.

Normalization counts are supported by the preflight grouping
query and previous Q02 validation. Candidate equivalence
does not authorize arbitrary future code normalization.

## 15. Change accommodation

A patient dimension is omitted because current reports
require only patient identifiers and matching status.

A date dimension is omitted because current reports can
use existing clinical dates.

Add a date dimension when fiscal periods, holidays or
other business calendar attributes become necessary.

This is an additive change using existing fact dates.

Additional financial and clinical reporting requirements
may justify new dimensions or detailed facts.

## 16. Performance strategy

Measure detail-only reporting queries before precomputation.

Engineering targets:

- Default factor-4 warm median: <= 2 seconds.
- Stress factor-12 warm median: <= 5 seconds.
- Stress restart-cold execution: <= 10 seconds.

These are engineering targets, not contractual SLAs.

4.10A:
Measure detail-only queries at default and stress scale.

4.10B:
Introduce selective precomputation only where justified.

Compare correctness, latency, refresh duration and storage.

## 17. Limitations and outstanding verification

- Historical organizational assignment accuracy is unknown.
- Snapshots cannot capture changes between observations.
- Date-grain encounters cannot resolve intraday transfers.
- Logical schema isolation shares physical resources.
- Replicated workloads do not represent independent patients.
- Currency and recognized revenue definitions remain unconfirmed.
- btree_gist availability must be verified.
- Exact mapping seed must be constructed and validated.
- Refresh roles and transaction handling require testing.
- Pending-attempt cleanup requires implementation policy.
- ERDs, DDL and refresh implementation remain pending.

## 18. Evidence references

- sql/diagnostics/provider_history_coverage.sql
- sql/diagnostics/provider_history_consistency.sql
- sql/diagnostics/provider_history_transitions.sql
- sql/diagnostics/reporting_contract_preflight.sql
- sql/baseline/q02_diagnosis_procedure_combinations.sql
- tests/sql/q02_reference_marginals.sql
- tests/validate_q02.py
- docs/data_findings.md
- docs/measurement_report.md
