\set ON_ERROR_STOP on

BEGIN ISOLATION LEVEL REPEATABLE READ READ ONLY;

WITH provider_days AS (
    SELECT
        e.provider_id,
        e.admission_date,
        COUNT(DISTINCT e.department_id) AS department_count,
        MIN(e.department_id) AS department_id
    FROM clinical.encounters e
    JOIN clinical.providers p
        ON p.provider_id = e.provider_id
    WHERE e.department_id IS NOT NULL
    GROUP BY e.provider_id, e.admission_date
),
provider_evidence AS (
    SELECT
        e.provider_id,
        COUNT(DISTINCT e.department_id) AS departments,
        COUNT(*) AS observed_encounters
    FROM clinical.encounters e
    JOIN clinical.providers p
        ON p.provider_id = e.provider_id
    WHERE e.department_id IS NOT NULL
    GROUP BY e.provider_id
),
day_summary AS (
    SELECT
        provider_id,
        COUNT(*) FILTER (
            WHERE department_count > 1
        ) AS conflicting_days
    FROM provider_days
    GROUP BY provider_id
),
ordered_days AS (
    SELECT
        provider_id,
        admission_date,
        department_id,
        LAG(department_id) OVER (
            PARTITION BY provider_id
            ORDER BY admission_date
        ) AS previous_department
    FROM provider_days
    WHERE department_count = 1
),
transitions AS (
    SELECT
        provider_id,
        COUNT(*) FILTER (
            WHERE previous_department IS NOT NULL
              AND department_id <> previous_department
        ) AS transitions
    FROM ordered_days
    GROUP BY provider_id
),
classified AS (
    SELECT
        pe.provider_id,
        pe.observed_encounters,
        CASE
            WHEN ds.conflicting_days > 0
                THEN 'Same-day conflict'
            WHEN pe.departments = 1
                THEN 'Single observed department'
            WHEN t.transitions = 1
                THEN 'Single chronological transition'
            WHEN t.transitions > 1
                THEN 'Repeated switching'
            ELSE 'Insufficient evidence'
        END AS evidence_pattern
    FROM provider_evidence pe
    JOIN day_summary ds USING (provider_id)
    LEFT JOIN transitions t USING (provider_id)
)
SELECT
    evidence_pattern,
    COUNT(*) AS providers,
    SUM(observed_encounters) AS encounters
FROM classified
GROUP BY evidence_pattern
ORDER BY evidence_pattern;

COMMIT;
