# HealthTech — Source Data Diagnosis

Date: 2026-12-03
Status: Factor-1 diagnosis complete
Scope: Supplied clinical extract

## 1. Executive summary

The source supports all four requested reporting questions,
subject to explicit reporting definitions and quality controls.

The most consequential finding is readmission definition
sensitivity. The baseline headline includes planned index
discharges: the network rate is 8.16%. Excluding planned
indexes reduces it to 5.94% and Oncology from 22.40%
to 6.20%. Same-day returns and expired index discharges
are excluded from the headline.

Financial reporting must distinguish recorded charges from
recorded payments. Payment status poorly discriminates actual
settlement, while suspected duplicate bills and orphan
references require reconciliation.

Historical provider department assignment remains a separate
compliance concern. Encounter department coverage is 58.59%,
but historical assignment recoverability has not been established.

The original clinical schema and supplied resources were
preserved throughout the investigation.

## 2. Scope and reconciliation

The extract contains 24 months of encounter activity,
from September 2024 through August 2026.

| Source table | Records |
|---|---:|
| Specialties | 12 |
| Departments | 33 |
| Providers | 318 |
| Patients | 40,520 |
| Encounters | 138,688 |
| Diagnoses | 255,612 |
| Procedures | 126,377 |
| Billing | 136,612 |
| Total | 698,172 |

### Reporting population reconciliation

| Population | Records | Explanation |
|---|---:|---|
| Q01 source encounters | 138,688 | All encounters retained |
| Encounters with matched patients | 138,593 | 95 orphan patient references |
| Q02 encounters with diagnosis and procedure | 84,536 | Eligible combination population |
| Q03 inpatient encounters | 29,470 | Initial inpatient population |
| Q03 valid inpatient chronology | 28,979 | Excludes 450 missing and 41 invalid discharge dates |
| Q03 valid chronology and matched patient | 28,956 | Excludes another 23 unmatched encounters |
| Q03 complete 30-day follow-up | 27,815 | Excludes 1,141 incomplete observation windows |
| Q03 eligible headline indexes | 27,250 | Excludes 565 expired index discharges |
| Q03 planned indexes excluded | 25,554 | Removes 1,696 planned indexes |
| Q04 source billing records | 136,612 | All recorded bills retained |
| Q04 matched billing records | 136,301 | Attributed through encounters |
| Q04 orphan billing records | 311 | Explicit Unattributed category |
| Q04 hypothetical deduplicated records | 136,192 | Removes 420 suspected excess copies |

Distinct patient counts are non-additive across reporting
groups. Encounter counts, patient counts and billing records
must not be treated as interchangeable units.

## 3. Ranking method

Findings are ranked by raw business impact, considering:

1. Whether the finding changes an actionable client number.
2. Magnitude of the effect in money or rate.
3. Whether the effect is visible or silent.
4. Remaining risk after baseline controls.

Residual impact describes what remains after the baseline
controls. It does not independently determine the ordering.

Compliance and structural findings are assessed separately.

## 4. Ranked reporting risks

Detection paths below are relative to sql/diagnostics/
unless otherwise specified.

