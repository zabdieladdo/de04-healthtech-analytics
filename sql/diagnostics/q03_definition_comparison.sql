-- HISTORICAL DIAGNOSTIC EXPERIMENT
-- Expensive correlated lookups.
-- Not recommended for routine reporting or scaled runs.
-- Use q03_temporal_analysis.sql for diagnostic comparison
-- and ../baseline/q03_readmission_rates.sql for reporting.

BEGIN READ ONLY;

\echo === 1. ELIGIBILITY WATERFALL ===

WITH stages AS (
    SELECT
        e.*,
        p.patient_id IS NOT NULL AS matched_patient,
        e.discharge_date >= e.admission_date AS valid_discharge
    FROM clinical.encounters e
    LEFT JOIN clinical.patients p
        ON e.patient_id = p.patient_id
)

SELECT
    visit_type,
    COUNT(*) AS total,

    COUNT(*) FILTER (
        WHERE valid_discharge
    ) AS valid_discharge,

    COUNT(*) FILTER (
        WHERE valid_discharge
          AND matched_patient
    ) AS matched_and_valid,

    COUNT(*) FILTER (
        WHERE valid_discharge
          AND matched_patient
          AND discharge_disposition IS DISTINCT FROM 'expired'
    ) AS non_expired,

    COUNT(*) FILTER (
        WHERE valid_discharge
          AND matched_patient
          AND discharge_disposition IS DISTINCT FROM 'expired'
          AND discharge_date <= DATE '2026-08-31' - 30
    ) AS full_followup

FROM stages
GROUP BY visit_type
ORDER BY visit_type;


\echo === 2. COMPARE READMISSION DEFINITIONS ===

WITH eligible AS (
    SELECT e.*
    FROM clinical.encounters e
    JOIN clinical.patients p USING (patient_id)
    WHERE e.discharge_date >= e.admission_date
      AND e.discharge_disposition IS DISTINCT FROM 'expired'
      AND e.discharge_date <= DATE '2026-08-31' - 30
),

returns AS (
    SELECT
        i.encounter_id,
        i.visit_type,

        EXISTS (
            SELECT 1
            FROM clinical.encounters r
            WHERE r.patient_id = i.patient_id
              AND r.encounter_id <> i.encounter_id
              AND r.admission_date > i.discharge_date
              AND r.admission_date <= i.discharge_date + 30
        ) AS any_return,

        EXISTS (
            SELECT 1
            FROM clinical.encounters r
            WHERE r.patient_id = i.patient_id
              AND r.encounter_id <> i.encounter_id
              AND r.visit_type = 'inpatient'
              AND r.admission_date > i.discharge_date
              AND r.admission_date <= i.discharge_date + 30
        ) AS inpatient_return

    FROM eligible i
),

comparison AS (
    SELECT
        'A - Any index, any return' AS definition,
        COUNT(*) AS denominator,
        COUNT(*) FILTER (
            WHERE any_return
        ) AS numerator
    FROM returns

    UNION ALL

    SELECT
        'B - Inpatient index, inpatient return',
        COUNT(*),
        COUNT(*) FILTER (
            WHERE inpatient_return
        )
    FROM returns
    WHERE visit_type = 'inpatient'

    UNION ALL

    SELECT
        'C - Inpatient index, any return',
        COUNT(*),
        COUNT(*) FILTER (
            WHERE any_return
        )
    FROM returns
    WHERE visit_type = 'inpatient'
)

SELECT
    definition,
    denominator,
    numerator,
    ROUND(
        100.0 * numerator / NULLIF(denominator, 0),
        4
    ) AS readmission_rate_pct
FROM comparison
ORDER BY definition;

COMMIT;
