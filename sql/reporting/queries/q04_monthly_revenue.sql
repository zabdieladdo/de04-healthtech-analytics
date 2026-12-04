\set ON_ERROR_STOP on

-- ============================================================
-- Q04: Monthly charges and recorded payments by specialty
-- REPORTING MODEL VERSION
--
-- Grain: one billing month and specialty category.
--
-- Duplicate policies:
-- as_recorded: retain all billing records.
-- net: hypothetical removal of suspected duplicate candidates.
--
-- IMPORTANT:
-- Hypothetical deduplication is not recognized net revenue.
-- Currency and accounting recognition rules remain unconfirmed.
-- ============================================================

\if :{?duplicate_policy}
\else
    \set duplicate_policy as_recorded
\endif

BEGIN TRANSACTION ISOLATION LEVEL REPEATABLE READ READ ONLY;

-- Validate policy.
SELECT
    :'duplicate_policy' IN ('as_recorded', 'net')
        AS valid_policy
\gset

\if :valid_policy
\else
    DO $$
    BEGIN
        RAISE EXCEPTION USING
            ERRCODE = '22023',
            MESSAGE = 'duplicate_policy must be as_recorded or net';
    END;
    $$;
\endif

-- Reject empty billing extracts.
SELECT EXISTS (
    SELECT 1 FROM reporting.fact_billing
) AS billing_not_empty
\gset

\if :billing_not_empty
\else
    DO $$
    BEGIN
        RAISE EXCEPTION USING
            ERRCODE = '22023',
            MESSAGE = 'Billing table is empty; reporting period cannot be determined';
    END;
    $$;
\endif

WITH attributed AS (
    SELECT
        b.billing_id,
        DATE_TRUNC('month', b.billed_at)::date
            AS billing_month,

        s.specialty_id,

        CASE
            WHEN b.source_encounter_id IS NULL
                THEN 'missing_encounter_reference'
            WHEN b.encounter_id IS NULL
                THEN 'orphan_encounter_reference'
            WHEN e.source_specialty_id IS NULL
                THEN 'missing_specialty_reference'
            WHEN s.specialty_id IS NULL
                THEN 'unmapped_specialty_reference'
            ELSE 'attributed'
        END AS attribution_status,

        b.charge_amount,
        b.paid_amount,
        b.is_duplicate_candidate

    FROM reporting.fact_billing b

    LEFT JOIN reporting.fact_encounter e
        ON b.encounter_id = e.encounter_id

    LEFT JOIN reporting.dim_specialty s
        ON e.specialty_id = s.specialty_id
),

monthly_totals AS (
    SELECT
        billing_month,
        specialty_id,

        COUNT(*) AS billing_records,

        SUM(charge_amount) AS total_charged,
        SUM(paid_amount) AS total_paid,

        COUNT(*) FILTER (
            WHERE attribution_status =
                'missing_encounter_reference'
        ) AS missing_encounter_records,

        COUNT(*) FILTER (
            WHERE attribution_status =
                'orphan_encounter_reference'
        ) AS orphan_encounter_records,

        COUNT(*) FILTER (
            WHERE attribution_status =
                'missing_specialty_reference'
        ) AS missing_specialty_records,

        COUNT(*) FILTER (
            WHERE attribution_status =
                'unmapped_specialty_reference'
        ) AS unmapped_specialty_records,

        COUNT(*) FILTER (
            WHERE is_duplicate_candidate
        ) AS suspected_excess_records,

        SUM(charge_amount) FILTER (
            WHERE is_duplicate_candidate
        ) AS suspected_excess_charges,

        SUM(paid_amount) FILTER (
            WHERE is_duplicate_candidate
        ) AS suspected_excess_payments

    FROM attributed
    GROUP BY billing_month, specialty_id
),

date_bounds AS (
    SELECT
        DATE_TRUNC('month', MIN(billed_at)) AS first_month,
        DATE_TRUNC('month', MAX(billed_at)) AS last_month
    FROM reporting.fact_billing
),

months AS (
    SELECT
        GENERATE_SERIES(
            first_month,
            last_month,
            INTERVAL '1 month'
        )::date AS billing_month
    FROM date_bounds
),

specialty_groups AS (
    SELECT
        specialty_id,
        specialty_name
    FROM reporting.dim_specialty

    UNION ALL

    SELECT
        NULL::integer,
        'Unattributed'::text
),

reporting_grid AS (
    SELECT
        m.billing_month,
        s.specialty_id,
        s.specialty_name
    FROM months m
    CROSS JOIN specialty_groups s
),

filled AS (
    SELECT
        g.billing_month,
        g.specialty_id,
        g.specialty_name,

        COALESCE(t.billing_records, 0)
            AS billing_records,

        COALESCE(t.total_charged, 0)::numeric
            AS total_charged,

        COALESCE(t.total_paid, 0)::numeric
            AS total_paid,

        COALESCE(t.missing_encounter_records, 0)
            AS missing_encounter_records,

        COALESCE(t.orphan_encounter_records, 0)
            AS orphan_encounter_records,

        COALESCE(t.missing_specialty_records, 0)
            AS missing_specialty_records,

        COALESCE(t.unmapped_specialty_records, 0)
            AS unmapped_specialty_records,

        COALESCE(t.suspected_excess_records, 0)
            AS suspected_excess_records,

        COALESCE(t.suspected_excess_charges, 0)::numeric
            AS suspected_excess_charges,

        COALESCE(t.suspected_excess_payments, 0)::numeric
            AS suspected_excess_payments

    FROM reporting_grid g

    LEFT JOIN monthly_totals t
        ON g.billing_month = t.billing_month
        AND g.specialty_id IS NOT DISTINCT FROM t.specialty_id
),

measures AS (
    SELECT
        *,

        total_charged - total_paid
            AS charge_payment_difference,

        billing_records - suspected_excess_records
            AS hypothetical_dedup_records,

        total_charged - suspected_excess_charges
            AS hypothetical_dedup_charges,

        total_paid - suspected_excess_payments
            AS hypothetical_dedup_payments

    FROM filled
)

SELECT
    billing_month,
    specialty_id,
    specialty_name,

    billing_records,
    total_charged,
    total_paid,
    charge_payment_difference,

    missing_encounter_records,
    orphan_encounter_records,
    missing_specialty_records,
    unmapped_specialty_records,

    suspected_excess_records,
    suspected_excess_charges,
    suspected_excess_payments,

    hypothetical_dedup_records,
    hypothetical_dedup_charges,
    hypothetical_dedup_payments,

    :'duplicate_policy'::text AS duplicate_policy,

    CASE
        WHEN :'duplicate_policy' = 'net'
            THEN hypothetical_dedup_records
        ELSE billing_records
    END AS headline_billing_records,

    CASE
        WHEN :'duplicate_policy' = 'net'
            THEN hypothetical_dedup_charges
        ELSE total_charged
    END AS headline_charges,

    CASE
        WHEN :'duplicate_policy' = 'net'
            THEN hypothetical_dedup_payments
        ELSE total_paid
    END AS headline_payments

FROM measures

ORDER BY
    billing_month,
    specialty_id NULLS LAST;

COMMIT;
