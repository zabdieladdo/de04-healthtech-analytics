BEGIN;

-- Permit explicit evidence-bounded inference.
ALTER TABLE reporting.dim_provider
    DROP CONSTRAINT dim_provider_provenance_check;

ALTER TABLE reporting.dim_provider
    ADD CONSTRAINT dim_provider_provenance_check
    CHECK (
        provenance IN (
            'recorded_observation',
            'recorded_snapshot',
            'inferred_between_observations',
            'inferred_backward'
        )
    );

COMMENT ON COLUMN reporting.dim_provider.provenance IS
'Assignment provenance. Inferred intervals must never be represented as recorded historical facts.';

COMMIT;
