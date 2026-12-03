\set ON_ERROR_STOP on
\timing on

BEGIN READ ONLY;

\echo === 1. STATUS VERSUS ACTUAL AMOUNTS ===

SELECT
    payment_status,
    COUNT(*) AS records,

    COUNT(*) FILTER (
        WHERE charge_amount < 0
    ) AS negative_charge,

    COUNT(*) FILTER (
        WHERE charge_amount > 0
          AND paid_amount = 0
    ) AS unpaid_positive_charge,

    COUNT(*) FILTER (
        WHERE charge_amount > 0
          AND paid_amount > 0
          AND paid_amount < charge_amount
    ) AS partially_paid_positive_charge,

    COUNT(*) FILTER (
        WHERE charge_amount > 0
          AND paid_amount = charge_amount
    ) AS fully_paid_positive_charge,

    COUNT(*) FILTER (
        WHERE charge_amount > 0
          AND paid_amount > charge_amount
    ) AS overpaid_positive_charge

FROM clinical.billing
GROUP BY payment_status
ORDER BY payment_status;


\echo === 2. FINANCIAL IMPACT OF AMOUNT ANOMALIES ===

SELECT
    CASE
        WHEN charge_amount < 0
            THEN 'negative_charge'
        WHEN charge_amount = 0
            THEN 'zero_charge'
        WHEN paid_amount < 0
            THEN 'negative_payment'
        WHEN paid_amount > charge_amount
            THEN 'overpayment'
        WHEN paid_amount = 0
            THEN 'unpaid'
        WHEN paid_amount = charge_amount
            THEN 'fully_paid'
        ELSE 'partially_paid'
    END AS amount_category,

    COUNT(*) AS records,
    SUM(charge_amount) AS charges,
    SUM(paid_amount) AS payments,
    SUM(charge_amount - paid_amount) AS difference

FROM clinical.billing
GROUP BY 1
ORDER BY records DESC;


\echo === 3. BILLING RECORDS PER ENCOUNTER ===

WITH per_encounter AS (
    SELECT
        encounter_id,
        COUNT(*) AS bill_count,
        SUM(charge_amount) AS charges,
        SUM(paid_amount) AS payments
    FROM clinical.billing
    GROUP BY encounter_id
)
SELECT
    bill_count,
    COUNT(*) AS referenced_encounters,
    SUM(bill_count) AS billing_records,
    SUM(charges) AS charges,
    SUM(payments) AS payments
FROM per_encounter
GROUP BY bill_count
ORDER BY bill_count;


\echo === 4. POTENTIAL EXACT PAYLOAD DUPLICATES ===

WITH duplicate_groups AS (
    SELECT
        encounter_id,
        charge_amount,
        paid_amount,
        payer_type,
        billed_at,
        payment_status,
        COUNT(*) AS copies

    FROM clinical.billing

    GROUP BY
        encounter_id,
        charge_amount,
        paid_amount,
        payer_type,
        billed_at,
        payment_status

    HAVING COUNT(*) > 1
)
SELECT
    COUNT(*) AS duplicate_groups,
    COALESCE(SUM(copies), 0) AS affected_records,
    COALESCE(SUM(copies - 1), 0) AS excess_copies,

    COALESCE(
        SUM((copies - 1) * charge_amount), 0
    ) AS hypothetical_charge_adjustment,

    COALESCE(
        SUM((copies - 1) * paid_amount), 0
    ) AS hypothetical_payment_adjustment

FROM duplicate_groups;


\echo === 5. ENCOUNTER BILLING COVERAGE ===

WITH per_encounter AS (
    SELECT
        e.encounter_id,
        COUNT(b.billing_id) AS billing_records
    FROM clinical.encounters e
    LEFT JOIN clinical.billing b
        ON b.encounter_id = e.encounter_id
    GROUP BY e.encounter_id
)
SELECT
    COUNT(*) AS clinical_encounters,

    COUNT(*) FILTER (
        WHERE billing_records = 0
    ) AS encounters_without_billing,

    COUNT(*) FILTER (
        WHERE billing_records = 1
    ) AS encounters_with_one_bill,

    COUNT(*) FILTER (
        WHERE billing_records > 1
    ) AS encounters_with_multiple_bills,

    SUM(billing_records) AS matched_billing_records

FROM per_encounter;


\echo === 6. BILLING DATE ATTRIBUTION ===

SELECT
    CASE
        WHEN e.admission_date IS NULL
            THEN 'missing_admission_date'
        WHEN b.billed_at < e.admission_date
            THEN 'billed_before_admission'
        WHEN DATE_TRUNC('month', b.billed_at)
           = DATE_TRUNC('month', e.admission_date)
            THEN 'same_month'
        ELSE 'billed_in_later_month'
    END AS date_relationship,

    COUNT(*) AS billing_records,
    SUM(b.charge_amount) AS charges,
    SUM(b.paid_amount) AS payments,

    MIN(b.billed_at - e.admission_date)
        AS minimum_day_gap,

    MAX(b.billed_at - e.admission_date)
        AS maximum_day_gap

FROM clinical.billing b
JOIN clinical.encounters e
    ON b.encounter_id = e.encounter_id

GROUP BY 1
ORDER BY billing_records DESC;


\echo === 7. SPECIALTY ATTRIBUTION SENSITIVITY ===

SELECT
    CASE
        WHEN p.provider_id IS NULL
            THEN 'unmatched_provider'
        WHEN p.specialty_id IS NULL
            THEN 'missing_provider_specialty'
        WHEN e.specialty_id IS DISTINCT FROM p.specialty_id
            THEN 'specialty_disagreement'
        ELSE 'specialty_agreement'
    END AS attribution_relationship,

    COUNT(*) AS billing_records,
    SUM(b.charge_amount) AS charges,
    SUM(b.paid_amount) AS payments

FROM clinical.billing b

JOIN clinical.encounters e
    ON b.encounter_id = e.encounter_id

LEFT JOIN clinical.providers p
    ON e.provider_id = p.provider_id

GROUP BY 1
ORDER BY billing_records DESC;

COMMIT;
