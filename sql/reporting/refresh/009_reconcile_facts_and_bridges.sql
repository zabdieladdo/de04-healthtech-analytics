
-- ============================================================
-- 009. FINAL FACT AND BRIDGE RECONCILIATION
-- Run inside the driver's T3 transaction.
-- ============================================================

DO $$
DECLARE
    source_encounters BIGINT;
    loaded_encounters BIGINT;

    source_billing BIGINT;
    loaded_billing BIGINT;
    orphan_billing BIGINT;

    source_diagnoses BIGINT;
    accounted_diagnoses BIGINT;
    diagnosis_pairs BIGINT;

    source_procedures BIGINT;
    accounted_procedures BIGINT;
    procedure_pairs BIGINT;

BEGIN

    -- ENCOUNTERS
    SELECT COUNT(*) INTO source_encounters
    FROM clinical.encounters;

    SELECT COUNT(*) INTO loaded_encounters
    FROM reporting.fact_encounter;

    IF source_encounters <> loaded_encounters THEN
        RAISE EXCEPTION
            'Encounter mismatch: source %, loaded %',
            source_encounters, loaded_encounters;
    END IF;


    -- BILLING
    SELECT COUNT(*) INTO source_billing
    FROM clinical.billing;

    SELECT COUNT(*) INTO loaded_billing
    FROM reporting.fact_billing;

    SELECT COUNT(*) INTO orphan_billing
    FROM reporting.fact_billing
    WHERE source_encounter_id IS NOT NULL
      AND encounter_id IS NULL;

    IF source_billing <> loaded_billing THEN
        RAISE EXCEPTION
            'Billing mismatch: source %, loaded %',
            source_billing, loaded_billing;
    END IF;


    -- DIAGNOSES
    SELECT COUNT(*) INTO source_diagnoses
    FROM clinical.diagnoses;

    SELECT COALESCE(SUM(source_row_count), 0)
    INTO accounted_diagnoses
    FROM reporting.bridge_encounter_diagnosis;

    SELECT COUNT(*) INTO diagnosis_pairs
    FROM reporting.bridge_encounter_diagnosis;

    IF source_diagnoses <> accounted_diagnoses THEN
        RAISE EXCEPTION
            'Diagnosis mismatch: source %, accounted %',
            source_diagnoses, accounted_diagnoses;
    END IF;


    -- PROCEDURES
    SELECT COUNT(*) INTO source_procedures
    FROM clinical.procedures;

    SELECT COALESCE(SUM(source_row_count), 0)
    INTO accounted_procedures
    FROM reporting.bridge_encounter_procedure;

    SELECT COUNT(*) INTO procedure_pairs
    FROM reporting.bridge_encounter_procedure;

    IF source_procedures <> accounted_procedures THEN
        RAISE EXCEPTION
            'Procedure mismatch: source %, accounted %',
            source_procedures, accounted_procedures;
    END IF;


    -- FINAL ACCEPTANCE
    RAISE NOTICE '========================================';
    RAISE NOTICE 'FACT AND BRIDGE RECONCILIATION';
    RAISE NOTICE '========================================';

    RAISE NOTICE 'Encounters: % / %',
        loaded_encounters, source_encounters;

    RAISE NOTICE 'Billing: % / %',
        loaded_billing, source_billing;

    RAISE NOTICE 'Orphan billing records retained: %',
        orphan_billing;

    RAISE NOTICE 'Diagnosis pairs: %',
        diagnosis_pairs;

    RAISE NOTICE 'Diagnosis source rows accounted: %',
        accounted_diagnoses;

    RAISE NOTICE 'Procedure pairs: %',
        procedure_pairs;

    RAISE NOTICE 'Procedure source rows accounted: %',
        accounted_procedures;

    RAISE NOTICE 'ALL FACT AND BRIDGE RECONCILIATIONS PASSED';

END;
$$;
