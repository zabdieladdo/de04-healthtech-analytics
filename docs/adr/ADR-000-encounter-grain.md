# ADR-001: One row of the central fact table is one clinical encounter, with billing in its own fact table

- **Status:** Accepted
- **Date:** 2026-12-01
- **Decision owner:** Noell

## Context

Dr Mensah's four questions need rows about three different things. Questions 1 and 3 are about encounters. Question 2 is about the diagnoses and procedures inside an encounter, and an encounter has many of each. Question 4 is about bills, and one encounter does not always mean one bill. The source declares no foreign keys, so every one-to-many link is a convention, not a constraint.

The grain fixes the keys, the load logic and what every total means, so it is decided first. What shaped it:

- **Question 3** needs patient-level dates and encounter sequences. That rules out a monthly aggregate grain.
- **Question 2** needs diagnosis and procedure associations kept independent. A flattened table repeats each billing amount on every diagnosis and procedure row.
- **Question 1** needs admission-date detail. The fact keeps individual encounter dates and the report groups them into months.
- **Question 4** needs financial reconciliation. A bill with no matching encounter cannot be attributed to an encounter row.
- **Billing evidence:** 136,612 billing records, 136,301 matched to an encounter, 311 orphan (about 0.228%), 0 with a missing encounter reference. Source: `dev_notes/evidence/topic01_relationship_tests.log`.
- **Not yet measured:** the financial value of the 311 orphan records. [TODO: state whether this has been measured since 2026-12-01.]

## Decision

One row of the central fact table is one clinical encounter: one patient's individual visit or stay, whether discharged or still open. An open encounter has no discharge date. The current date is never used as one.

Billing gets its own fact table with one row per billing record, so unmatched bills stay visible instead of disappearing in a join. Diagnoses and procedures sit in bridge tables (ADR-002). Admission date is the provisional reporting date for Question 1.

Confidence: medium.

## Alternatives considered

### Alternative A: Monthly aggregate grain

- **How it would work:** One row per specialty, month and visit type, holding pre-summed counts and revenue.
- **Why it is attractive:** Small tables and fast monthly reporting.
- **Why rejected:** Question 3 needs patient-level dates, so readmissions cannot be computed from monthly rows. Distinct patients cannot be recomputed for any other window, and a grain this coarse cannot be broken down later. Monthly aggregates can still be built as pre-computed tables from the fine grain if timings require it.

### Alternative B: Encounter-level billing aggregation

- **How it would work:** One row per encounter, with that encounter's bills rolled up into one charge total and one payment total on the row.
- **Why it is attractive:** Fewer tables and a simpler load. If revenue means month of care and billing reconciles completely, nothing is lost.
- **Why rejected:** A low orphan rate alone does not justify discarding billing-record detail. The 311 unmatched bills have no encounter row to roll into and would drop out of the totals. Bill dates, payer types and payment statuses would be lost, and encounters with more than one bill would collapse into a single total. Whether this alternative becomes viable depends on the revenue and reporting-month definitions (see below).

### Alternative C: Fully flattened encounter-child grain

- **How it would work:** One row per encounter, diagnosis, procedure and bill combination.
- **Why it is attractive:** Everything sits in one table with no joins at read time.
- **Why rejected:** Fan-out. An encounter with 3 diagnoses and 4 procedures becomes 12 rows, and every charge repeats on each of them. Every count then needs DISTINCT and every sum needs a special rule, and a missed rule silently inflates revenue.

## Consequences

- **What this buys:** Each question runs at the grain it is about. Billing amounts cannot be multiplied by diagnosis or procedure rows. Question 4 keeps each bill's own date and amounts, so financial reconciliation works record by record. Unmatched bills are preserved.
- **What this costs:** More tables, and a refresh that must load them in step, with a reconciliation after every load (row counts and billing totals against the source). Question 4 reaches a specialty only through the encounter, so the 311 orphan bills have no specialty and are reported as unattributed.
- **What it costs the client if I am wrong:** If "revenue by month" means month of care, Question 4's monthly totals sit in the wrong months until the billing fact is re-keyed to the encounter's month. If the encounter grain or the readmission flag is wrong, the readmission rates the penalty will be judged on are wrong. Until the orphan bills are valued, the size of the unattributed revenue is unknown.
- **What would make me revisit this:**
  - Dr Mensah or Finance confirms revenue month means month of care, which makes Alternative B viable.
  - The reporting-month definition for Question 4 differs from the one built.
  - The 311 orphan bills prove material. [TODO: set the threshold, for example a share of total charges.]
  - Reconciliation shows source rows differing from fact rows, or billing totals differing from the source.
  - Timings at three times the default scale miss the budget, which would add pre-computed aggregates.
  - The specialty mismatch count shows the two specialty copies are different facts.

## What this survives

Each line says how it will be shown.

- **Three times the default scale:** All four questions timed at the default factor and at three times it, median of several warm runs plus one cold run, in the measurement report.
- **A refresh run twice:** Row counts and billing totals identical after the second run.
- **Source problems:** Bills with no matching encounter are counted and kept visible, not dropped by a join. The 311 orphan count feeds this.
- **Billing reconciliation:** `dev_notes/sql/topic03_billing_reconciliation.sql` is prepared but was not executed as of 2026-12-01. [TODO: run it and record the result here.]
- **A new attribute on a dimension:** Adding one, such as a second hospital attribute, changes neither fact's grain.
