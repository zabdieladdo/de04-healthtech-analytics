-- Q01: Monthly encounter volume and distinct patients
--
-- Grain: one row per admission month, encounter specialty
-- and visit type.
--
-- Matched patient IDs form the headline patient count.
-- All referenced IDs are reported as a secondary measure.
-- Distinct patient counts are non-additive across groups.

SELECT
    DATE_TRUNC('month', e.admission_date)::date AS report_month,
    e.specialty_id,
    s.specialty_name,
    e.visit_type,

    COUNT(*) AS encounter_count,

    COUNT(DISTINCT p.patient_id) AS distinct_patients,

    COUNT(DISTINCT e.patient_id) AS referenced_distinct_patients,

    COUNT(*) FILTER (
        WHERE e.patient_id IS NOT NULL
          AND p.patient_id IS NULL
    ) AS unmatched_patient_encounters,

    COUNT(DISTINCT e.patient_id)
        - COUNT(DISTINCT p.patient_id) AS distinct_patient_gap

FROM clinical.encounters e

LEFT JOIN clinical.specialties s
    ON e.specialty_id = s.specialty_id

LEFT JOIN clinical.patients p
    ON e.patient_id = p.patient_id

GROUP BY
    1,
    e.specialty_id,
    s.specialty_name,
    e.visit_type

ORDER BY
    report_month,
    e.specialty_id,
    e.visit_type;
