BEGIN READ ONLY;

\echo === 1. CPT CODE INVENTORY ===

SELECT
    cpt_code,
    LENGTH(cpt_code) AS code_length,
    COUNT(*) AS records,
    COUNT(DISTINCT cpt_description) AS descriptions
FROM clinical.procedures
GROUP BY cpt_code
ORDER BY cpt_code;


\echo === 2. POSSIBLE CPT FORMAT VARIANTS ===

WITH variants AS (
    SELECT
        cpt_code,
        cpt_description,
        LTRIM(
            REGEXP_REPLACE(
                UPPER(BTRIM(cpt_code)),
                '[^A-Z0-9]', '', 'g'
            ), '0'
        ) AS comparison_key
    FROM clinical.procedures
)
SELECT
    comparison_key,
    COUNT(DISTINCT cpt_code) AS spellings,
    COUNT(DISTINCT cpt_description) AS descriptions,
    STRING_AGG(DISTINCT cpt_code, ', ') AS raw_codes
FROM variants
GROUP BY comparison_key
HAVING COUNT(DISTINCT cpt_code) > 1;


\echo === 3. RAW VS NORMALIZED FREQUENCY AND LIFT ===

WITH eligible AS (
    SELECT DISTINCT e.encounter_id
    FROM clinical.encounters e
    JOIN clinical.procedures p USING (encounter_id)
),
population AS (
    SELECT COUNT(*) AS n FROM eligible
),
code_map AS (
    SELECT DISTINCT icd10_code AS raw_code
    FROM clinical.diagnoses
),
canonical_map AS (
    SELECT
        raw_code,
        FIRST_VALUE(raw_code) OVER (
            PARTITION BY REPLACE(raw_code, '.', '')
            ORDER BY
                (POSITION('.' IN raw_code) > 0) DESC,
                raw_code
        ) AS canonical_code
    FROM code_map
),
dx AS (
    SELECT
        v.method,
        d.encounter_id,
        v.code AS icd10_code,
        BOOL_OR(d.is_primary IS TRUE) AS is_primary
    FROM clinical.diagnoses d
    JOIN eligible e USING (encounter_id)
    JOIN canonical_map m
        ON d.icd10_code = m.raw_code
    CROSS JOIN LATERAL (
        VALUES
            ('raw', d.icd10_code),
            ('normalized', m.canonical_code)
    ) v(method, code)
    GROUP BY v.method, d.encounter_id, v.code
),
px AS (
    SELECT DISTINCT p.encounter_id, p.cpt_code
    FROM clinical.procedures p
    JOIN eligible e USING (encounter_id)
),
dx_frequency AS (
    SELECT
        method,
        icd10_code,
        COUNT(*) AS dx_encounters,
        COUNT(*) FILTER (
            WHERE is_primary
        ) AS primary_dx_encounters
    FROM dx
    GROUP BY method, icd10_code
),
px_frequency AS (
    SELECT
        cpt_code,
        COUNT(*) AS px_encounters
    FROM px
    GROUP BY cpt_code
),
pairs AS (
    SELECT
        d.method,
        d.icd10_code,
        p.cpt_code,
        COUNT(*) AS all_count,
        COUNT(*) FILTER (
            WHERE d.is_primary
        ) AS primary_count
    FROM dx d
    JOIN px p USING (encounter_id)
    GROUP BY d.method, d.icd10_code, p.cpt_code
),
metrics AS (
    SELECT
        a.*,
        n AS population,
        d.dx_encounters,
        d.primary_dx_encounters,
        p.px_encounters,
        ROUND(
            n::numeric * all_count
            / NULLIF(
                d.dx_encounters::numeric * p.px_encounters,
                0
            ), 4
        ) AS lift,
        ROUND(
            n::numeric * primary_count
            / NULLIF(
                d.primary_dx_encounters::numeric
                * p.px_encounters, 0
            ), 4
        ) AS primary_lift,
        all_count >= CEIL(n * 0.001)
            AS lift_eligible
    FROM pairs a
    JOIN dx_frequency d USING (method, icd10_code)
    JOIN px_frequency p USING (cpt_code)
    CROSS JOIN population
),
ranked AS (
    SELECT *,
        ROW_NUMBER() OVER (
            PARTITION BY method
            ORDER BY all_count DESC, icd10_code, cpt_code
        ) AS frequency_rank,
        ROW_NUMBER() OVER (
            PARTITION BY method
            ORDER BY primary_count DESC,
                     icd10_code, cpt_code
        ) AS primary_rank,
        CASE WHEN lift_eligible THEN
            ROW_NUMBER() OVER (
                PARTITION BY method, lift_eligible
                ORDER BY lift DESC, icd10_code, cpt_code
            )
        END AS lift_rank
    FROM metrics
)
SELECT
    *,
    COUNT(*) OVER (
        PARTITION BY method
    ) AS total_combinations,
    SUM(all_count) OVER (
        PARTITION BY method
    ) AS total_all_triples,
    SUM(primary_count) OVER (
        PARTITION BY method
    ) AS total_primary_triples
FROM ranked
ORDER BY method, frequency_rank;

COMMIT;
