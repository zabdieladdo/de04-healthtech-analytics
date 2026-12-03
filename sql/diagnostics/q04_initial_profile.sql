\set ON_ERROR_STOP on
\timing on

BEGIN READ ONLY;

\echo === 1. BILLING FINANCIAL PROFILE ===

SELECT
    COUNT(*) AS billing_records,
    COUNT(DISTINCT encounter_id) AS referenced_encounters,

    MIN(billed_at) AS earliest_bill,
    MAX(billed_at) AS latest_bill,

    COUNT(*) FILTER (
        WHERE billed_at IS NULL
    ) AS missing_billing_date,

    COUNT(*) FILTER (
        WHERE charge_amount IS NULL
    ) AS missing_charge,

    COUNT(*) FILTER (
        WHERE paid_amount IS NULL
    ) AS missing_paid,

    SUM(charge_amount) AS total_charged,
    SUM(paid_amount) AS total_paid,

    MIN(charge_amount) AS minimum_charge,
    MAX(charge_amount) AS maximum_charge,

    MIN(paid_amount) AS minimum_paid,
    MAX(paid_amount) AS maximum_paid

FROM clinical.billing;


\echo === 2. AMOUNT ANOMALIES ===

SELECT
    COUNT(*) FILTER (
        WHERE charge_amount < 0
    ) AS negative_charges,

    COUNT(*) FILTER (
        WHERE charge_amount = 0
    ) AS zero_charges,

    COUNT(*) FILTER (
        WHERE paid_amount < 0
    ) AS negative_payments,

    COUNT(*) FILTER (
        WHERE paid_amount = 0
    ) AS zero_payments,

    COUNT(*) FILTER (
        WHERE paid_amount > charge_amount
    ) AS paid_exceeds_charge,

    COUNT(*) FILTER (
        WHERE paid_amount = charge_amount
    ) AS paid_equals_charge,

    COUNT(*) FILTER (
        WHERE paid_amount < charge_amount
    ) AS paid_below_charge

FROM clinical.billing;


\echo === 3. PAYMENT STATUS PROFILE ===

SELECT
    payment_status,
    COUNT(*) AS billing_records,
    COUNT(*) FILTER (
        WHERE charge_amount IS NULL
    ) AS missing_charge,
    COUNT(*) FILTER (
        WHERE paid_amount IS NULL
    ) AS missing_paid,
    SUM(charge_amount) AS total_charged,
    SUM(paid_amount) AS total_paid,
    SUM(charge_amount - paid_amount)
        AS paired_amount_difference
FROM clinical.billing
GROUP BY payment_status
ORDER BY billing_records DESC;


\echo === 4. PAYER PROFILE ===

SELECT
    payer_type,
    COUNT(*) AS billing_records,
    SUM(charge_amount) AS total_charged,
    SUM(paid_amount) AS total_paid
FROM clinical.billing
GROUP BY payer_type
ORDER BY billing_records DESC;


\echo === 5. FINANCIAL ATTRIBUTION ===

WITH classified AS (
    SELECT
        b.*,
        CASE
            WHEN b.encounter_id IS NULL
                THEN 'missing_encounter_reference'
            WHEN e.encounter_id IS NULL
                THEN 'orphan_billing'
            WHEN e.specialty_id IS NULL
                THEN 'missing_specialty'
            WHEN s.specialty_id IS NULL
                THEN 'unmapped_specialty'
            ELSE 'attributed'
        END AS attribution_status

    FROM clinical.billing b

    LEFT JOIN clinical.encounters e
        ON b.encounter_id = e.encounter_id

    LEFT JOIN clinical.specialties s
        ON e.specialty_id = s.specialty_id
)

SELECT
    attribution_status,
    COUNT(*) AS billing_records,
    COUNT(charge_amount) AS known_charges,
    COUNT(paid_amount) AS known_payments,
    SUM(charge_amount) AS total_charged,
    SUM(paid_amount) AS total_paid,

    ROUND(
        100 * SUM(charge_amount)
        / NULLIF(SUM(SUM(charge_amount)) OVER (), 0),
        4
    ) AS share_of_known_charges_pct,

    ROUND(
        100 * SUM(paid_amount)
        / NULLIF(SUM(SUM(paid_amount)) OVER (), 0),
        4
    ) AS share_of_known_payments_pct

FROM classified
GROUP BY attribution_status
ORDER BY billing_records DESC;

COMMIT;
