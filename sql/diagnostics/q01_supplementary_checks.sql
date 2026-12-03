BEGIN READ ONLY;

\echo === 1. FULL PROVIDER DISAGREEMENT DISTRIBUTION ===

WITH profile AS (
    SELECT
        p.provider_id,
        COUNT(*) AS comparable_encounters,
        COUNT(*) FILTER (
            WHERE e.specialty_id <> p.specialty_id
        ) AS disagreements
    FROM clinical.providers p
    JOIN clinical.encounters e
        ON p.provider_id = e.provider_id
    WHERE p.specialty_id IS NOT NULL
      AND e.specialty_id IS NOT NULL
    GROUP BY p.provider_id
)
SELECT
    COUNT(*) AS comparable_providers,
    COUNT(*) FILTER (
        WHERE disagreements = 0
    ) AS providers_without_disagreements,
    COUNT(*) FILTER (
        WHERE disagreements > 0
    ) AS providers_with_disagreements,
    MIN(disagreements) AS minimum,
    ROUND(AVG(disagreements), 2) AS mean,
    PERCENTILE_CONT(0.5) WITHIN GROUP (
        ORDER BY disagreements
    ) AS median,
    MAX(disagreements) AS maximum,
    ROUND(STDDEV_POP(disagreements), 2) AS stddev,
    SUM(disagreements) AS total_disagreements
FROM profile;


\echo === 2. SPECIALTY ATTRIBUTION CROSS-TAB ===

SELECT
    es.specialty_name AS encounter_specialty,
    COALESCE(ps.specialty_name, 'Unknown') AS provider_specialty,
    COUNT(*) AS encounters
FROM clinical.encounters e
LEFT JOIN clinical.providers p
    ON e.provider_id = p.provider_id
LEFT JOIN clinical.specialties es
    ON e.specialty_id = es.specialty_id
LEFT JOIN clinical.specialties ps
    ON p.specialty_id = ps.specialty_id
WHERE e.specialty_id IS DISTINCT FROM p.specialty_id
GROUP BY 1, 2
ORDER BY encounters DESC, 1, 2;


\echo === 3. ALTERNATIVE SPECIALTY ATTRIBUTION TOTALS ===

WITH encounter_counts AS (
    SELECT specialty_id, COUNT(*) AS encounters
    FROM clinical.encounters
    GROUP BY specialty_id
),
provider_counts AS (
    SELECT p.specialty_id, COUNT(*) AS encounters
    FROM clinical.encounters e
    LEFT JOIN clinical.providers p
        ON e.provider_id = p.provider_id
    GROUP BY p.specialty_id
)
SELECT
    COALESCE(s.specialty_name, 'Unknown') AS specialty,
    COALESCE(ec.encounters, 0) AS encounter_attribution,
    COALESCE(pc.encounters, 0) AS provider_attribution,
    COALESCE(pc.encounters, 0)
        - COALESCE(ec.encounters, 0) AS difference,
    ROUND(
        100.0 * (
            COALESCE(pc.encounters, 0)
            - COALESCE(ec.encounters, 0)
        ) / NULLIF(ec.encounters, 0), 2
    ) AS difference_pct
FROM encounter_counts ec
FULL JOIN provider_counts pc
    ON ec.specialty_id = pc.specialty_id
LEFT JOIN clinical.specialties s
    ON s.specialty_id =
       COALESCE(ec.specialty_id, pc.specialty_id)
ORDER BY specialty;


\echo === 4. ORPHAN PROVIDER ID RANGES ===

WITH valid_range AS (
    SELECT
        MIN(provider_id) AS min_id,
        MAX(provider_id) AS max_id
    FROM clinical.providers
),
orphans AS (
    SELECT DISTINCT e.provider_id
    FROM clinical.encounters e
    LEFT JOIN clinical.providers p
        ON e.provider_id = p.provider_id
    WHERE e.provider_id IS NOT NULL
      AND p.provider_id IS NULL
)
SELECT
    v.min_id AS valid_min,
    v.max_id AS valid_max,
    MIN(o.provider_id) AS orphan_min,
    MAX(o.provider_id) AS orphan_max,
    COUNT(*) FILTER (
        WHERE o.provider_id < v.min_id
    ) AS below_valid_range,
    COUNT(*) FILTER (
        WHERE o.provider_id BETWEEN v.min_id AND v.max_id
    ) AS inside_valid_range,
    COUNT(*) FILTER (
        WHERE o.provider_id > v.max_id
    ) AS above_valid_range
FROM orphans o
CROSS JOIN valid_range v
GROUP BY v.min_id, v.max_id;


\echo === 5. MISSING INPATIENT DISCHARGES BY MONTH ===

SELECT
    DATE_TRUNC('month', admission_date)::date AS month,
    COUNT(*) AS inpatient_stays,
    COUNT(*) FILTER (
        WHERE discharge_date IS NULL
    ) AS missing_discharge,
    COUNT(*) FILTER (
        WHERE discharge_date < admission_date
    ) AS invalid_chronology,
    ROUND(
        100.0 * COUNT(*) FILTER (
            WHERE discharge_date IS NULL
        ) / COUNT(*), 2
    ) AS missing_discharge_pct
FROM clinical.encounters
WHERE visit_type = 'inpatient'
GROUP BY 1
ORDER BY 1;

COMMIT;
