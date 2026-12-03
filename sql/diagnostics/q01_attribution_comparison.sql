BEGIN READ ONLY;

\echo === SPECIALTY ATTRIBUTION AT REPORTING GRAIN ===

WITH variants AS (
    SELECT
        'encounter' AS method,
        DATE_TRUNC('month', e.admission_date)::date AS month,
        e.specialty_id,
        e.visit_type,
        e.patient_id,
        p.patient_id AS matched_patient_id
    FROM clinical.encounters e
    LEFT JOIN clinical.patients p
        ON e.patient_id = p.patient_id

    UNION ALL

    SELECT
        'provider',
        DATE_TRUNC('month', e.admission_date)::date,
        pr.specialty_id,
        e.visit_type,
        e.patient_id,
        p.patient_id
    FROM clinical.encounters e
    LEFT JOIN clinical.providers pr
        ON e.provider_id = pr.provider_id
    LEFT JOIN clinical.patients p
        ON e.patient_id = p.patient_id
),
comparison AS (
    SELECT
        month,
        specialty_id,
        visit_type,
        COUNT(*) FILTER (
            WHERE method = 'encounter'
        ) AS encounter_volume,
        COUNT(*) FILTER (
            WHERE method = 'provider'
        ) AS provider_volume,
        COUNT(DISTINCT matched_patient_id) FILTER (
            WHERE method = 'encounter'
        ) AS encounter_patients,
        COUNT(DISTINCT matched_patient_id) FILTER (
            WHERE method = 'provider'
        ) AS provider_patients
    FROM variants
    GROUP BY month, specialty_id, visit_type
)
SELECT
    COUNT(*) AS comparison_groups,
    SUM(encounter_volume) AS encounter_total,
    SUM(provider_volume) AS provider_total,
    COUNT(*) FILTER (
        WHERE encounter_volume <> provider_volume
    ) AS groups_with_volume_changes,
    COUNT(*) FILTER (
        WHERE encounter_patients <> provider_patients
    ) AS groups_with_patient_changes,
    MAX(ABS(provider_volume - encounter_volume))
        AS largest_volume_gap,
    MAX(ABS(provider_patients - encounter_patients))
        AS largest_patient_gap,
    SUM(provider_volume) FILTER (
        WHERE specialty_id IS NULL
    ) AS unknown_provider_volume
FROM comparison;


\echo === ADMISSION VS DISCHARGE MONTH ===

WITH eligible AS (
    SELECT admission_date, discharge_date
    FROM clinical.encounters
    WHERE visit_type = 'inpatient'
      AND discharge_date >= admission_date
),
variants AS (
    SELECT
        DATE_TRUNC('month', admission_date)::date AS month,
        'admission' AS method
    FROM eligible

    UNION ALL

    SELECT
        DATE_TRUNC('month', discharge_date)::date,
        'discharge'
    FROM eligible
),
monthly AS (
    SELECT
        month,
        COUNT(*) FILTER (
            WHERE method = 'admission'
        ) AS admission_volume,
        COUNT(*) FILTER (
            WHERE method = 'discharge'
        ) AS discharge_volume
    FROM variants
    GROUP BY month
)
SELECT
    month,
    admission_volume,
    discharge_volume,
    discharge_volume - admission_volume AS difference,
    SUM(admission_volume) OVER () AS total_admissions,
    SUM(discharge_volume) OVER () AS total_discharges
FROM monthly
ORDER BY month;

COMMIT;
