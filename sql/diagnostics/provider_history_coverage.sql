\set ON_ERROR_STOP on

BEGIN READ ONLY;

\echo '=== MONTHLY DEPARTMENT EVIDENCE ==='

SELECT
    DATE_TRUNC('month', e.admission_date)::date AS report_month,
    COUNT(*) AS encounters,
    COUNT(*) FILTER (
        WHERE e.department_id IS NULL
    ) AS missing_department,
    COUNT(*) FILTER (
        WHERE d.department_id IS NOT NULL
    ) AS matched_department,
    COUNT(*) FILTER (
        WHERE e.department_id IS NOT NULL
          AND d.department_id IS NULL
    ) AS unmatched_department,
    ROUND(
        100.0 * COUNT(d.department_id)
        / NULLIF(COUNT(*), 0),
        2
    ) AS coverage_pct
FROM clinical.encounters e
LEFT JOIN clinical.departments d
    ON e.department_id = d.department_id
GROUP BY 1
ORDER BY 1;

\echo '=== DEPARTMENT EVIDENCE DATE BOUNDARIES ==='

SELECT
    MIN(e.admission_date) AS first_encounter,
    MAX(e.admission_date) AS last_encounter,
    MIN(e.admission_date) FILTER (
        WHERE d.department_id IS NOT NULL
    ) AS first_matched_department,
    MAX(e.admission_date) FILTER (
        WHERE e.department_id IS NULL
    ) AS last_missing_department
FROM clinical.encounters e
LEFT JOIN clinical.departments d
    ON e.department_id = d.department_id;

\echo '=== CURRENT PROVIDER DEPARTMENT INTEGRITY ==='

SELECT
    COUNT(*) AS providers,
    COUNT(*) FILTER (
        WHERE p.department_id IS NULL
    ) AS missing_department,
    COUNT(d.department_id) AS matched_department,
    COUNT(*) FILTER (
        WHERE p.department_id IS NOT NULL
          AND d.department_id IS NULL
    ) AS unmatched_department
FROM clinical.providers p
LEFT JOIN clinical.departments d
    ON p.department_id = d.department_id;

COMMIT;
