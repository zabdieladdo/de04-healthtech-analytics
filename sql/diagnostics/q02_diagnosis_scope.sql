BEGIN READ ONLY;

\echo === 1. PRIMARY DIAGNOSIS FLAG PROFILE ===

SELECT
    COUNT(*) AS total_diagnoses,
    COUNT(*) FILTER (
        WHERE is_primary IS TRUE
    ) AS primary_records,
    COUNT(*) FILTER (
        WHERE is_primary IS FALSE
    ) AS secondary_records,
    COUNT(*) FILTER (
        WHERE is_primary IS NULL
    ) AS missing_primary_flag
FROM clinical.diagnoses;


\echo === 2. PRIMARY DIAGNOSES PER ENCOUNTER ===

WITH profile AS (
    SELECT
        encounter_id,
        COUNT(*) FILTER (
            WHERE is_primary IS TRUE
        ) AS primary_count
    FROM clinical.diagnoses
    GROUP BY encounter_id
)
SELECT
    COUNT(*) AS encounters_with_diagnoses,
    COUNT(*) FILTER (
        WHERE primary_count = 0
    ) AS no_primary,
    COUNT(*) FILTER (
        WHERE primary_count = 1
    ) AS exactly_one_primary,
    COUNT(*) FILTER (
        WHERE primary_count > 1
    ) AS multiple_primary
FROM profile;


\echo === 3. ALL VS PRIMARY DIAGNOSIS COMBINATIONS ===

WITH comparison AS (
    SELECT
        d.icd10_code,
        p.cpt_code,
        COUNT(DISTINCT e.encounter_id) AS all_count,
        COUNT(DISTINCT e.encounter_id) FILTER (
            WHERE d.is_primary IS TRUE
        ) AS primary_count
    FROM clinical.encounters e
    JOIN clinical.diagnoses d
        ON e.encounter_id = d.encounter_id
    JOIN clinical.procedures p
        ON e.encounter_id = p.encounter_id
    GROUP BY d.icd10_code, p.cpt_code
)
SELECT
    COUNT(*) AS all_combinations,
    COUNT(*) FILTER (
        WHERE primary_count > 0
    ) AS primary_combinations,
    SUM(all_count) AS all_triples,
    SUM(primary_count) AS primary_triples,
    SUM(all_count - primary_count) AS excluded_triples,
    COUNT(*) FILTER (
        WHERE all_count <> primary_count
    ) AS affected_combinations,
    ROUND(
        100.0 * SUM(all_count - primary_count)
        / NULLIF(SUM(all_count), 0), 2
    ) AS reduction_pct
FROM comparison;


\echo === 4. TOP 10 COMBINATIONS UNDER BOTH DEFINITIONS ===

WITH counts AS (
    SELECT
        d.icd10_code,
        p.cpt_code,
        COUNT(DISTINCT e.encounter_id) AS all_count,
        COUNT(DISTINCT e.encounter_id) FILTER (
            WHERE d.is_primary IS TRUE
        ) AS primary_count
    FROM clinical.encounters e
    JOIN clinical.diagnoses d
        ON e.encounter_id = d.encounter_id
    JOIN clinical.procedures p
        ON e.encounter_id = p.encounter_id
    GROUP BY d.icd10_code, p.cpt_code
),
ranked AS (
    SELECT *,
        ROW_NUMBER() OVER (
            ORDER BY all_count DESC, icd10_code, cpt_code
        ) AS all_rank,
        ROW_NUMBER() OVER (
            ORDER BY primary_count DESC, icd10_code, cpt_code
        ) AS primary_rank
    FROM counts
)
SELECT *
FROM ranked
WHERE all_rank <= 10
   OR (primary_rank <= 10 AND primary_count > 0)
ORDER BY all_rank;

COMMIT;
