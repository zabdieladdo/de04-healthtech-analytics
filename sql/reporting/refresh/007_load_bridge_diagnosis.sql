
-- ============================================================
-- 007. LOAD ENCOUNTER DIAGNOSIS BRIDGE
-- Grain: one encounter and canonical diagnosis pair.
-- Run inside the driver's T3 transaction.
-- ============================================================

-- 1. Validate source data.

DO $$
BEGIN
    IF EXISTS (
        SELECT 1
        FROM clinical.diagnoses
        WHERE is_primary IS NULL
    ) THEN
        RAISE EXCEPTION
            'Diagnosis source contains NULL primary flags';
    END IF;

    IF EXISTS (
        SELECT 1
        FROM clinical.diagnoses d
        LEFT JOIN reporting.diagnosis_code_map m
            ON m.raw_code = d.icd10_code
        WHERE m.raw_code IS NULL
    ) THEN
        RAISE EXCEPTION
            'Unmapped diagnosis source codes detected';
    END IF;

    IF EXISTS (
        SELECT 1
        FROM clinical.diagnoses d
        LEFT JOIN reporting.fact_encounter fe
            ON fe.encounter_id = d.encounter_id
        WHERE fe.encounter_id IS NULL
    ) THEN
        RAISE EXCEPTION
            'Diagnosis records reference missing reporting encounters';
    END IF;
END;
$$;


-- 2. Clear previous rebuildable results.

DELETE FROM reporting.bridge_encounter_diagnosis;

DELETE FROM reporting.data_quality_exception
WHERE source_table = 'diagnoses'
  AND exception_code = 'duplicate_canonical_pair';


-- 3. Record source rows collapsed into canonical pairs.

WITH mapped AS (
    SELECT
        d.diagnosis_id,
        d.encounter_id,
        m.canonical_code,

        ROW_NUMBER() OVER (
            PARTITION BY
                d.encounter_id,
                m.canonical_code
            ORDER BY d.diagnosis_id
        ) AS pair_rank

    FROM clinical.diagnoses d

    JOIN reporting.diagnosis_code_map m
        ON m.raw_code = d.icd10_code
)

INSERT INTO reporting.data_quality_exception (
    source_table,
    source_record_id,
    exception_code,
    disposition,
    details
)
SELECT
    'diagnoses',
    diagnosis_id,
    'duplicate_canonical_pair',
    'collapsed',
    jsonb_build_object(
        'encounter_id', encounter_id,
        'canonical_code', canonical_code
    )
FROM mapped
WHERE pair_rank > 1;


-- 4. Build one row per encounter/canonical diagnosis pair.

INSERT INTO reporting.bridge_encounter_diagnosis (
    encounter_id,
    icd10_code,
    is_primary,
    source_row_count
)
SELECT
    d.encounter_id,
    m.canonical_code,
    BOOL_OR(d.is_primary),
    COUNT(*)::BIGINT

FROM clinical.diagnoses d

JOIN reporting.diagnosis_code_map m
    ON m.raw_code = d.icd10_code

JOIN reporting.fact_encounter fe
    ON fe.encounter_id = d.encounter_id

GROUP BY
    d.encounter_id,
    m.canonical_code;


-- 5. Reconciliation and acceptance assertions.

DO $$
DECLARE
    source_count BIGINT;
    accounted_count BIGINT;
    bridge_count BIGINT;
    collapsed_count BIGINT;
BEGIN

    SELECT COUNT(*)
    INTO source_count
    FROM clinical.diagnoses;

    SELECT COALESCE(SUM(source_row_count), 0)
    INTO accounted_count
    FROM reporting.bridge_encounter_diagnosis;

    SELECT COUNT(*)
    INTO bridge_count
    FROM reporting.bridge_encounter_diagnosis;

    SELECT COUNT(*)
    INTO collapsed_count
    FROM reporting.data_quality_exception
    WHERE source_table = 'diagnoses'
      AND exception_code = 'duplicate_canonical_pair'
      AND disposition = 'collapsed';

    IF source_count <> accounted_count THEN
        RAISE EXCEPTION
            'Diagnosis reconciliation failed: source %, accounted %',
            source_count,
            accounted_count;
    END IF;

    IF source_count <> bridge_count + collapsed_count THEN
        RAISE EXCEPTION
            'Diagnosis pair reconciliation failed: source %, bridge pairs %, collapsed rows %',
            source_count,
            bridge_count,
            collapsed_count;
    END IF;

    RAISE NOTICE
        'Diagnosis bridge passed: % pairs, % source rows, % collapsed rows',
        bridge_count,
        accounted_count,
        collapsed_count;

END;
$$;
