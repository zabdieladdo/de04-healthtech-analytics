BEGIN READ ONLY;

\echo === 1. ENCOUNTER DATE COVERAGE ===

SELECT
    MIN(admission_date) AS first_admission,
    MAX(admission_date) AS last_admission,
    MIN(discharge_date) AS first_discharge,
    MAX(discharge_date) AS last_discharge
FROM clinical.encounters;


\echo === 2. DISCHARGE ELIGIBILITY BY VISIT TYPE ===

SELECT
    visit_type,
    COUNT(*) AS total_encounters,

    COUNT(*) FILTER (
        WHERE admission_date IS NULL
    ) AS missing_admission,

    COUNT(*) FILTER (
        WHERE discharge_date IS NULL
    ) AS missing_discharge,

    COUNT(*) FILTER (
        WHERE discharge_date < admission_date
    ) AS invalid_chronology,

    COUNT(*) FILTER (
        WHERE discharge_date >= admission_date
    ) AS usable_discharge,

    COUNT(*) FILTER (
        WHERE discharge_date = admission_date
    ) AS same_day_discharge

FROM clinical.encounters
GROUP BY visit_type
ORDER BY visit_type;


\echo === 3. DISCHARGE DISPOSITIONS ===

SELECT
    visit_type,
    discharge_disposition,
    COUNT(*) AS encounters,

    COUNT(*) FILTER (
        WHERE discharge_date >= admission_date
    ) AS usable_discharge

FROM clinical.encounters
GROUP BY visit_type, discharge_disposition
ORDER BY visit_type, encounters DESC;


\echo === 4. PATIENT LINKAGE BY VISIT TYPE ===

SELECT
    e.visit_type,
    COUNT(*) AS encounters,

    COUNT(*) FILTER (
        WHERE e.patient_id IS NULL
    ) AS missing_patient_id,

    COUNT(*) FILTER (
        WHERE e.patient_id IS NOT NULL
          AND p.patient_id IS NULL
    ) AS unmatched_patient,

    COUNT(*) FILTER (
        WHERE p.patient_id IS NOT NULL
          AND e.discharge_date >= e.admission_date
    ) AS matched_patient_usable_discharge

FROM clinical.encounters e
LEFT JOIN clinical.patients p
    ON e.patient_id = p.patient_id
GROUP BY e.visit_type
ORDER BY e.visit_type;

COMMIT;
