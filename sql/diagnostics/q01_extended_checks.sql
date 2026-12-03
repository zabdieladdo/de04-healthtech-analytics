BEGIN READ ONLY;

\echo === 1. KEY UNIQUENESS ===

SELECT
    'patients' AS table_name,
    COUNT(*) AS total_rows,
    COUNT(DISTINCT patient_id) AS distinct_keys,
    COUNT(*) - COUNT(DISTINCT patient_id) AS duplicate_excess
FROM clinical.patients

UNION ALL

SELECT
    'providers',
    COUNT(*),
    COUNT(DISTINCT provider_id),
    COUNT(*) - COUNT(DISTINCT provider_id)
FROM clinical.providers

UNION ALL

SELECT
    'specialties',
    COUNT(*),
    COUNT(DISTINCT specialty_id),
    COUNT(*) - COUNT(DISTINCT specialty_id)
FROM clinical.specialties;


\echo === 2. JOIN CARDINALITY ===

SELECT
    (SELECT COUNT(*) FROM clinical.encounters) AS source_rows,
    COUNT(*) AS joined_rows,
    COUNT(DISTINCT e.encounter_id) AS distinct_encounters,
    COUNT(*) - COUNT(DISTINCT e.encounter_id) AS fanout_excess
FROM clinical.encounters e
LEFT JOIN clinical.patients p
    ON e.patient_id = p.patient_id
LEFT JOIN clinical.providers pr
    ON e.provider_id = pr.provider_id
LEFT JOIN clinical.specialties s
    ON e.specialty_id = s.specialty_id;


\echo === 3. PROVIDER REFERENCE CLASSIFICATION ===

SELECT
    COUNT(*) FILTER (
        WHERE e.provider_id IS NULL
    ) AS missing_provider_ids,
    COUNT(*) FILTER (
        WHERE e.provider_id IS NOT NULL
          AND p.provider_id IS NULL
    ) AS orphan_provider_encounters,
    COUNT(DISTINCT e.provider_id) FILTER (
        WHERE p.provider_id IS NULL
    ) AS distinct_orphan_provider_ids,
    COUNT(*) FILTER (
        WHERE p.provider_id IS NOT NULL
    ) AS matched_encounters
FROM clinical.encounters e
LEFT JOIN clinical.providers p
    ON e.provider_id = p.provider_id;


\echo === 4. ORPHAN PATIENT ID RANGES ===

WITH valid_range AS (
    SELECT
        MIN(patient_id) AS min_id,
        MAX(patient_id) AS max_id
    FROM clinical.patients
),
orphans AS (
    SELECT DISTINCT e.patient_id
    FROM clinical.encounters e
    LEFT JOIN clinical.patients p
        ON e.patient_id = p.patient_id
    WHERE e.patient_id IS NOT NULL
      AND p.patient_id IS NULL
)
SELECT
    v.min_id AS valid_min,
    v.max_id AS valid_max,
    MIN(o.patient_id) AS orphan_min,
    MAX(o.patient_id) AS orphan_max,
    COUNT(*) FILTER (
        WHERE o.patient_id < v.min_id
    ) AS below_valid_range,
    COUNT(*) FILTER (
        WHERE o.patient_id BETWEEN v.min_id AND v.max_id
    ) AS inside_valid_range,
    COUNT(*) FILTER (
        WHERE o.patient_id > v.max_id
    ) AS above_valid_range
FROM orphans o
CROSS JOIN valid_range v
GROUP BY v.min_id, v.max_id;


\echo === 5. SPECIALTY DISAGREEMENTS BY PROVIDER ===

WITH provider_profile AS (
    SELECT
        e.provider_id,
        COUNT(*) AS comparable_encounters,
        COUNT(*) FILTER (
            WHERE e.specialty_id <> p.specialty_id
        ) AS disagreements
    FROM clinical.encounters e
    JOIN clinical.providers p
        ON e.provider_id = p.provider_id
    WHERE e.specialty_id IS NOT NULL
      AND p.specialty_id IS NOT NULL
    GROUP BY e.provider_id
)
SELECT
    provider_id,
    comparable_encounters,
    disagreements,
    ROUND(
        100.0 * disagreements / comparable_encounters, 2
    ) AS disagreement_pct,
    ROUND(
        100.0 * disagreements /
        NULLIF(SUM(disagreements) OVER (), 0), 2
    ) AS share_of_all_disagreements_pct
FROM provider_profile
WHERE disagreements > 0
ORDER BY disagreements DESC, provider_id
LIMIT 15;


\echo === 6. SPECIALTY DISAGREEMENTS BY MONTH ===

SELECT
    DATE_TRUNC('month', e.admission_date)::date AS month,
    COUNT(*) AS comparable_encounters,
    COUNT(*) FILTER (
        WHERE e.specialty_id <> p.specialty_id
    ) AS disagreements,
    ROUND(
        100.0 * COUNT(*) FILTER (
            WHERE e.specialty_id <> p.specialty_id
        ) / COUNT(*), 2
    ) AS disagreement_pct
FROM clinical.encounters e
JOIN clinical.providers p
    ON e.provider_id = p.provider_id
WHERE e.specialty_id IS NOT NULL
  AND p.specialty_id IS NOT NULL
GROUP BY 1
ORDER BY 1;


\echo === 7. INPATIENT STAYS SPANNING MONTHS ===

SELECT
    COUNT(*) AS total_inpatient_stays,
    COUNT(*) FILTER (
        WHERE discharge_date IS NULL
    ) AS missing_discharge,
    COUNT(*) FILTER (
        WHERE discharge_date < admission_date
    ) AS invalid_chronology,
    COUNT(*) FILTER (
        WHERE discharge_date >= admission_date
    ) AS valid_dated_discharges,
    COUNT(*) FILTER (
        WHERE discharge_date >= admission_date
          AND DATE_TRUNC('month', admission_date)
              <> DATE_TRUNC('month', discharge_date)
    ) AS cross_month_stays,
    ROUND(
        100.0 * COUNT(*) FILTER (
            WHERE discharge_date >= admission_date
              AND DATE_TRUNC('month', admission_date)
                  <> DATE_TRUNC('month', discharge_date)
        ) / NULLIF(COUNT(*) FILTER (
            WHERE discharge_date >= admission_date
        ), 0), 2
    ) AS cross_month_pct_of_valid_discharges
FROM clinical.encounters
WHERE visit_type = 'inpatient';

COMMIT;
