\set ON_ERROR_STOP on
\timing on

BEGIN READ ONLY;

\echo === 1. CELL-LEVEL SPECIALTY ATTRIBUTION COMPARISON ===

WITH linked AS (
    SELECT
        DATE_TRUNC('month', b.billed_at)::date
            AS billing_month,

        es.specialty_id AS encounter_specialty,
        ps.specialty_id AS provider_specialty,

        b.charge_amount,
        b.paid_amount

    FROM clinical.billing b

    LEFT JOIN clinical.encounters e
        ON b.encounter_id = e.encounter_id

    LEFT JOIN clinical.providers p
        ON e.provider_id = p.provider_id

    LEFT JOIN clinical.specialties es
        ON e.specialty_id = es.specialty_id

    LEFT JOIN clinical.specialties ps
        ON p.specialty_id = ps.specialty_id
),

attribution_methods AS (
    SELECT
        billing_month,
        encounter_specialty AS specialty_id,
        'encounter' AS method,
        charge_amount,
        paid_amount
    FROM linked

    UNION ALL

    SELECT
        billing_month,
        provider_specialty AS specialty_id,
        'provider' AS method,
        charge_amount,
        paid_amount
    FROM linked
),

comparison AS (
    SELECT
        billing_month,
        specialty_id,

        COUNT(*) FILTER (
            WHERE method = 'encounter'
        ) AS encounter_bills,

        COUNT(*) FILTER (
            WHERE method = 'provider'
        ) AS provider_bills,

        COALESCE(SUM(charge_amount) FILTER (
            WHERE method = 'encounter'
        ), 0) AS encounter_charges,

        COALESCE(SUM(charge_amount) FILTER (
            WHERE method = 'provider'
        ), 0) AS provider_charges,

        COALESCE(SUM(paid_amount) FILTER (
            WHERE method = 'encounter'
        ), 0) AS encounter_payments,

        COALESCE(SUM(paid_amount) FILTER (
            WHERE method = 'provider'
        ), 0) AS provider_payments

    FROM attribution_methods
    GROUP BY billing_month, specialty_id
),

deltas AS (
    SELECT
        *,
        provider_charges - encounter_charges
            AS charge_delta,

        provider_payments - encounter_payments
            AS payment_delta

    FROM comparison
)

SELECT
    COUNT(*) AS observed_cells,

    COUNT(*) FILTER (
        WHERE encounter_bills <> provider_bills
    ) AS cells_with_count_changes,

    COUNT(*) FILTER (
        WHERE charge_delta <> 0
    ) AS cells_with_charge_changes,

    COUNT(*) FILTER (
        WHERE payment_delta <> 0
    ) AS cells_with_payment_changes,

    SUM(encounter_charges) AS encounter_charge_total,
    SUM(provider_charges) AS provider_charge_total,

    SUM(encounter_payments) AS encounter_payment_total,
    SUM(provider_payments) AS provider_payment_total,

    SUM(charge_delta) AS net_charge_delta,
    SUM(payment_delta) AS net_payment_delta,

    MAX(ABS(charge_delta)) AS max_absolute_charge_delta,
    MAX(ABS(payment_delta)) AS max_absolute_payment_delta,

    SUM(ABS(charge_delta)) AS sum_absolute_charge_deltas,

    SUM(ABS(payment_delta)) AS sum_absolute_payment_deltas

FROM deltas;


\echo === 2. LARGEST SPECIALTY-MONTH CHARGE CHANGES ===

WITH attribution AS (
    SELECT
        DATE_TRUNC('month', b.billed_at)::date
            AS billing_month,

        es.specialty_id AS encounter_specialty,
        ps.specialty_id AS provider_specialty,

        b.charge_amount,
        b.paid_amount

    FROM clinical.billing b

    LEFT JOIN clinical.encounters e
        ON b.encounter_id = e.encounter_id

    LEFT JOIN clinical.providers p
        ON e.provider_id = p.provider_id

    LEFT JOIN clinical.specialties es
        ON e.specialty_id = es.specialty_id

    LEFT JOIN clinical.specialties ps
        ON p.specialty_id = ps.specialty_id
),

combined AS (
    SELECT
        billing_month,
        encounter_specialty AS specialty_id,
        charge_amount AS encounter_charges,
        0::numeric AS provider_charges,
        paid_amount AS encounter_payments,
        0::numeric AS provider_payments
    FROM attribution

    UNION ALL

    SELECT
        billing_month,
        provider_specialty,
        0::numeric,
        charge_amount,
        0::numeric,
        paid_amount
    FROM attribution
),

