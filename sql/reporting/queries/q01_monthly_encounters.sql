
-- ============================================================
-- Q01: Monthly encounter volume and distinct patients
-- REPORTING MODEL VERSION
--
-- Grain:
-- One row per admission month, specialty and visit type.
--
-- Business definitions preserved from baseline Q01:
-- 1. Total encounter count.
-- 2. Distinct matched patients.
-- 3. Distinct referenced patient IDs.
-- 4. Encounters with unmatched patient references.
-- 5. Difference between referenced and matched patients.
--
-- Source:
-- reporting.fact_encounter
-- reporting.dim_specialty
-- ============================================================

SELECT
    DATE_TRUNC('month', e.admission_date)::date AS report_month,

    e.specialty_id,
    s.specialty_name,

    e.visit_type,

    COUNT(*) AS encounter_count,

    COUNT(DISTINCT e.patient_id)
        FILTER (
            WHERE e.patient_matched IS TRUE
        ) AS distinct_patients,

    COUNT(DISTINCT e.patient_id)
        AS referenced_distinct_patients,

    COUNT(*) FILTER (
        WHERE e.patient_id IS NOT NULL
          AND e.patient_matched IS FALSE
    ) AS unmatched_patient_encounters,

    COUNT(DISTINCT e.patient_id)
        - COUNT(DISTINCT e.patient_id)
            FILTER (
                WHERE e.patient_matched IS TRUE
            ) AS distinct_patient_gap

FROM reporting.fact_encounter e

LEFT JOIN reporting.dim_specialty s
    ON e.specialty_id = s.specialty_id

GROUP BY
    DATE_TRUNC('month', e.admission_date)::date,
    e.specialty_id,
    s.specialty_name,
    e.visit_type

ORDER BY
    report_month,
    e.specialty_id,
    e.visit_type;
