-- T3.3: conservative B1 versions. Keep only stable single-department
-- evidence and one clean transition. Do not fill gaps or infer specialty.
DELETE FROM reporting.dim_provider;

WITH eligible AS (
    SELECT
        e.provider_id,
        e.department_id,
        e.first_observed_date,
        e.last_observed_date,
        e.confidence,
        e.evidence_pattern,
        COUNT(*) OVER (PARTITION BY e.provider_id) AS department_rows
    FROM reporting.provider_department_evidence e
    WHERE e.conflicting_days = 0
      AND e.evidence_pattern IN ('single_department', 'single_transition')
),
bounded AS (
    SELECT
        e.provider_id,
        e.department_id,
        GREATEST(e.first_observed_date, p.hired_at) AS valid_from,
        (e.last_observed_date + 1)::DATE AS valid_to,
        e.confidence,
        e.evidence_pattern,
        e.department_rows
    FROM eligible e
    JOIN clinical.providers p ON p.provider_id = e.provider_id
    WHERE p.hired_at IS NOT NULL
      AND e.last_observed_date >= p.hired_at
),
safe_rows AS (
    SELECT *
    FROM bounded
    WHERE
        (evidence_pattern = 'single_department' AND department_rows = 1)
        OR
        (evidence_pattern = 'single_transition' AND department_rows = 2)
)
INSERT INTO reporting.dim_provider (
    provider_id, department_id, specialty_id,
    valid_from, valid_to, provenance, confidence
)
SELECT
    provider_id,
    department_id,
    NULL,
    valid_from,
    valid_to,
    'inferred_between_observations',
    confidence
FROM safe_rows
WHERE valid_to > valid_from
ORDER BY provider_id, valid_from;