totals AS (
    SELECT
        billing_month,
        specialty_id,
        SUM(encounter_charges) AS encounter_charges,
        SUM(provider_charges) AS provider_charges,
        SUM(encounter_payments) AS encounter_payments,
        SUM(provider_payments) AS provider_payments
    FROM combined
    GROUP BY billing_month, specialty_id
)

SELECT
    t.billing_month,

    COALESCE(s.specialty_name, 'Unattributed')
        AS specialty,

    t.encounter_charges,
    t.provider_charges,

    t.provider_charges - t.encounter_charges
        AS charge_delta,

    ROUND(
        100 * (t.provider_charges - t.encounter_charges)
        / NULLIF(t.encounter_charges, 0),
        4
    ) AS charge_delta_pct,

    t.provider_payments - t.encounter_payments
        AS payment_delta

FROM totals t

LEFT JOIN clinical.specialties s
    ON t.specialty_id = s.specialty_id

WHERE t.provider_charges <> t.encounter_charges

ORDER BY ABS(
    t.provider_charges - t.encounter_charges
) DESC

LIMIT 15;


\echo === 3. MONTHLY PAYMENT-TO-CHARGE RATIO ===

SELECT
    DATE_TRUNC('month', billed_at)::date
        AS billing_month,

    COUNT(*) AS billing_records,

    SUM(charge_amount) AS charges,
    SUM(paid_amount) AS recorded_payments,

    ROUND(
        100 * SUM(paid_amount)
        / NULLIF(SUM(charge_amount), 0),
        4
    ) AS payment_to_charge_pct,

    COUNT(*) FILTER (
        WHERE paid_amount = 0
    ) AS zero_payment_records,

    ROUND(
        100.0 * COUNT(*) FILTER (
            WHERE paid_amount = 0
        ) / COUNT(*),
        4
    ) AS zero_payment_pct

FROM clinical.billing
GROUP BY 1
ORDER BY 1;


\echo === 4. VALID VERSUS ORPHAN ENCOUNTER ID RANGES ===

WITH bounds AS (
    SELECT
        MIN(encounter_id) AS valid_min,
        MAX(encounter_id) AS valid_max
    FROM clinical.encounters
),

orphans AS (
    SELECT b.*
    FROM clinical.billing b

    LEFT JOIN clinical.encounters e
        ON b.encounter_id = e.encounter_id

    WHERE b.encounter_id IS NOT NULL
      AND e.encounter_id IS NULL
)

SELECT
    v.valid_min,
    v.valid_max,

    COUNT(*) AS orphan_billing_records,

    COUNT(DISTINCT o.encounter_id)
        AS distinct_orphan_encounter_ids,

    MIN(o.encounter_id) AS orphan_min,
    MAX(o.encounter_id) AS orphan_max,

    COUNT(*) FILTER (
        WHERE o.encounter_id < v.valid_min
    ) AS below_valid_range,

    COUNT(*) FILTER (
        WHERE o.encounter_id BETWEEN
            v.valid_min AND v.valid_max
    ) AS within_valid_range,

    COUNT(*) FILTER (
        WHERE o.encounter_id > v.valid_max
    ) AS above_valid_range,

    MIN(o.billed_at) AS earliest_orphan_bill,
    MAX(o.billed_at) AS latest_orphan_bill,

    SUM(o.charge_amount) AS orphan_charges,
    SUM(o.paid_amount) AS orphan_payments

FROM orphans o
CROSS JOIN bounds v

GROUP BY v.valid_min, v.valid_max;


\echo === 5. ORPHAN BILLING BY MONTH ===

SELECT
    DATE_TRUNC('month', b.billed_at)::date
        AS billing_month,

    COUNT(*) AS orphan_records,

    COUNT(DISTINCT b.encounter_id)
        AS distinct_orphan_ids,

    SUM(b.charge_amount) AS orphan_charges,
    SUM(b.paid_amount) AS orphan_payments

FROM clinical.billing b

LEFT JOIN clinical.encounters e
    ON b.encounter_id = e.encounter_id

WHERE b.encounter_id IS NOT NULL
  AND e.encounter_id IS NULL

GROUP BY 1
ORDER BY 1;

COMMIT;
