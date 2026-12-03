\set ON_ERROR_STOP on

\if :{?min_support_share}
\else
\set min_support_share 0.001
\endif

BEGIN READ ONLY;

-- Validate support threshold before reading clinical data.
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

-- Select the observed dotted spelling as the canonical code.
code_map AS (
    SELECT
        REPLACE(icd10_code, '.', '') AS comparison_key,
        COALESCE(
            MIN(icd10_code) FILTER (
                WHERE POSITION('.' IN icd10_code) > 0
            ),
            MIN(icd10_code)
        ) AS canonical_code
    FROM clinical.diagnoses
    WHERE NULLIF(BTRIM(icd10_code), '') IS NOT NULL
    GROUP BY REPLACE(icd10_code, '.', '')
),

-- One row per encounter and normalized diagnosis.
dx AS (
    SELECT
        d.encounter_id,
        m.canonical_code AS icd10_code,
        BOOL_OR(d.is_primary IS TRUE) AS is_primary
    FROM clinical.diagnoses d
    JOIN code_map m
        ON REPLACE(d.icd10_code, '.', '') = m.comparison_key
    GROUP BY d.encounter_id, m.canonical_code
),

-- One row per encounter and procedure code.
px AS (
    SELECT DISTINCT encounter_id, cpt_code
    FROM clinical.procedures
    WHERE NULLIF(BTRIM(cpt_code), '') IS NOT NULL
),

-- Encounters with both recorded code types.
eligible AS (
    SELECT e.encounter_id
    FROM clinical.encounters e
    WHERE EXISTS (
        SELECT 1 FROM dx
        WHERE dx.encounter_id = e.encounter_id
    )
    AND EXISTS (
        SELECT 1 FROM px
        WHERE px.encounter_id = e.encounter_id
    )
),

population AS (
    SELECT COUNT(*) AS eligible_encounters
    FROM eligible
),

dx_marginals AS (
    SELECT
        dx.icd10_code,
        COUNT(*) AS dx_encounters,
        COUNT(*) FILTER (
            WHERE dx.is_primary
        ) AS primary_dx_encounters
    FROM dx
    JOIN eligible USING (encounter_id)
    GROUP BY dx.icd10_code
),

px_marginals AS (
    SELECT
        px.cpt_code,
        COUNT(*) AS px_encounters
    FROM px
    JOIN eligible USING (encounter_id)
    GROUP BY px.cpt_code
),

combinations AS (
    SELECT
        dx.icd10_code,
        px.cpt_code,
        COUNT(*) AS all_count,
        COUNT(*) FILTER (
            WHERE dx.is_primary
        ) AS primary_count
    FROM eligible
    JOIN dx USING (encounter_id)
    JOIN px USING (encounter_id)
    GROUP BY dx.icd10_code, px.cpt_code
),

metrics AS (
    SELECT
        c.*,
        p.eligible_encounters,
        d.dx_encounters,
        d.primary_dx_encounters,
        x.px_encounters,

        c.all_count::numeric
            / NULLIF(p.eligible_encounters, 0) AS support,

        c.all_count::numeric * p.eligible_encounters
            / NULLIF(
                d.dx_encounters::numeric * x.px_encounters, 0
            ) AS lift,

        c.primary_count::numeric * p.eligible_encounters
            / NULLIF(
                d.primary_dx_encounters::numeric * x.px_encounters, 0
            ) AS primary_lift,

        CEIL(
            p.eligible_encounters * s.min_support
        )::bigint AS min_support_count,

        c.all_count >= CEIL(
            p.eligible_encounters * s.min_support
        ) AS lift_eligible

    FROM combinations c
    JOIN dx_marginals d USING (icd10_code)
    JOIN px_marginals x USING (cpt_code)
    CROSS JOIN population p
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
            ORDER BY lift_eligible DESC,
                     lift DESC,
                     icd10_code,
                     cpt_code
        )
    END AS lift_rank

FROM metrics
ORDER BY frequency_rank;

COMMIT;
