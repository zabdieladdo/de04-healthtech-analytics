\set ON_ERROR_STOP on

BEGIN ISOLATION LEVEL REPEATABLE READ READ ONLY;

\echo '=== PROVIDER HISTORICAL EVIDENCE COVERAGE ==='

WITH provider_evidence AS (
    SELECT
        p.provider_id,
        COUNT(e.encounter_id) AS encounters,
        COUNT(e.department_id) AS observed_encounters,
        COUNT(DISTINCT e.department_id) AS observed_departments
    FROM clinical.providers p
    LEFT JOIN clinical.encounters e
        ON e.provider_id = p.provider_id
    GROUP BY p.provider_id
)
SELECT
    COUNT(*) AS total_providers,
    COUNT(*) FILTER (
        WHERE encounters = 0
    ) AS no_encounters,
    COUNT(*) FILTER (
        WHERE observed_encounters = 0
    ) AS no_department_evidence,
    COUNT(*) FILTER (
        WHERE observed_departments = 1
    ) AS single_department,
    COUNT(*) FILTER (
        WHERE observed_departments > 1
    ) AS multiple_departments,
    MAX(observed_departments) AS max_departments
FROM provider_evidence;

\echo '=== OBSERVED VS CURRENT DEPARTMENT ==='

SELECT
    COUNT(*) AS observed_encounters,
    COUNT(*) FILTER (
        WHERE p.provider_id IS NULL
    ) AS unmatched_provider,
    COUNT(*) FILTER (
        WHERE p.provider_id IS NOT NULL
          AND e.department_id = p.department_id
    ) AS agrees_with_current,
    COUNT(*) FILTER (
        WHERE p.provider_id IS NOT NULL
          AND e.department_id <> p.department_id
    ) AS differs_from_current,
    COUNT(DISTINCT p.provider_id) FILTER (
        WHERE e.department_id <> p.department_id
    ) AS providers_with_disagreement
FROM clinical.encounters e
LEFT JOIN clinical.providers p
    ON e.provider_id = p.provider_id
WHERE e.department_id IS NOT NULL;

\echo '=== SAME-DAY DEPARTMENT CONSISTENCY ==='

WITH provider_days AS (
    SELECT
        e.provider_id,
        e.admission_date,
        COUNT(*) AS encounters,
        COUNT(DISTINCT e.department_id) AS departments
    FROM clinical.encounters e
    JOIN clinical.providers p
        ON e.provider_id = p.provider_id
    WHERE e.department_id IS NOT NULL
    GROUP BY e.provider_id, e.admission_date
)
SELECT
    COUNT(*) AS observed_provider_days,
    COUNT(*) FILTER (
        WHERE departments = 1
    ) AS single_department_days,
    COUNT(*) FILTER (
        WHERE departments > 1
    ) AS multiple_department_days,
    COUNT(DISTINCT provider_id) FILTER (
        WHERE departments > 1
    ) AS affected_providers,
    COALESCE(SUM(encounters) FILTER (
        WHERE departments > 1
    ), 0) AS affected_encounters,
    MAX(departments) AS max_departments_per_day
FROM provider_days;

COMMIT;
