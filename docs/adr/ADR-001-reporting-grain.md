
## Learner decision review

Date: 2026-12-01

Decision:
Encounter fact, separate billing fact and
clinical association bridges.

Confidence: Medium.

## Original learner grain declaration

One row in the central fact table is one clinical
encounter: one patient's one visit or stay, from
admission to discharge, or to today if it was
never closed.

## Refined grain declaration

One row in the central fact table represents one
clinical encounter: one patient's individual visit
or stay, whether discharged or still open.

The refinement avoids treating the current date
as a discharge date for open encounters.

## Learner rationale

Q2 requires independent diagnosis and procedure
associations.

Q3 requires patient-level dates and encounter
sequences, ruling out monthly aggregate grain.

A flattened table risks multiplying billing
amounts across diagnosis and procedure rows.

The strongest justification for a separate billing
fact is financial reconciliation.

Unmatched billing records cannot be attributed
directly to an encounter fact row.

Preserving billing at its original grain prevents
those records from silently disappearing.

## Existing measured evidence

Total billing records: 136612
Matched billing records: 136301
Orphan billing records: 311
Missing encounter references: 0
Orphan rate: approximately 0.228 percent

Source:
dev_notes/evidence/topic01_relationship_tests.log

The financial value of orphan billing remains
unmeasured.

## Date grain clarification

Q1 requires admission-date detail.

The fact preserves individual encounter dates,
while the report groups them into months.

Admission date is the provisional Q1 reporting date.

## Counterargument

If revenue is defined by month of care and billing
can be reconciled completely, encounter-level
billing aggregation may reduce implementation
complexity.

However, a low orphan rate alone does not justify
discarding billing-record detail.

Billing dates, payment statuses and financial
materiality must also be considered.

## Additional validation

dev_notes/sql/topic03_billing_reconciliation.sql

Status: Prepared but not executed.

## Current decision status

Preferred design selected by the learner.

Final acceptance remains conditional on:

- Revenue definition.
- Reporting month definition.
- Financial impact of orphan billing.
- Reconciliation policy.
- Performance validation.

No new database queries executed.

## Topic 5 — Bridge aggregation refinement

Date: 2026-12-01

The diagnosis and procedure bridges preserve
many-to-many clinical associations without
changing the central encounter fact grain.

For Q2, the selected metric is the number of
distinct encounters per diagnosis-procedure pair.

This avoids counting repeated occurrences of
the same pair within an encounter more than once.

Financial allocation weights are not required
for this metric.

Counts across different pairs are non-additive
with respect to total distinct encounters.

The metric establishes encounter-level
co-occurrence, not clinical causality.

The decision remains subject to source-data
validation and performance measurement.