| Rank | ID | Type | Finding and detection | Raw impact | Baseline control | Residual impact |
|---:|---|---|---|---|---|---|
| 1 | F06 | Definition sensitivity | Readmission definitions; q03_sensitivity_analysis.sql and tests/golden/q03_factor1.csv | Network 8.16% to 5.94%; Oncology 22.40% to 6.20% when planned indexes are excluded | Explicit denominator, cutoff and planned-index switch | High: clinical definition requires approval |
| 2 | F13 | Unreliable field; semantics unconfirmed | Payment status; q04_financial_integrity.sql and final_population_checks.sql | 36,256 of 54,052 positive-charge paid-labelled bills are unpaid or partially paid (67.08%) | Use monetary amounts independently of status | Low for Q04 arithmetic; high for status-based reporting |
| 3 | F07 | Defect and measurement limitation | Discharge dates; q03_initial_profile.sql and final_population_checks.sql | 450 missing and 41 invalid inpatient dates (1.67%); all visits: 565 missing and 180 invalid; hypothetical rate bounds 8.07%-9.18% | Valid chronology and complete observation required | Medium-high: exclusions may bias comparisons |
| 4 | F03 | Unconfirmed anomaly | Exact billing payload duplicates; q04_financial_integrity.sql | 420 suspected excess copies; 872,820.60 charges and 596,784.22 payments | Preserve recorded bills; optional hypothetical deduplication | Medium: transaction legitimacy unconfirmed |
| 5 | F08 | Standardization defect | Diagnosis code variants; q02_code_equivalence.sql and q02_normalized_comparison.sql | 37 raw codes become 20 normalized keys; 555 combinations become 300 | Normalize known equivalent representations | Low: future mappings require governance |
| 6 | F04 | Referential defect | Orphan billing; q04_attribution_temporal_checks.sql | 311 bills, 636,177.56 charges, zero payments | Retain in Unattributed category | Medium: specialty attribution unresolved |
| 7 | F05 | Definition sensitivity | Specialty attribution; q01_reference_integrity.sql, q04_attribution_temporal_checks.sql and final_reconciliation.sql | 1,397 conflicting encounters; 1,369 billed encounters and 1,373 bills; one-sided cell-level redistribution 1,644,677.29 (0.62%); named cells change by over 5% | Consistent encounter-specialty attribution | Medium: authoritative attribution unconfirmed |
| 8 | F10 | Unconfirmed anomaly | Multiple distinct primary diagnoses; q02_final_checks.sql | 362 encounters, approximately 0.26% of all encounters | All diagnoses headline; primary-only supplementary | Low-medium: clinical primary designation unresolved |
| 9 | F09 | Repeated-record anomaly | Diagnosis repetition; q02_extended_checks.sql and q02_final_checks.sql | 2,100 excess diagnosis records; 1,892 excess combination counts (0.8047%) | Distinct encounter-code counting | Low: measured combination inflation neutralized |
| 10 | F12 | Referential defect | Orphan providers; q01_reference_integrity.sql, q04_financial_integrity.sql and final_reconciliation.sql | 240 encounters, including 6 without bills; 234 billed encounters and 234 bills with 358,452.90 charges | Encounter specialty retained independently | Low for required specialty reports; provider attribution unresolved |
| 11 | F11 | Referential defect | Orphan patients; q01_reference_integrity.sql and final_reconciliation.sql | 95 encounters involving 92 unmatched patient identifiers | Retain encounter volume; exclude unmatched patients from matched distinct counts and readmission indexes | Low for volume; unresolved patient identity |

## 5. Supplementary findings

These supplementary findings are ordered by decision
relevance and measured effect. Their ordering is separate
from the principal reporting-risk ranking.

| ID | Type | Finding and detection | Raw impact | Control and residual impact |
|---|---|---|---|---|
| F17 | Measurement limitation | Billing dates; q04_financial_integrity.sql | All 136,301 matched bills have billed_at equal to admission date | Use recorded billing month; actual billing lag and payment timing unknown |
| F20 | Measurement limitation | Combination coverage; q02_extended_checks.sql and final_population_checks.sql | 84,536 of 135,882 diagnosed encounters have procedures (62.21%); 60.95% of all encounters | Explicit eligible population; generalization remains limited |
| F19 | Unconfirmed temporal anomaly | Expired discharges; q03_temporal_analysis.sql and q03_sensitivity_analysis.sql | 187 of 565 expired inpatient indexes have any return within days 1-30 (33.10%); 28 have inpatient returns (4.96%) | Exclude expired index discharges; underlying patient history unresolved |
| F15 | Unconfirmed anomaly | Negative charges; q04_financial_integrity.sql | 141 records totalling -297,981.30 | Preserve signed values; credit or adjustment meaning unconfirmed |
| F16 | Unconfirmed anomaly | Overpayments; q04_financial_integrity.sql | 436 positive-charge bills; payments exceed charges by 255,432.58 | Preserve amounts without capping; explanation required |
| F18 | Measurement limitation | Missing associated activity; final_population_checks.sql | 2,806 encounters have no diagnosis, procedure or bill | Retain encounter counts; completeness unresolved |

