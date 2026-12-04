\set ON_ERROR_STOP on

\if :{?min_support_share}
\else
    \set min_support_share 0.001
\endif

BEGIN READ ONLY;

-- Validate support threshold.
SELECT pg_input_is_valid(
    :'min_support_share', 'numeric'
) AS valid_support_type
\gset

\if :valid_support_type
    SELECT
        :'min_support_share'::numeric BETWEEN 0 AND 1
        AS valid_support
    \gset
\else
    \set valid_support false
\endif

\if :valid_support
\else
    DO $$
    BEGIN
        RAISE EXCEPTION USING
            ERRCODE = '22023',
            MESSAGE = 'min_support_share must be numeric and between 0 and 1';
    END;
    $$;
\endif

WITH settings AS (
    SELECT :'min_support_share'::numeric AS min_support
),

-- One row per eligible encounter.
eligible AS (
    SELECT e.encounter_id
    FROM reporting.fact_encounter e
    WHERE EXISTS (
        SELECT 1
        FROM reporting.bridge_encounter_diagnosis d
        WHERE d.encounter_id = e.encounter_id
    )
    AND EXISTS (
        SELECT 1
        FROM reporting.bridge_encounter_procedure p
        WHERE p.encounter_id = e.encounter_id
    )
),

population AS (
    SELECT COUNT(*) AS eligible_encounters
    FROM eligible
),

-- One row per eligible encounter and canonical diagnosis.
dx AS (
    SELECT
        d.encounter_id,
        d.icd10_code,
        d.is_primary
    FROM reporting.bridge_encounter_diagnosis d
    JOIN eligible e USING (encounter_id)
),

-- One row per eligible encounter and procedure.
px AS (
    SELECT
        p.encounter_id,
        p.cpt_code
    FROM reporting.bridge_encounter_procedure p
    JOIN eligible e USING (encounter_id)
),

dx_marginals AS (
    SELECT
        icd10_code,
        COUNT(*) AS dx_encounters,
        COUNT(*) FILTER (
            WHERE is_primary IS TRUE
        ) AS primary_dx_encounters
    FROM dx
    GROUP BY icd10_code
),

px_marginals AS (
    SELECT
        cpt_code,
        COUNT(*) AS px_encounters
    FROM px
    GROUP BY cpt_code
),

-- One row per encounter, canonical diagnosis and procedure.
combinations AS (
    SELECT
        d.icd10_code,
        p.cpt_code,
        COUNT(*) AS all_count,
        COUNT(*) FILTER (
            WHERE d.is_primary IS TRUE
        ) AS primary_count
    FROM eligible e
    JOIN dx d USING (encounter_id)
    JOIN px p USING (encounter_id)
    GROUP BY
        d.icd10_code,
        p.cpt_code
),

metrics AS (
    SELECT
        c.*,
        pop.eligible_encounters,
        dm.dx_encounters,
        dm.primary_dx_encounters,
        pm.px_encounters,

        c.all_count::numeric
            / NULLIF(pop.eligible_encounters, 0)
            AS support,

        c.all_count::numeric * pop.eligible_encounters
            / NULLIF(
                dm.dx_encounters::numeric * pm.px_encounters,
                0
            ) AS lift,

        c.primary_count::numeric * pop.eligible_encounters
            / NULLIF(
                dm.primary_dx_encounters::numeric
                    * pm.px_encounters,
                0
            ) AS primary_lift,

        CEIL(
            pop.eligible_encounters * s.min_support
        )::bigint AS min_support_count,

        c.all_count >= CEIL(
            pop.eligible_encounters * s.min_support
        ) AS lift_eligible

    FROM combinations c
    JOIN dx_marginals dm USING (icd10_code)
    JOIN px_marginals pm USING (cpt_code)
    CROSS JOIN population pop
    CROSS JOIN settings s
)

SELECT
    icd10_code,
    cpt_code,
    all_count,
    primary_count,
    eligible_encounters,
    dx_encounters,
    primary_dx_encounters,
    px_encounters,

    ROUND(support * 100, 4) AS support_pct,
    ROUND(lift, 4) AS lift,
    ROUND(primary_lift, 4) AS primary_lift,

    min_support_count,
    lift_eligible,

    ROW_NUMBER() OVER (
        ORDER BY all_count DESC, icd10_code, cpt_code
    ) AS frequency_rank,

    ROW_NUMBER() OVER (
        ORDER BY primary_count DESC, icd10_code, cpt_code
    ) AS primary_rank,

    CASE WHEN lift_eligible THEN
        ROW_NUMBER() OVER (
            ORDER BY
                lift_eligible DESC,
                lift DESC,
                icd10_code,
                cpt_code
        )
    END AS lift_rank

FROM metrics
ORDER BY frequency_rank;

COMMIT;
