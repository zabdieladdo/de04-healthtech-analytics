# ADR-002: Diagnoses and procedures are bridge tables, and Question 2 counts distinct encounters per diagnosis-procedure pair

- **Status:** Accepted
- **Date:** 2026-12-01
- **Decision owner:** Noell

## Context

Question 2 asks which diagnoses and procedures occur together. An encounter has many diagnoses and many procedures, so the link between them is many-to-many, and the join that answers the question is the one that double counts. The central fact stays at one row per encounter (ADR-001), so the codes cannot live on that row.

The source adds a wrinkle for diagnoses: some encounters record the same code more than once. 255,612 diagnosis rows collapse to 253,512 distinct encounter-code pairs after normalisation, so 2,100 rows are repeats (finding F09, `docs/data_findings.md`). Procedures show no such repeats (126,377 rows).

## Decision

Diagnoses and procedures each get a bridge table with one row per encounter per code. The encounter fact grain does not change.

For Question 2 the metric is the number of distinct encounters per diagnosis-procedure pair. An encounter that records the same pair more than once counts once. No financial allocation weights are used. The metric shows encounter-level co-occurrence, not clinical causality.

The decision remains subject to source-data validation and performance measurement.

## Alternatives considered

### Alternative A: Count pair occurrences

- **How it would work:** Join the diagnosis and procedure rows on the encounter and count the resulting rows per pair.
- **Why it is attractive:** The simplest query, with no de-duplication step.
- **Why rejected:** An encounter that repeats a code is counted more than once, so a pair can appear to occur in more encounters than exist. The 2,100 repeated diagnosis rows show this happens in the source. [TODO: confirm this is the alternative you weighed, and add the size of the effect if you measured it.]

### Alternative B: Fractional pair weights

- **How it would work:** Give each pair in an encounter a weight so that the weights per encounter sum to one, then add the weights per pair.
- **Why it is attractive:** Pair totals would add up to the total number of encounters, which removes the non-additivity of the distinct-encounter metric.
- **Why rejected:** Question 2 asks how common a combination is, not what share of an encounter it accounts for. A weight depends on how many other codes the encounter has, so a pair's figure would change because of unrelated codes. [TODO: confirm this is the alternative you weighed.]

## Consequences

- **What this buys:** Diagnosis and procedure associations are kept independent of each other and of billing, so no encounter-level measure is multiplied by them. Repeated occurrences of a pair within one encounter are not counted twice. No allocation weights are needed.
- **What this costs:** Counts across different pairs are non-additive. They cannot be summed to give total distinct encounters, and a report must say so. The metric is co-occurrence, not causality. Collapsing repeated rows loses their multiplicity unless a source-row count is kept on the bridge, which the column contracts do so that the collapse reconciles to the source.
- **What it costs the client if I am wrong:** [TODO: state which decisions Dr Mensah would take from the combination list and what a wrong ranking would cost her.]
- **What would make me revisit this:**
  - Source-data validation shows the distinct-encounter counts do not reconcile to the source rows.
  - Question 2 misses its latency budget at three times the default scale, which would add pre-computed combination counts.
  - Dr Mensah needs occurrence-weighted counts instead of encounter counts.

## What this survives

Each line says how it will be shown.

- **Reconciliation:** The sum of bridge source-row counts equals the source diagnosis rows (255,612), and the bridge holds 253,512 rows.
- **Equivalence:** Question 2 answered from the bridges returns the same combinations and counts as the validated baseline query.
- **Three times the default scale:** Timed at the default factor and at three times it, in the measurement report.
- **A refresh run twice:** Bridge row counts identical after the second run.
