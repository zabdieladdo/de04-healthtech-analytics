BEGIN READ ONLY;

\echo === 1. POSSIBLE DIAGNOSIS CODE ALIASES ===

WITH variants AS (
    SELECT
        REPLACE(icd10_code, '.', '') AS comparison_key,
        icd10_code,
        icd10_description,
        COUNT(*) AS records
    FROM clinical.diagnoses
    GROUP BY 1, 2, 3
)
SELECT
    comparison_key,
    COUNT(DISTINCT icd10_code) AS raw_code_count,
    COUNT(DISTINCT icd10_description)
        AS description_count,
    STRING_AGG(
        icd10_code || ' : ' || icd10_description
        || ' (' || records || ')',
        ' | ' ORDER BY icd10_code
    ) AS variants,
    SUM(records) AS total_records
FROM variants
GROUP BY comparison_key
HAVING COUNT(DISTINCT icd10_code) > 1
ORDER BY comparison_key;


\echo === 2. NORMALIZATION IMPACT ===

SELECT
    COUNT(DISTINCT icd10_code) AS raw_codes,
    COUNT(DISTINCT REPLACE(icd10_code, '.', ''))
        AS comparison_keys,
    COUNT(DISTINCT (encounter_id, icd10_code))
        AS raw_encounter_code_pairs,
    COUNT(DISTINCT (
        encounter_id,
        REPLACE(icd10_code, '.', '')
    )) AS normalized_encounter_code_pairs
FROM clinical.diagnoses;


\echo === 3. PRIMARY AMBIGUITY AFTER NORMALIZATION ===

WITH profile AS (
    SELECT
        encounter_id,
        COUNT(*) AS primary_records,
        COUNT(DISTINCT icd10_code) AS raw_codes,
        COUNT(DISTINCT REPLACE(icd10_code, '.', ''))
            AS normalized_codes
    FROM clinical.diagnoses
    WHERE is_primary IS TRUE
    GROUP BY encounter_id
)
SELECT
    COUNT(*) FILTER (
        WHERE primary_records > 1
    ) AS multiple_primary_records,
    COUNT(*) FILTER (
        WHERE raw_codes > 1
    ) AS raw_multiple_primary_codes,
    COUNT(*) FILTER (
        WHERE normalized_codes > 1
    ) AS normalized_multiple_primary_codes,
    COUNT(*) FILTER (
        WHERE raw_codes > 1
          AND normalized_codes = 1
    ) AS resolved_by_normalization
FROM profile;

COMMIT;
