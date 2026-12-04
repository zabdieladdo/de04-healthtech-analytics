
-- ============================================================
-- 008. LOAD ENCOUNTER PROCEDURE BRIDGE
-- Grain: one encounter and procedure code pair.
-- Run inside the driver's T3 transaction.
-- ============================================================

-- 1. Clear previous rebuildable results.

DELETE FROM reporting.bridge_encounter_procedure;

DELETE FROM reporting.data_quality_exception
WHERE source_table = 'procedures'
  AND exception_code IN (
      'missing_encounter_id',
      'orphan_encounter',
      'missing_procedure_code',
      'unmapped_procedure_code'
  );


-- 2. Record excluded source records explicitly.

INSERT INTO reporting.data_quality_exception (
    source_table,
    source_record_id,
    exception_code,
    disposition,
    details
)
SELECT
    'procedures',
    p.procedure_id,

    CASE
        WHEN p.encounter_id IS NULL
            THEN 'missing_encounter_id'
        WHEN fe.encounter_id IS NULL
            THEN 'orphan_encounter'
        WHEN p.cpt_code IS NULL
            THEN 'missing_procedure_code'
        ELSE 'unmapped_procedure_code'
    END,

    'excluded',

    jsonb_build_object(
        'encounter_id', p.encounter_id,
        'cpt_code', p.cpt_code,
        'procedure_id', p.procedure_id
    )

FROM clinical.procedures p

LEFT JOIN reporting.fact_encounter fe
    ON fe.encounter_id = p.encounter_id

LEFT JOIN reporting.dim_procedure dp
    ON dp.cpt_code = p.cpt_code

WHERE p.encounter_id IS NULL
   OR fe.encounter_id IS NULL
   OR p.cpt_code IS NULL
   OR dp.cpt_code IS NULL;


-- 3. Build one row per encounter/procedure pair.

INSERT INTO reporting.bridge_encounter_procedure (
    encounter_id,
    cpt_code,
    source_row_count
)
SELECT
    p.encounter_id,
    p.cpt_code,
    COUNT(*)::BIGINT

FROM clinical.procedures p

JOIN reporting.fact_encounter fe
    ON fe.encounter_id = p.encounter_id

JOIN reporting.dim_procedure dp
    ON dp.cpt_code = p.cpt_code

GROUP BY
    p.encounter_id,
    p.cpt_code;


-- 4. Reconciliation and acceptance assertions.

DO $$
DECLARE
    source_count BIGINT;
    accounted_count BIGINT;
    excluded_count BIGINT;
    bridge_count BIGINT;
BEGIN

    SELECT COUNT(*)
    INTO source_count
    FROM clinical.procedures;

    SELECT COALESCE(SUM(source_row_count), 0)
    INTO accounted_count
    FROM reporting.bridge_encounter_procedure;

    SELECT COUNT(DISTINCT source_record_id)
    INTO excluded_count
    FROM reporting.data_quality_exception
    WHERE source_table = 'procedures'
      AND disposition = 'excluded'
      AND exception_code IN (
          'missing_encounter_id',
          'orphan_encounter',
          'missing_procedure_code',
          'unmapped_procedure_code'
      );

    SELECT COUNT(*)
    INTO bridge_count
    FROM reporting.bridge_encounter_procedure;

    IF source_count <> accounted_count + excluded_count THEN
        RAISE EXCEPTION
            'Procedure reconciliation failed: source %, bridge-accounted %, excluded %',
            source_count,
            accounted_count,
            excluded_count;
    END IF;

    IF EXISTS (
        SELECT 1
        FROM reporting.bridge_encounter_procedure
        WHERE source_row_count <= 0
    ) THEN
        RAISE EXCEPTION
            'Invalid procedure bridge source count';
    END IF;

    RAISE NOTICE
        'Procedure bridge passed: % pairs, % source rows, % excluded records',
        bridge_count,
        accounted_count,
        excluded_count;

END;
$$;
