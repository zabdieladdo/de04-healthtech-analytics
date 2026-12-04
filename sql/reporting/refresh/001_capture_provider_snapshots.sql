-- T3.1: append a snapshot only when the assignment differs from the
-- provider's latest recorded snapshot. One timestamp is shared by this run.
INSERT INTO reporting.provider_assignment_snapshot (
    provider_id, observed_at, department_id, specialty_id, refresh_run_id
)
SELECT
    p.provider_id,
    transaction_timestamp(),
    p.department_id,
    p.specialty_id,
    current_setting('app.refresh_run_id')::BIGINT
FROM clinical.providers p
WHERE NOT EXISTS (
    SELECT 1
    FROM reporting.provider_assignment_snapshot latest
    WHERE latest.provider_id = p.provider_id
      AND latest.observed_at = (
          SELECT MAX(s.observed_at)
          FROM reporting.provider_assignment_snapshot s
          WHERE s.provider_id = p.provider_id
      )
      AND latest.department_id IS NOT DISTINCT FROM p.department_id
      AND latest.specialty_id IS NOT DISTINCT FROM p.specialty_id
);

DO $$
DECLARE
    source_count BIGINT;
    captured_count BIGINT;
    prior_count BIGINT;
BEGIN
    SELECT COUNT(*) INTO source_count FROM clinical.providers;
    SELECT COUNT(*) INTO captured_count
    FROM reporting.provider_assignment_snapshot
    WHERE refresh_run_id = current_setting('app.refresh_run_id')::BIGINT;
    SELECT COUNT(*) INTO prior_count
    FROM reporting.provider_assignment_snapshot
    WHERE refresh_run_id <> current_setting('app.refresh_run_id')::BIGINT;

    IF prior_count = 0 AND captured_count <> source_count THEN
        RAISE EXCEPTION
            'Initial provider snapshot mismatch: source %, captured %',
            source_count, captured_count;
    END IF;
END $$;
