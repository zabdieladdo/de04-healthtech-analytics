\set ON_ERROR_STOP on
\pset pager off
\timing on

BEGIN READ ONLY;

\echo === F01: DEPARTMENT REFERENCE COVERAGE ===

SELECT
    COUNT(*) AS total_encounters,
    COUNT(*) FILTER (
        WHERE e.department_id IS NULL
    ) AS missing_department,
    COUNT(*) FILTER (
        WHERE e.department_id IS NOT NULL
          AND d.department_id IS NULL
    ) AS unmatched_department,
    COUNT(*) FILTER (
        WHERE d.department_id IS NOT NULL
    ) AS matched_department
FROM clinical.encounters e
LEFT JOIN clinical.departments d
    ON d.department_id = e.department_id;

\echo === F07: MUTUALLY EXCLUSIVE DATE QUALITY ===

SELECT
    visit_type,
    COUNT(*) AS total_encounters,
    COUNT(*) FILTER (
        WHERE discharge_date IS NULL
    ) AS missing_discharge,
    COUNT(*) FILTER (
        WHERE discharge_date < admission_date
    ) AS invalid_chronology,
    COUNT(*) FILTER (
        WHERE discharge_date >= admission_date
    ) AS valid_chronology,
    COUNT(*) FILTER (
        WHERE admission_date IS NULL
    ) AS missing_admission
FROM clinical.encounters
GROUP BY GROUPING SETS ((visit_type), ())
ORDER BY visit_type NULLS LAST;

\echo === F07: EARLIER INPATIENT MISSINGNESS ===

SELECT
    COUNT(*) AS earlier_missing_inpatient,
    COUNT(*) FILTER (
        WHERE p.patient_id IS NULL
    ) AS unmatched_patient,
    COUNT(*) FILTER (
        WHERE p.patient_id IS NOT NULL
          AND e.discharge_disposition = 'expired'
    ) AS matched_expired,
    COUNT(*) FILTER (
        WHERE p.patient_id IS NOT NULL
          AND e.discharge_disposition
              IS DISTINCT FROM 'expired'
    ) AS hypothetical_indexes
FROM clinical.encounters e
LEFT JOIN clinical.patients p
    ON p.patient_id = e.patient_id
WHERE e.visit_type = 'inpatient'
  AND e.discharge_date IS NULL
  AND e.admission_date < DATE '2026-08-01';

\echo === F13: POSITIVE-CHARGE SETTLEMENT BY STATUS ===

SELECT
    payment_status,
    COUNT(*) AS positive_charge_bills,
    COUNT(*) FILTER (
        WHERE paid_amount = charge_amount
    ) AS fully_paid,
    COUNT(*) FILTER (
        WHERE paid_amount > 0
          AND paid_amount < charge_amount
    ) AS partially_paid,
    COUNT(*) FILTER (
        WHERE paid_amount = 0
    ) AS unpaid,
    COUNT(*) FILTER (
        WHERE paid_amount > charge_amount
    ) AS overpaid,
    COUNT(*) FILTER (
        WHERE paid_amount IS NULL OR paid_amount < 0
    ) AS other,
    ROUND(
        100.0 * COUNT(*) FILTER (
            WHERE paid_amount = charge_amount
        ) / COUNT(*), 2
    ) AS fully_paid_pct,
    ROUND(
        100.0 * COUNT(*) FILTER (
            WHERE paid_amount > 0
              AND paid_amount < charge_amount
        ) / COUNT(*), 2
    ) AS partially_paid_pct,
    ROUND(
        100.0 * COUNT(*) FILTER (
            WHERE paid_amount = 0
        ) / COUNT(*), 2
    ) AS unpaid_pct
FROM clinical.billing
WHERE charge_amount > 0
GROUP BY payment_status
ORDER BY payment_status;

\echo === F20: CLINICAL COVERAGE ===

WITH coverage AS (
    SELECT
        e.encounter_id,
        d.encounter_id IS NOT NULL AS has_diagnosis,
        p.encounter_id IS NOT NULL AS has_procedure,
        b.encounter_id IS NOT NULL AS has_bill
    FROM clinical.encounters e
    LEFT JOIN (
        SELECT DISTINCT encounter_id
        FROM clinical.diagnoses
    ) d USING (encounter_id)
    LEFT JOIN (
        SELECT DISTINCT encounter_id
        FROM clinical.procedures
    ) p USING (encounter_id)
    LEFT JOIN (
        SELECT DISTINCT encounter_id
        FROM clinical.billing
    ) b USING (encounter_id)
)
SELECT
    has_diagnosis,
    has_procedure,
    has_bill,
    COUNT(*) AS encounters
FROM coverage
GROUP BY has_diagnosis, has_procedure, has_bill
ORDER BY has_diagnosis, has_procedure, has_bill;

COMMIT;