## 6. Compliance and structural findings

| ID | Type | Finding and detection | Raw impact | Residual impact |
|---|---|---|---|---|
| F02 | Measurement limitation | Historical provider department assignment; source schema and brief | Current assignment stored without dated historical versions; history described as partly recoverable | High compliance concern; recoverability fraction pending |
| F01 | Capture limitation | Department coverage; final_population_checks.sql | 57,434 NULL departments, zero unmatched non-null departments, 81,254 matched (58.59%) | Low for required specialty reports; high for historical departmental reporting |
| F14 | Structural | Constraint inventory; source_constraint_audit.sql | Eight primary keys, eight corresponding unique indexes and no other indexes, zero foreign keys, zero additional uniqueness rules, zero explicit business-rule checks, 42 nullable columns | Reporting controls mitigate observed defects but do not prevent future source defects |

Missing foreign keys permit orphan references. Missing
business-key uniqueness permits repeated business payloads
with different primary keys.

These are structural weaknesses, not proof of the exact
operational cause of every observed defect.

The 420 suspected duplicate billing copies have distinct
billing identifiers. Their legitimacy cannot be established
from the supplied billing fields alone.

### Historical recovery approach

Encounter department coverage is not equivalent to historical
provider assignment coverage.

The next design phase must investigate dated provider and
department observations, conflicts, possible change intervals
and evidence coverage.

Encounter department may describe service location rather
than employment assignment. This semantic distinction must
be established before inferring transfers.

Confidence classifications:

- High: authoritative dated assignment evidence.
- Medium: consistent observations with supporting semantics.
- Low: conflicting or ambiguous observations.
- Unknown: absent evidence or unresolved provider identity.

No historical assignment percentage is claimed at this stage.

## 7. Supporting clinical evidence

### Readmission definition sensitivity

| Definition | Numerator | Denominator | Rate |
|---|---:|---:|---:|
| Any index, any return | 31,749 | 129,683 | 24.4820% |
| Inpatient index, any return | 8,408 | 27,250 | 30.8550% |
| Inpatient index, inpatient return | 2,223 | 27,250 | 8.1578% |
| Inpatient index and return, excluding planned indexes | 1,517 | 25,554 | 5.9364% |

Headline eligibility requires a matched patient, valid
discharge chronology, non-expired index disposition and
complete 30-day follow-up.

The default headline includes planned index discharges.
Returns occur on days 1-30 after discharge; day zero is
excluded. Expired index discharges are excluded.

Observation cutoff: 2026-08-31.

The headline is 2,223/27,250 (8.1578%).
The adjacent planned-index exclusion sensitivity is
1,517/25,554 (5.9364%).

Oncology changes from 822/3,669 (22.4039%, rank 1)
to 169/2,724 (6.2041%, rank 4) when planned index
discharges are excluded.

This is a definition sensitivity, not proof of poor care.
Excluding planned index discharges is not equivalent to
identifying and excluding planned return events.

Dividing the excluded-index numerator by the original
denominator gives 1,517/27,250 = 5.57%. This is a
hypothetical fixed-denominator calculation, not a
measured planned-return exclusion rate. The extract
does not establish that the 706 removed qualifying
indexes correspond to planned return events.

Source: tests/golden/q03_factor1.csv, specialty_id 108,
and q03_sensitivity_analysis.sql.

### Missing discharge sensitivity

Among 29,470 inpatient encounters, 450 have missing
discharge dates and 41 have invalid chronology.
Together these affect 491 inpatient encounters (1.67%).

Across all visit types, the 565 missing and 180 invalid
discharge dates are mutually exclusive. There are no missing admission dates.

Missing discharge dates include 450 inpatient and
115 non-inpatient encounters.

