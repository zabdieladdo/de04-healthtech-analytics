
-- ============================================================
-- 006. LOAD FACT BILLING
-- Grain: exactly one source billing record.
-- Preserve orphan records and identify duplicate candidates.
-- Run inside the driver's T3 transaction.
-- ============================================================

SET LOCAL search_path TO reporting, clinical, public;

-- Fail explicitly if mandatory financial fields are missing.
DO $$
BEGIN
    IF EXISTS (
        SELECT 1
        FROM clinical.billing
        WHERE charge_amount IS NULL
           OR paid_amount IS NULL
           OR billed_at IS NULL
    ) THEN
        RAISE EXCEPTION
            'Billing source contains missing mandatory financial fields';
    END IF;
END;
$$;

-- Rank identical non-ID payload groups.
-- Lowest billing_id is the retained representative.
WITH ranked_billing AS (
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
        ) AS duplicate_rank
    FROM clinical.billing b
)

INSERT INTO reporting.fact_billing (
    billing_id,
    source_encounter_id,
    encounter_id,
    charge_amount,
    paid_amount,
    payer_type,
    billed_at,
    payment_status,
    is_duplicate_candidate
)
SELECT
    b.billing_id,
    b.encounter_id,
    fe.encounter_id,
    b.charge_amount,
    b.paid_amount,
    b.payer_type,
    b.billed_at,
    b.payment_status,
    (b.duplicate_rank > 1)
FROM ranked_billing b
LEFT JOIN reporting.fact_encounter fe
    ON fe.encounter_id = b.encounter_id

ON CONFLICT (billing_id)
DO UPDATE SET
    source_encounter_id = EXCLUDED.source_encounter_id,
    encounter_id = EXCLUDED.encounter_id,
    charge_amount = EXCLUDED.charge_amount,
    paid_amount = EXCLUDED.paid_amount,
    payer_type = EXCLUDED.payer_type,
    billed_at = EXCLUDED.billed_at,
    payment_status = EXCLUDED.payment_status,
    is_duplicate_candidate =
        EXCLUDED.is_duplicate_candidate;


-- ============================================================
-- RECORD ORPHAN BILLING EXCEPTIONS
-- All source records remain retained.
-- ============================================================

INSERT INTO reporting.data_quality_exception (
    source_table,
    source_record_id,
    exception_code,
    disposition,
    details
)
SELECT
    'billing',
    b.billing_id,
    'orphan_encounter',
    'retained',
    jsonb_build_object(
        'source_encounter_id', b.encounter_id,
        'reason', 'No matching reporting encounter'
    )
FROM clinical.billing b
LEFT JOIN reporting.fact_encounter fe
    ON fe.encounter_id = b.encounter_id
WHERE b.encounter_id IS NOT NULL
  AND fe.encounter_id IS NULL

ON CONFLICT (
    source_table,
    source_record_id,
    exception_code
)
DO UPDATE SET
    disposition = EXCLUDED.disposition,
    details = EXCLUDED.details;


-- ============================================================
-- ACCEPTANCE ASSERTIONS
-- ============================================================

DO $$
DECLARE
    source_count BIGINT;
    loaded_count BIGINT;
    orphan_count BIGINT;
    duplicate_count BIGINT;
BEGIN
    SELECT COUNT(*)
    INTO source_count
    FROM clinical.billing;

    SELECT COUNT(*)
    INTO loaded_count
    FROM reporting.fact_billing;

    SELECT COUNT(*)
    INTO orphan_count
    FROM reporting.fact_billing
    WHERE source_encounter_id IS NOT NULL
      AND encounter_id IS NULL;

    SELECT COUNT(*)
    INTO duplicate_count
    FROM reporting.fact_billing
    WHERE is_duplicate_candidate;

    IF source_count <> loaded_count THEN
        RAISE EXCEPTION
            'Billing reconciliation failed: source %, loaded %',
            source_count,
            loaded_count;
    END IF;

    IF orphan_count <> (
        SELECT COUNT(*)
        FROM reporting.data_quality_exception
        WHERE source_table = 'billing'
          AND exception_code = 'orphan_encounter'
          AND disposition = 'retained'
    ) THEN
        RAISE EXCEPTION
            'Orphan billing exception reconciliation failed';
    END IF;

    RAISE NOTICE
        'Billing loaded: %, orphan records: %, duplicate candidates: %',
        loaded_count,
        orphan_count,
        duplicate_count;
END;
$$;
