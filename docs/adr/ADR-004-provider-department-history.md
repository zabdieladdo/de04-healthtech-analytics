# ADR-004: Provider Department History and Recoverability

- Date: 4 December 2026
- Status: Accepted
- Decision owner: Zabdiel

## 1. Context

The original clinical provider table stores the
provider's current department and specialty.

It does not maintain a complete historical
assignment record.

However, historical reports must attribute
providers to their department at the time
of the encounter.

The source also contains encounter department
information introduced during a system upgrade.

## 2. Decision

Implement a versioned provider dimension using
effective-date intervals.

The reporting model includes:

- reporting.dim_provider
- reporting.provider_assignment_snapshot
- reporting.provider_department_evidence

Each provider version has:

- Provider identifier.
- Department identifier.
- Specialty identifier.
- Valid-from date.
- Valid-to date.
- Provenance.
- Confidence.

The valid-from date is inclusive and valid-to
is exclusive.

The model prevents overlapping effective
periods for the same provider.

## 3. Evidence and provenance policy

Provider assignments are distinguished by
their evidence:

1. recorded_observation
2. recorded_snapshot
3. inferred_between_observations
4. inferred_backward

Inferred assignments must never be presented
as verified historical facts.

The model uses confidence labels to distinguish
the strength of available evidence.

## 4. Historical recoverability

Historical provider department information
is partially recoverable.

The source contains encounter-level department
information for the period following the system
upgrade.

Historical assignment observations can therefore
be used to establish some provider-department
relationships.

Snapshots collected by the reporting refresh
provide additional evidence from the point
collection begins.

However, the original provider table does not
contain a complete historical change log.

Consequently, periods without reliable historical
observations cannot be reconstructed with certainty.

## 5. Confidence policy

Recorded observations and snapshots are stronger
evidence than inferred intervals.

Between-observation inference is bounded by
the observations available.

Backward inference must remain explicitly
labelled as inference.

No confidence label turns an inferred assignment
into a verified historical fact.

## 6. Alternatives considered

### Use the provider's current department for
all historical encounters

Rejected because it can misattribute historical
activity following department changes.

### Infer the complete historical assignment
from current provider records

Rejected because the original source does not
contain sufficient evidence to justify this.

### Maintain a versioned provider dimension
with provenance

Accepted because it supports future historical
tracking while preserving uncertainty about
the past.

## 7. Validation evidence

The reporting refresh produced the following
counts at each scale:

| Scale | Provider versions | Evidence rows | Snapshot rows |
|---|---:|---:|---:|
| 1x | 293 | 347 | 318 |
| 4x | 293 | 347 | 318 |
| 12x | 293 | 347 | 318 |

The unchanged counts reflect provider history
evidence being independent of replicated
encounter volume.

These counts are validation results, not proof
that all historical assignments are recoverable.

## 8. Consequences

Benefits:
- Future assignment changes can be tracked.
- Historical reporting can use effective dates.
- Recorded and inferred history remain distinguishable.
- Compliance review can examine the provenance
  of historical assignments.

Costs:
- Additional refresh and reconciliation logic.
- More complex historical joins.
- Uncertain periods must be disclosed.
- Someone must maintain and review assignment evidence.

## 9. Outstanding limitations

The source does not provide a complete historical
provider department audit trail.

The exact dates of every historical transfer
cannot be established from the available evidence.

Historical completeness must not be claimed.

## 10. References

- docs/reporting_model.md
- sql/reporting/migrations/001_create_dimensions_and_supporting.sql
- sql/reporting/migrations/003_build_provider_history.sql
- sql/reporting/refresh/001_capture_provider_snapshots.sql
- sql/reporting/refresh/002_build_provider_evidence.sql
- sql/reporting/refresh/003_build_provider_versions.sql
- sql/reporting/refresh/004_reconcile_provider_history.sql
