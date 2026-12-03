\set ON_ERROR_STOP on
\pset pager off
\timing on

BEGIN TRANSACTION ISOLATION LEVEL REPEATABLE READ READ ONLY;

\echo === 1. SPECIALTY AND PROVIDER BILLING RECONCILIATION ===

WITH bill_counts AS (
    SELECT
        encounter_id,
        COUNT(*) AS bill_count,
        SUM(charge_amount) AS charges
    FROM clinical.billing
    GROUP BY encounter_id
),
classified AS (
    SELECT
        e.encounter_id,
        CASE
            WHEN p.provider_id IS NULL
                THEN 'unmatched_provider'
            WHEN e.specialty_id IS DISTINCT FROM p.specialty_id
                THEN 'specialty_disagreement'
            ELSE 'specialty_agreement'
        END AS attribution_group,
        COALESCE(b.bill_count, 0) AS bill_count,
        COALESCE(b.charges, 0) AS charges
    FROM clinical.encounters e
    LEFT JOIN clinical.providers p
        ON p.provider_id = e.provider_id
    LEFT JOIN bill_counts b
        ON b.encounter_id = e.encounter_id
)
SELECT
    attribution_group,
    COUNT(*) AS encounters,
    COUNT(*) FILTER (
        WHERE bill_count = 0
    ) AS without_bill,
    COUNT(*) FILTER (
        WHERE bill_count = 1
    ) AS with_one_bill,
    COUNT(*) FILTER (
        WHERE bill_count > 1
    ) AS with_multiple_bills,
    COUNT(*) FILTER (
        WHERE bill_count > 0
    ) AS billed_encounters,
    SUM(bill_count) AS billing_records,
    SUM(GREATEST(bill_count - 1, 0)) AS additional_bills,
    SUM(charges) AS charges
FROM classified
GROUP BY attribution_group
ORDER BY attribution_group;

\echo === 2. ORPHAN PATIENT IDENTIFIERS ===

SELECT
    COUNT(*) FILTER (
        WHERE e.patient_id IS NOT NULL
          AND p.patient_id IS NULL
    ) AS orphan_encounters,
    COUNT(DISTINCT e.patient_id) FILTER (
        WHERE p.patient_id IS NULL
    ) AS distinct_orphan_patient_ids,
    COUNT(*) FILTER (
        WHERE e.patient_id IS NULL
    ) AS missing_patient_ids
FROM clinical.encounters e
LEFT JOIN clinical.patients p
    ON p.patient_id = e.patient_id;

\echo === 3. Q03 SEQUENTIAL ELIGIBILITY WATERFALL ===

WITH inpatient AS (
    SELECT
        e.*,
        p.patient_id IS NOT NULL AS matched_patient
    FROM clinical.encounters e
    LEFT JOIN clinical.patients p
        ON p.patient_id = e.patient_id
    WHERE e.visit_type = 'inpatient'
),
valid_dates AS (
    SELECT *
    FROM inpatient
    WHERE discharge_date IS NOT NULL
      AND discharge_date >= admission_date
),
matched AS (
    SELECT *
    FROM valid_dates
    WHERE matched_patient
),
complete_followup AS (
    SELECT *
    FROM matched
    WHERE discharge_date <= DATE '2026-08-31' - 30
),
non_expired AS (
    SELECT *
    FROM complete_followup
    WHERE discharge_disposition IS DISTINCT FROM 'expired'
),
non_planned AS (
    SELECT *
    FROM non_expired
    WHERE discharge_disposition
        IS DISTINCT FROM 'planned_readmission'
),
stages AS (
    SELECT 1 AS stage, 'All inpatient encounters' AS population,
           COUNT(*) AS records FROM inpatient
    UNION ALL
    SELECT 2, 'Valid discharge chronology',
           COUNT(*) FROM valid_dates
    UNION ALL
    SELECT 3, 'Matched patients',
           COUNT(*) FROM matched
    UNION ALL
    SELECT 4, 'Complete 30-day follow-up',
           COUNT(*) FROM complete_followup
    UNION ALL
    SELECT 5, 'Non-expired indexes',
           COUNT(*) FROM non_expired
    UNION ALL
    SELECT 6, 'Non-planned indexes',
           COUNT(*) FROM non_planned
)
SELECT
    stage,
    population,
    records,
    records - LAG(records) OVER (
        ORDER BY stage
    ) AS change_from_previous
FROM stages
ORDER BY stage;

COMMIT;
