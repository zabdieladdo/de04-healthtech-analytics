BEGIN READ ONLY;

\echo === 1. REPEATED DIAGNOSIS RECORD EQUIVALENCE ===

WITH repeated AS (
    SELECT
        encounter_id,
        icd10_code,
        COUNT(*) AS records,

        COUNT(DISTINCT (
            icd10_description,
            is_primary,
            diagnosed_at
        )) AS payload_versions

    FROM clinical.diagnoses
    GROUP BY encounter_id, icd10_code
    HAVING COUNT(*) > 1
)
SELECT
    COUNT(*) AS repeated_groups,
    COUNT(*) FILTER (
        WHERE payload_versions = 1
    ) AS identical_payload_groups,
    COUNT(*) FILTER (
        WHERE payload_versions > 1
    ) AS differing_payload_groups,
    SUM(records - 1) AS repeated_occurrences
FROM repeated;


\echo === 2. DIFFERENCES WITHIN REPEATED GROUPS ===

WITH repeated AS (
    SELECT
        encounter_id,
        icd10_code,

        COUNT(DISTINCT ROW(icd10_description))
            AS description_versions,

        COUNT(DISTINCT ROW(is_primary))
            AS primary_flag_versions,

        COUNT(DISTINCT ROW(diagnosed_at))
            AS date_versions

    FROM clinical.diagnoses
    GROUP BY encounter_id, icd10_code
    HAVING COUNT(*) > 1
)
SELECT
    COUNT(*) FILTER (
        WHERE description_versions > 1
    ) AS differing_descriptions,

    COUNT(*) FILTER (
        WHERE primary_flag_versions > 1
    ) AS differing_primary_flags,

    COUNT(*) FILTER (
        WHERE date_versions > 1
    ) AS differing_diagnosis_dates
FROM repeated;


\echo === 3. MULTIPLE PRIMARY DIAGNOSIS CLASSIFICATION ===

WITH primary_profile AS (
    SELECT
        encounter_id,
        COUNT(*) AS primary_records,
        COUNT(DISTINCT icd10_code) AS primary_codes
    FROM clinical.diagnoses
    WHERE is_primary IS TRUE
    GROUP BY encounter_id
    HAVING COUNT(*) > 1
)
SELECT
    COUNT(*) AS multiple_primary_encounters,

    COUNT(*) FILTER (
        WHERE primary_codes = 1
    ) AS same_code_only,

    COUNT(*) FILTER (
        WHERE primary_codes > 1
    ) AS different_primary_codes,

    SUM(primary_records) AS total_primary_records,

    MAX(primary_records) AS maximum_primary_records,

    MAX(primary_codes) AS maximum_distinct_primary_codes
FROM primary_profile;


\echo === 4. DIAGNOSIS AND PROCEDURE DISTRIBUTION ===

WITH d AS (
    SELECT
        encounter_id,
        COUNT(*) AS records,
        COUNT(DISTINCT icd10_code) AS codes
    FROM clinical.diagnoses
    GROUP BY encounter_id
),
p AS (
    SELECT
        encounter_id,
        COUNT(*) AS records,
        COUNT(DISTINCT cpt_code) AS codes
    FROM clinical.procedures
    GROUP BY encounter_id
),
profile AS (
    SELECT
        e.encounter_id,
        COALESCE(d.records, 0) AS diagnosis_records,
        COALESCE(d.codes, 0) AS diagnosis_codes,
        COALESCE(p.records, 0) AS procedure_records,
        COALESCE(p.codes, 0) AS procedure_codes
    FROM clinical.encounters e
    LEFT JOIN d ON e.encounter_id = d.encounter_id
    LEFT JOIN p ON e.encounter_id = p.encounter_id
)
SELECT
    metric,
    occurrences_per_encounter,
    COUNT(*) AS encounters
FROM profile
CROSS JOIN LATERAL (
    VALUES
        ('diagnosis_records', diagnosis_records),
        ('diagnosis_codes', diagnosis_codes),
        ('procedure_records', procedure_records),
        ('procedure_codes', procedure_codes)
) AS distribution(metric, occurrences_per_encounter)
GROUP BY metric, occurrences_per_encounter
ORDER BY metric, occurrences_per_encounter;


\echo === 5. COMBINATION FREQUENCY AND LIFT ===

WITH population AS (
    SELECT COUNT(*) AS total_encounters
    FROM clinical.encounters
),
diagnosis_frequency AS (
    SELECT
        d.icd10_code,

        COUNT(DISTINCT d.encounter_id)
            AS all_diagnosis_frequency,

        COUNT(DISTINCT d.encounter_id) FILTER (
            WHERE d.is_primary IS TRUE
        ) AS primary_diagnosis_frequency

    FROM clinical.diagnoses d
    JOIN clinical.encounters e
        ON e.encounter_id = d.encounter_id
    GROUP BY d.icd10_code
),
procedure_frequency AS (
    SELECT
        p.cpt_code,
        COUNT(DISTINCT p.encounter_id)
            AS procedure_frequency
    FROM clinical.procedures p
    JOIN clinical.encounters e
        ON e.encounter_id = p.encounter_id
    GROUP BY p.cpt_code
),
pairs AS (
    SELECT
        d.icd10_code,
        p.cpt_code,

        COUNT(DISTINCT e.encounter_id)
            AS all_encounter_count,

        COUNT(DISTINCT e.encounter_id) FILTER (
            WHERE d.is_primary IS TRUE
        ) AS primary_encounter_count

    FROM clinical.encounters e
    JOIN clinical.diagnoses d
        ON e.encounter_id = d.encounter_id
    JOIN clinical.procedures p
        ON e.encounter_id = p.encounter_id
    GROUP BY d.icd10_code, p.cpt_code
),
metrics AS (
    SELECT
        pairs.*,
        d.all_diagnosis_frequency,
        d.primary_diagnosis_frequency,
        p.procedure_frequency,

        ROUND(
            100.0 * primary_encounter_count
            / NULLIF(all_encounter_count, 0), 2
        ) AS primary_share_pct,

        ROUND(
            total_encounters::numeric
            * all_encounter_count
            / NULLIF(
                d.all_diagnosis_frequency::numeric
                * p.procedure_frequency, 0
            ), 4
        ) AS all_diagnosis_lift,

        ROUND(
            total_encounters::numeric
            * primary_encounter_count
            / NULLIF(
                d.primary_diagnosis_frequency::numeric
                * p.procedure_frequency, 0
            ), 4
        ) AS primary_lift

    FROM pairs
    JOIN diagnosis_frequency d USING (icd10_code)
    JOIN procedure_frequency p USING (cpt_code)
    CROSS JOIN population
),
ranked AS (
    SELECT *,
        ROW_NUMBER() OVER (
            ORDER BY all_encounter_count DESC,
                     icd10_code, cpt_code
        ) AS all_rank,

        ROW_NUMBER() OVER (
            ORDER BY primary_encounter_count DESC,
                     icd10_code, cpt_code
        ) AS primary_rank,

        ROW_NUMBER() OVER (
            ORDER BY primary_lift DESC NULLS LAST,
                     icd10_code, cpt_code
        ) AS lift_rank
    FROM metrics
)
SELECT *
FROM ranked
WHERE all_rank <= 10
   OR primary_rank <= 10
   OR lift_rank <= 10
ORDER BY primary_rank;

COMMIT;
