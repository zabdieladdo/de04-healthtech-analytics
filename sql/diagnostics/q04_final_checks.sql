\set ON_ERROR_STOP on
\timing on

BEGIN READ ONLY;

\echo === 1. DUPLICATE AND ORPHAN OVERLAP ===

WITH ranked AS (
    SELECT
        b.*,
        ROW_NUMBER() OVER (
            PARTITION BY
                encounter_id,
                charge_amount,
                paid_amount,
                payer_type,
                billed_at,
                payment_status
            ORDER BY billing_id
        ) AS copy_number
    FROM clinical.billing b
)
SELECT
    CASE
        WHEN e.encounter_id IS NULL
            THEN 'orphan'
        ELSE 'matched'
    END AS attribution,

    COUNT(*) AS excess_copies,
    SUM(r.charge_amount) AS excess_charges,
    SUM(r.paid_amount) AS excess_payments

FROM ranked r
LEFT JOIN clinical.encounters e
    ON r.encounter_id = e.encounter_id

WHERE r.copy_number > 1
GROUP BY 1
ORDER BY 1;


\echo === 2. DUPLICATE CONCENTRATION ===

WITH ranked AS (
    SELECT
        b.*,
        ROW_NUMBER() OVER (
            PARTITION BY
                encounter_id,
                charge_amount,
                paid_amount,
                payer_type,
                billed_at,
                payment_status
            ORDER BY billing_id
        ) AS copy_number
    FROM clinical.billing b
),
grouped AS (
    SELECT
        DATE_TRUNC('month', r.billed_at)::date
            AS billing_month,

        COALESCE(
            s.specialty_name,
            'Unattributed'
        ) AS specialty,

        COUNT(*) AS billing_records,

        COUNT(*) FILTER (
            WHERE r.copy_number > 1
        ) AS excess_copies,

        SUM(r.charge_amount) AS source_charges,

        COALESCE(
            SUM(r.charge_amount) FILTER (
                WHERE r.copy_number > 1
            ), 0
        ) AS excess_charges,

        COALESCE(
            SUM(r.paid_amount) FILTER (
                WHERE r.copy_number > 1
            ), 0
        ) AS excess_payments

    FROM ranked r

    LEFT JOIN clinical.encounters e
        ON r.encounter_id = e.encounter_id

    LEFT JOIN clinical.specialties s
        ON e.specialty_id = s.specialty_id

    GROUP BY 1, 2
)
SELECT
    *,
    ROUND(
        100 * excess_charges
        / NULLIF(source_charges, 0),
        4
    ) AS charge_impact_pct

FROM grouped
WHERE excess_copies > 0
ORDER BY ABS(excess_charges) DESC
LIMIT 15;


\echo === 3. CLINICAL AND BILLING COVERAGE OVERLAP ===


WITH dx AS (
    SELECT DISTINCT encounter_id
    FROM clinical.diagnoses
),
px AS (
    SELECT DISTINCT encounter_id
    FROM clinical.procedures
),
bl AS (
    SELECT DISTINCT encounter_id
    FROM clinical.billing
)
SELECT
    dx.encounter_id IS NOT NULL AS has_diagnosis,
    px.encounter_id IS NOT NULL AS has_procedure,
    bl.encounter_id IS NOT NULL AS has_billing,
    COUNT(*) AS encounters
FROM clinical.encounters e
LEFT JOIN dx USING (encounter_id)
LEFT JOIN px USING (encounter_id)
LEFT JOIN bl USING (encounter_id)
GROUP BY 1, 2, 3
ORDER BY 1, 2, 3;

COMMIT;