Of 312 earlier inpatient missing-discharge records,
five have expired dispositions and none has an unmatched
patient. This leaves 307 hypothetical indexes.

Adding these hypothetical indexes produces bounds of:

- Lower: 2,223/27,557 = 8.0669%.
- Upper: 2,530/27,557 = 9.1810%.

These are hypothetical sensitivity bounds, not confidence
intervals. The actual missing discharge dates are unknown.

Missing dates near the extract cutoff may represent open
stays, but this explanation is not confirmed.

### Diagnosis and procedure coverage

| Coverage | Encounters |
|---|---:|
| Diagnosis, procedure and bill | 84,536 |
| Diagnosis and bill only | 51,346 |
| None of the three | 2,806 |
| Total | 138,688 |

Naive combination counting produces 237,018 counts.
Distinct encounter-code counting produces 235,126.

The difference is 1,892 counts across 384 combinations.
The baseline neutralizes this measured inflation.

Code normalization consolidates known equivalent diagnosis
representations without discarding the source values.

## 8. Supporting financial evidence

Currency is not established by the supplied extract.
All amounts below are recorded monetary units.

### Network reconciliation

| Measure | Amount |
|---|---:|
| Recorded charges | 265,274,207.01 |
| Recorded payments | 183,612,932.65 |
| Charge-payment difference | 81,661,274.36 |
| Attributed charges | 264,638,029.45 |
| Unattributed charges | 636,177.56 |
| Hypothetical deduplicated charges | 264,401,386.41 |
| Hypothetical deduplicated payments | 183,016,148.43 |

The charge-payment difference is not established debt.
Recorded payments are not necessarily cash received during
the reported billing month.

Neither measure is confirmed recognized revenue.

### Settlement by recorded status

Positive-charge bills only.

| Status | Population | Fully paid | Partial | Unpaid | Overpaid |
|---|---:|---:|---:|---:|---:|
| Outstanding | 27,422 | 9,004 | 13,546 | 4,858 | 14 |
| Paid | 54,052 | 17,759 | 27,209 | 9,047 | 37 |
| Partially paid | 27,911 | 8,910 | 14,069 | 4,570 | 362 |
| Written off | 27,086 | 8,923 | 13,599 | 4,541 | 23 |

Across statuses, approximately 32%-33% are fully paid,
49%-50% partially paid and 16%-18% unpaid.

Recorded status therefore provides little discrimination
between the principal amount-based settlement categories.

The paid-labelled positive-charge population contains
36,256 unpaid or partially paid bills (67.08%).

Of 436 positive-charge overpayments, 362 (83.03%)
are recorded with partially_paid status.

The intended status semantics require finance confirmation.

### Specialty attribution

Encounter and current-provider specialties disagree on
1,397 encounters.

Of these 1,397 encounters, 28 have no bill and 1,369
have at least one bill. Four additional bills produce
1,373 billing records carrying 2,821,752.55 in charges.

Separately, 240 encounters have unmatched providers.
Six have no bill; the remaining 234 have exactly one
bill each, carrying 358,452.90 in charges.

Source: final_reconciliation.sql, Section 1.

Switching attribution produces:

- Sum of absolute cell charge changes: 3,289,354.58.
- One-sided cell-level redistribution: 1,644,677.29.
- Share of network charges: approximately 0.62%.
- Network charge difference: zero.

One-sided redistribution is half the sum of absolute
cell differences after within-cell offsets. It measures
movement from losing cells to gaining cells, not the
value of every individually reassigned bill.

The 234 bills linked to unmatched providers move into
Unattributed under provider-based attribution. Their
full-period charges total 358,452.90.

The original orphan billing charges of 636,177.56 remain
Unattributed under both attribution methods.

Examples:

- Paediatrics, January 2025: -4.48%.
- Emergency Medicine, January 2025: +5.35%.
- Obstetrics and Gynaecology, February 2025: +5.19%.
- Unattributed, July 2026: +139.29%.

