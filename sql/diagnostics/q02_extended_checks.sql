BEGIN READ ONLY;

\echo === 1. CODE FORMATTING ===

WITH codes AS (
    SELECT
        'diagnoses' AS source_table,
        icd10_code AS code
    FROM clinical.diagnoses

    UNION ALL

    SELECT
        'procedures',
        cpt_code
    FROM clinical.procedures
)
SELECT
    source_table,
    COUNT(DISTINCT code) AS raw_distinct_codes,
    COUNT(DISTINCT UPPER(BTRIM(code)))
        AS normalized_distinct_codes,
    COUNT(*) FILTER (
        WHERE code <> BTRIM(code)
    ) AS surrounding_spaces,
    COUNT(*) FILTER (
        WHERE code <> UPPER(code)
    ) AS lowercase_rows,
    COUNT(*) FILTER (
        WHERE code ~ '[[:space:]]'
    ) AS whitespace_rows,
    COUNT(*) FILTER (
        WHERE code ~ '[,;/|]'
    ) AS possible_combined_codes
FROM codes
GROUP BY source_table;


\echo === 2. CODE DESCRIPTION CONSISTENCY ===

WITH descriptions AS (
    SELECT
        'diagnoses' AS source_table,
        icd10_code AS code,
        icd10_description AS description
    FROM clinical.diagnoses

    UNION ALL

    SELECT
        'procedures',
        cpt_code,
        cpt_description
    FROM clinical.procedures
)
SELECT
    source_table,
    code,
    COUNT(*) AS source_rows,
    COUNT(DISTINCT description)
        AS distinct_descriptions,
    COUNT(*) FILTER (
        WHERE description IS NULL
           OR BTRIM(description) = ''
    ) AS missing_descriptions
FROM descriptions
GROUP BY source_table, code
HAVING COUNT(DISTINCT description) > 1
    OR COUNT(*) FILTER (
        WHERE description IS NULL
           OR BTRIM(description) = ''
    ) > 0
ORDER BY source_table, code;


\echo === 3. COVERAGE BY VISIT TYPE ===

WITH d AS (
    SELECT DISTINCT encounter_id
    FROM clinical.diagnoses
),
p AS (
    SELECT DISTINCT encounter_id
    FROM clinical.procedures
)
SELECT
    e.visit_type,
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
LEFT JOIN d ON e.encounter_id = d.encounter_id
LEFT JOIN p ON e.encounter_id = p.encounter_id
GROUP BY e.visit_type
ORDER BY e.visit_type;


\echo === 4. NAIVE VS DISTINCT COMBINATION COUNTS ===

WITH comparison AS (
    SELECT
        d.icd10_code,
        p.cpt_code,
        COUNT(*) AS naive_count,
        COUNT(DISTINCT e.encounter_id)
            AS distinct_encounter_count
    FROM clinical.encounters e
    JOIN clinical.diagnoses d
        ON e.encounter_id = d.encounter_id
    JOIN clinical.procedures p
        ON e.encounter_id = p.encounter_id
    GROUP BY d.icd10_code, p.cpt_code
)
SELECT
    COUNT(*) AS observed_code_combinations,
    SUM(naive_count) AS naive_total,
    SUM(distinct_encounter_count) AS distinct_total,
    SUM(naive_count - distinct_encounter_count)
        AS excess_combination_counts,
    COUNT(*) FILTER (
        WHERE naive_count <> distinct_encounter_count
    ) AS affected_combinations,
    MAX(naive_count - distinct_encounter_count)
        AS largest_combination_gap,
    ROUND(
        100.0 * SUM(
            naive_count - distinct_encounter_count
        ) / NULLIF(SUM(distinct_encounter_count), 0),
        4
    ) AS inflation_pct
FROM comparison;


\echo === 5. LARGEST COMBINATION COUNT DIFFERENCES ===

SELECT
    d.icd10_code,
    p.cpt_code,
    COUNT(*) AS naive_count,
    COUNT(DISTINCT e.encounter_id)
        AS distinct_encounter_count,
    COUNT(*) - COUNT(DISTINCT e.encounter_id)
        AS excess_count
FROM clinical.encounters e
JOIN clinical.diagnoses d
    ON e.encounter_id = d.encounter_id
JOIN clinical.procedures p
    ON e.encounter_id = p.encounter_id
GROUP BY d.icd10_code, p.cpt_code
HAVING COUNT(*) > COUNT(DISTINCT e.encounter_id)
ORDER BY excess_count DESC, d.icd10_code, p.cpt_code
LIMIT 10;

COMMIT;
