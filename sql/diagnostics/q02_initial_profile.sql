BEGIN READ ONLY;

\echo === 1. SOURCE PROFILE ===

SELECT
    'diagnoses' AS source_table,
    COUNT(*) AS total_rows,
    COUNT(DISTINCT d.encounter_id) AS referenced_encounters,
    COUNT(DISTINCT d.icd10_code) AS distinct_codes,
    COUNT(*) FILTER (
        WHERE d.encounter_id IS NULL
    ) AS missing_encounter,
    COUNT(*) FILTER (
        WHERE d.encounter_id IS NOT NULL
          AND e.encounter_id IS NULL
    ) AS orphan_rows,
    COUNT(*) FILTER (
        WHERE d.icd10_code IS NULL
           OR BTRIM(d.icd10_code) = ''
    ) AS missing_codes
FROM clinical.diagnoses d
LEFT JOIN clinical.encounters e
    ON d.encounter_id = e.encounter_id

UNION ALL

SELECT
    'procedures',
    COUNT(*),
    COUNT(DISTINCT p.encounter_id),
    COUNT(DISTINCT p.cpt_code),
    COUNT(*) FILTER (
        WHERE p.encounter_id IS NULL
    ),
    COUNT(*) FILTER (
        WHERE p.encounter_id IS NOT NULL
          AND e.encounter_id IS NULL
    ),
    COUNT(*) FILTER (
        WHERE p.cpt_code IS NULL
           OR BTRIM(p.cpt_code) = ''
    )
FROM clinical.procedures p
LEFT JOIN clinical.encounters e
    ON p.encounter_id = e.encounter_id;


\echo === 2. REPEATED CODES WITHIN ENCOUNTERS ===

WITH code_groups AS (
    SELECT
        'diagnoses' AS source_table,
        encounter_id,
        icd10_code AS code,
        COUNT(*) AS occurrences
    FROM clinical.diagnoses
    WHERE encounter_id IS NOT NULL
      AND icd10_code IS NOT NULL
      AND BTRIM(icd10_code) <> ''
    GROUP BY encounter_id, icd10_code

    UNION ALL

    SELECT
        'procedures',
        encounter_id,
        cpt_code,
        COUNT(*)
    FROM clinical.procedures
    WHERE encounter_id IS NOT NULL
      AND cpt_code IS NOT NULL
      AND BTRIM(cpt_code) <> ''
    GROUP BY encounter_id, cpt_code
)
SELECT
    source_table,
    COUNT(*) AS distinct_encounter_code_pairs,
    COUNT(*) FILTER (
        WHERE occurrences > 1
    ) AS repeated_code_groups,
    SUM(occurrences - 1) AS repeated_occurrences,
    MAX(occurrences) AS maximum_repetitions
FROM code_groups
GROUP BY source_table
ORDER BY source_table;


\echo === 3. ENCOUNTER COVERAGE ===

WITH diagnosis_coverage AS (
    SELECT DISTINCT encounter_id
    FROM clinical.diagnoses
),
procedure_coverage AS (
    SELECT DISTINCT encounter_id
    FROM clinical.procedures
)
SELECT
    COUNT(*) AS total_encounters,
    COUNT(*) FILTER (
        WHERE d.encounter_id IS NOT NULL
          AND p.encounter_id IS NOT NULL
    ) AS both_present,
    COUNT(*) FILTER (
        WHERE d.encounter_id IS NOT NULL
          AND p.encounter_id IS NULL
    ) AS diagnoses_only,
    COUNT(*) FILTER (
        WHERE d.encounter_id IS NULL
          AND p.encounter_id IS NOT NULL
    ) AS procedures_only,
    COUNT(*) FILTER (
        WHERE d.encounter_id IS NULL
          AND p.encounter_id IS NULL
    ) AS neither_present
FROM clinical.encounters e
LEFT JOIN diagnosis_coverage d
    ON e.encounter_id = d.encounter_id
LEFT JOIN procedure_coverage p
    ON e.encounter_id = p.encounter_id;

COMMIT;
