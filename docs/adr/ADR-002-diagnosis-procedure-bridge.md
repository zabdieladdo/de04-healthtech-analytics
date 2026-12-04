# ADR-002: Diagnosis and Procedure Bridge Design

- Date: 4 December 2026
- Status: Accepted
- Decision owner: Zabdiel

## 1. Context

An encounter can have multiple diagnoses and multiple
procedures.

Joining the two source tables directly creates a
many-to-many relationship. This can multiply rows and
inflate counts.

The second reporting question requires network-wide
diagnosis-and-procedure combinations.

## 2. Decision

Maintain two independent bridge tables:

- reporting.bridge_encounter_diagnosis
- reporting.bridge_encounter_procedure

The diagnosis bridge has the grain:

One encounter and one canonical diagnosis code.

The procedure bridge has the grain:

One encounter and one procedure code.

The encounter fact remains at one row per encounter.

## 3. Diagnosis normalization

The source contains 37 distinct raw diagnosis codes.

A versioned mapping consolidates them into 20 canonical
diagnosis codes.

The mapping retains:

- Original code.
- Canonical code.
- Mapping reason.
- Original source row count.

This preserves traceability instead of silently
discarding punctuation variants.

## 4. Counting policy

Diagnosis-procedure combinations are measured using
distinct encounters.

Repeated occurrences of the same canonical diagnosis
and procedure pair within an encounter must not inflate
the encounter-level combination count.

The metric represents co-occurrence, not causation.

Primary-diagnosis analysis remains distinguishable
from analysis using all diagnoses.

## 5. Alternatives considered

### Flattening all associations into the encounter fact

Rejected because it would multiply encounter rows
and risk double-counting financial and encounter measures.

### Joining raw diagnosis and procedure tables directly

Rejected because many-to-many multiplication can
produce misleading combination counts.

### Separate bridges

Accepted because they preserve independent clinical
relationships and maintain the encounter fact grain.

## 6. Consequences

Benefits:
- Correctly represents many-to-many relationships.
- Preserves encounter-level counting.
- Supports primary and all-diagnosis analysis.
- Allows diagnosis and procedure relationships to
  be independently reconciled.

Costs:
- Additional tables and joins.
- More complex refresh validation.
- Canonical code mapping requires maintenance.

## 7. Validation evidence

Reporting refresh reconciliation:

| Scale | Diagnosis pairs | Procedure pairs |
|---|---:|---:|
| 1x | 253,512 | 126,377 |
| 4x | 1,014,048 | 505,508 |
| 12x | 3,042,144 | 1,516,524 |

Q02 reporting validation was executed at all three
scales.

The observed combination output contains 300
diagnosis-procedure combinations.

## 8. Limitations

Co-occurrence does not establish clinical causality.

The results depend on source coding quality and
the approved canonical mapping.

Financial amounts are not allocated across
diagnosis-procedure pairs.

## 9. References

- docs/reporting_model.md
- sql/reporting/migrations/005_create_facts_and_bridges.sql
- sql/reporting/refresh/007_load_bridge_diagnosis.sql
- sql/reporting/refresh/008_load_bridge_procedure.sql
- sql/reporting/queries/q02_diagnosis_procedure_combinations.sql
- tests/validate_reporting_q02.py