These are observed examples, not global percentage maxima.
The July 2026 Unattributed increase is a monthly cell
effect, not the percentage change for the full period.

## 9. Baseline reporting decisions

| Query | Definition |
|---|---|
| Q01 | Admission month, encounter specialty and visit type; matched distinct patients with unmatched counts disclosed |
| Q02 | Distinct encounter-code combinations; normalized diagnosis codes; all diagnoses headline, primary-only supplementary; eligible population disclosed |
| Q03 | Default headline includes planned indexes (8.16%); adjacent exclusion sensitivity (5.94%); inpatient-to-inpatient returns on days 1-30; complete follow-up; day zero and expired indexes excluded |
| Q04 | Billing month and encounter specialty; separate recorded charges and payments; explicit Unattributed category; as-recorded default with hypothetical deduplication switch |

The Q02 lift ranking uses a default minimum support share
of 0.001. All observed combinations remain in the output.

## 10. Correctness and validation

Factor-1 evidence:

| Validation | Result | Evidence file |
|---|---:|---|
| Q01 correctness checks | PASS | evidence/q01_final_validation.txt |
| Q02 final default regression | 45/45 | evidence/q02_final_regression.txt |
| Q02 support sensitivity regression | 46/46 | evidence/q02_final_sensitivity.txt |
| Q03 final regression | 107/107 | evidence/q03_final_regression.txt |
| Q04 independent reconciliation | 78/78 | evidence/q04_final_regression.txt |
| Q04 contract regression | 50/50 | evidence/q04_final_regression.txt |
| Final combined Q02-Q04 regression | 326/326 | Sum of the preceding five Q02-Q04 results |
| Parameter validation | 31/31 | evidence/reporting_parameter_tests.txt |
| Q04 synthetic quality gates | 15/15 | evidence/q04_synthetic_tests.txt |
| Q03 independent window comparison | 32/32 | evidence/q03_window_validation.txt |

The 326 combined checks include the listed Q02-Q04
regression suites and are not additional independent tests.

All ten original source-file checksums passed.
All three golden fixture checksums passed.

Correctness was checked independently of the principal
reporting SQL where implemented.

The synthetic quality gates were rerun successfully,
with scratch database cleanup verified.

Formal baseline performance benchmarking and scaled
correctness validation remain pending.

## 11. Client clarification and remaining limitations

The following require business confirmation:

- Preferred readmission definition and treatment of planned
  admissions, transfers and same-day returns.
- Meaning of expired dispositions with subsequent encounters.
- Authoritative specialty attribution.
- Meaning of payment status, negative charges and overpayments.
- Billing business identifiers and suspected duplicate legitimacy.
- Currency, recognized revenue and actual payment timing.
- Department field semantics and authoritative historical
  assignment evidence.
- Expected clinical activity coverage.
- Whether planned return events are separately captured
  from planned index discharge dispositions.
- Whether returns to other hospitals, including those
  outside the network, are captured.
- Whether one bill per encounter is a business rule.
  Of 135,882 matched billed encounters, 135,463 have
  exactly one bill (99.69%); this does not establish
  that multiple bills are invalid.

No source records were silently corrected or discarded.

The reporting controls improve reproducibility but do not
establish clinical or financial truth beyond the extract.

## 12. Performance experiment limitation

The historical q03_definition_comparison.sql experiment
used expensive correlated lookups.

It is retained as investigation evidence, not as the
recommended baseline implementation.

The set-based replacement and final baseline query should
be used for subsequent correctness and performance work.

As established in F14, the source has no indexes
beyond its eight primary-key indexes. Baseline timings
must be interpreted against this physical design.

Formal timing comparisons must use equivalent semantics,
controlled resources and documented cache conditions.

## 13. Conclusion

The factor-1 baseline is ready for controlled scaling and
formal benchmarking.

Reporting definitions and quality controls are established,
with unresolved semantic and historical risks disclosed.

Reporting-layer construction, historical recoverability,
scaled validation and measured improvement remain future work.
