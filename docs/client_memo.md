# HealthTech Analytics — Reporting Layer Delivery Memo

**To:** Dr Efua Mensah, Director of Clinical Informatics  
**From:** Data Engineering  
**Date:** 4 December 2026  
**Subject:** HealthTech reporting architecture, implementation results and recommendations

## Executive summary

The separate PostgreSQL reporting layer has been implemented and tested against the four reporting requirements.

The solution preserves the clinical source schema, introduces a dimensional reporting model, maintains provider-department history using recorded observations and evidence-bounded inference, and provides a transactional refresh process.

Testing was completed at 1x, 4x and 12x dataset scales.

The recommendation is to retain PostgreSQL, continue operating the reporting layer as a separately managed workload, and prioritize optimization of the most expensive analytical queries before production service-level commitments are made.

## 1. Problems identified in the clinical source

The original clinical database was designed for transactional recording rather than analytical reporting.

The investigation identified several important limitations:

1. **Missing enforced relationships:** The source tables have primary keys but no declared foreign-key constraints. Referential integrity must therefore be investigated and validated explicitly.

2. **Provider department history:** The source stores the provider's current department rather than a complete historical assignment record.

3. **Incomplete encounter department data:** Encounter department information was introduced partway through the extract, leaving earlier records without this attribute.

4. **Inconsistent diagnosis codes:** Manual-entry variations created 37 raw diagnosis codes requiring controlled mapping to 20 canonical codes.

5. **Billing reconciliation:** The investigation identified 311 orphan billing records out of 136,612 records, approximately 0.228%. Their financial materiality must be assessed separately.

6. **Specialty attribution:** Encounter specialty is a denormalized application-written attribute and is not automatically equivalent to a provider's historical specialty.

These limitations are preserved and documented rather than silently corrected.

## 2. Implemented architecture

The reporting layer resides in a separate PostgreSQL schema.

Its principal components are:

| Component | Purpose |
|---|---|
| dim_specialty | Specialty reference data |
| dim_department | Department and hospital reference data |
| dim_diagnosis | Canonical diagnosis codes |
| dim_procedure | Procedure reference data |
| dim_provider | Historical provider assignment versions |
| fact_encounter | One row per clinical encounter |
| fact_billing | One row per billing record |
| bridge_encounter_diagnosis | Encounter-to-diagnosis associations |
| bridge_encounter_procedure | Encounter-to-procedure associations |

Supporting relations retain provider assignment snapshots, historical evidence, refresh audit information and data-quality exceptions.

The design keeps clinical encounters and billing at separate grains to prevent financial amounts from being multiplied by multiple diagnosis or procedure associations.

## 3. Provider department history

Provider history is partially recoverable through recorded observations and evidence-bounded inference.

The investigation identified:

- 318 providers with captured assignment snapshots.
- 347 provider-department evidence records.
- 74,208 encounters with candidate assignment-inference evidence.
- 53.51% candidate evidence coverage across the 138,688 encounter baseline.

This 53.51% is an evidence-coverage measure, not a verified historical accuracy or recoverability percentage.

The implementation preserves original encounter department values, uses explicit provenance and confidence classifications, and leaves uncertain intervals unresolved.

Repeated switching and same-day conflicts are not converted into invented historical facts.

Future department and specialty changes should be captured continuously so that historical assignments become more reliable.

## 4. Reporting results

All three reporting databases were successfully refreshed.

| Dataset | Encounters | Billing records |
|---|---:|---:|
| 1x | 138,688 | 136,612 |
| 4x | 554,752 | 546,448 |
| 12x | 1,664,256 | 1,639,344 |

The four reporting requirements are addressed:

- **Q01:** Monthly encounter volumes and distinct patients by specialty and visit type.
- **Q02:** Diagnosis and procedure combinations, including primary-diagnosis measures.
- **Q03:** Thirty-day readmission rates by specialty, with planned-admission sensitivity.
- **Q04:** Monthly billing charges and recorded payments by specialty, with explicit duplicate-treatment scenarios.

The reports retain their documented business definitions and their respective limitations.

## 5. Performance results

The reporting benchmark was executed on PostgreSQL 16.15.

Methodology:
- Three dataset scales.
- One warm-up execution.
- Three measured repetitions.
- 63 measured executions.
- Median execution times used for comparison.

### Median execution times

| Query | 1x | 4x | 12x |
|---|---:|---:|---:|
| Q01 | 0.277 s | 1.321 s | 4.509 s |
| Q02 (0.001 support) | 1.295 s | 3.749 s | 11.723 s |
| Q03 (planned included) | 0.422 s | 1.907 s | 5.826 s |
| Q04 (as recorded) | 0.622 s | 1.095 s | 5.347 s |

The reporting model supports execution at the tested scales, but Q02 is the most expensive query at 12x.

Execution-plan analysis identified:

- Significant intermediate sorting and temporary storage in Q02.
- Join cardinality estimation problems and hash-operation memory pressure in Q03.
- Expensive aggregation and planner estimation issues in Q04.

The findings support further investigation of statistics, intermediate joins, sorting and aggregation strategies.

These measurements are reporting-layer timings, not a direct controlled before-and-after comparison against the clinical database.

## 6. Data quality and acceptance qualifications

The three reporting refreshes completed successfully, with successful reconciliation recorded in each database.

Q01, Q02, Q03 and Q04 reporting acceptance checks passed in the final master acceptance run. Q03's planned-included result also passed the frozen 1x golden comparison in that run. The acceptance log is retained under `dev_notes/evidence/final_acceptance/`.

The master acceptance run completed with 12 passed stages and zero failed stages. This is evidence from the supplied development environment and existing reporting databases, not a fresh-install or production-SLA guarantee.

Financial reporting also remains subject to confirmation of the organization's revenue-recognition rules, currency assumptions and treatment of suspected duplicate billing records.

## 7. Recommendations

I recommend the following actions:

1. Retain PostgreSQL and continue using the separate reporting schema.
2. Keep the clinical schema unchanged.
3. Preserve the Q03 frozen-golden comparison in regression testing.
4. Prioritize Q02 performance investigation.
5. Establish an agreed reporting latency budget and refresh schedule.
6. Confirm financial definitions with Finance before treating reporting amounts as recognized revenue.
7. Continue collecting provider-department and specialty changes as timestamped observations.
8. Introduce automated refresh monitoring and data-quality alerts.
9. Restrict reporting access through dedicated read-only roles.
10. Repeat performance and reconciliation checks after material query or infrastructure changes.

## 8. Outstanding limitations

The implementation does not establish:

- Verified historical provider-department accuracy where source evidence is absent.
- Independent hardware resource isolation between clinical and reporting workloads.
- Production concurrency or contractual SLA compliance.
- Financial materiality of orphan billing records.
- Confirmed revenue-recognition policy.
- Production concurrency, contractual SLA compliance and fresh-environment reproducibility.

These should remain explicit operational and acceptance considerations.

## 9. Conclusion

The engagement has delivered a documented PostgreSQL reporting architecture, implemented facts, dimensions and bridges, a provider-history strategy, transactional refresh logic, and measured reporting performance at three dataset scales.

The design provides a foundation for leadership reporting without modifying the clinical source schema.

The next stage should focus on improving expensive analytical workloads, validating the deployment in a clean environment, and establishing operational monitoring and agreed service expectations.

**Submitted for review and approval.**