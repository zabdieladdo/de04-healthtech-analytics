\set ON_ERROR_STOP on

\if :{?include_planned}
\else
    \set include_planned true
\endif

\if :{?observation_cutoff}
\else
    \set observation_cutoff '2026-08-31'
\endif

BEGIN READ ONLY;

-- Validate readmission parameters before reading clinical data.
SELECT pg_input_is_valid(
    :'include_planned', 'boolean'
) AS valid_planned_policy
\gset

\if :valid_planned_policy
\else
    DO $$
    BEGIN
        RAISE EXCEPTION USING
            ERRCODE = '22023',
            MESSAGE = 'include_planned must be a valid boolean';
    END;
    $$;
\endif

SELECT pg_input_is_valid(
    :'observation_cutoff', 'date'
) AS valid_cutoff_type
\gset

\if :valid_cutoff_type
    SELECT
        isfinite(:'observation_cutoff'::date)
        AS valid_cutoff
    \gset
\else
    \set valid_cutoff false
\endif

\if :valid_cutoff
\else
    DO $$
    BEGIN
        RAISE EXCEPTION USING
            ERRCODE = '22023',
            MESSAGE = 'observation_cutoff must be a valid finite date';
    END;
    $$;
\endif


WITH settings AS (
    SELECT
        :'include_planned'::boolean AS include_planned,
        :'observation_cutoff'::date AS observation_cutoff
),

eligible AS MATERIALIZED (
    SELECT
        e.encounter_id,
        e.patient_id,
        e.specialty_id,
        e.visit_type,
        e.discharge_date,
        e.discharge_disposition
            IS DISTINCT FROM 'planned_readmission'
            AS not_planned

    FROM clinical.encounters e
    JOIN clinical.patients p USING (patient_id)
    CROSS JOIN settings cfg

    WHERE e.discharge_date >= e.admission_date
      AND e.discharge_disposition IS DISTINCT FROM 'expired'
      AND e.discharge_date <= cfg.observation_cutoff - 30
),

return_flags AS (
    SELECT
        i.encounter_id,

        COALESCE(
            BOOL_OR(r.encounter_id IS NOT NULL),
            FALSE
        ) AS any_return,

        COALESCE(
            BOOL_OR(r.visit_type = 'inpatient'),
            FALSE
        ) AS inpatient_return

    FROM eligible i

    LEFT JOIN clinical.encounters r
        ON r.patient_id = i.patient_id
       AND r.encounter_id <> i.encounter_id
       AND r.admission_date > i.discharge_date
       AND r.admission_date <= i.discharge_date + 30

    GROUP BY i.encounter_id
),

per_index AS (
    SELECT
        i.*,
        r.any_return,
        r.inpatient_return
    FROM eligible i
    JOIN return_flags r USING (encounter_id)
),

counts AS (
    SELECT
        specialty_id,
        GROUPING(specialty_id) AS is_network_total,

        -- B: including planned indexes
        COUNT(*) FILTER (
            WHERE visit_type = 'inpatient'
        ) AS b_all_denominator,

        COUNT(*) FILTER (
            WHERE visit_type = 'inpatient'
              AND inpatient_return
        ) AS b_all_numerator,

        -- B: excluding planned indexes
        COUNT(*) FILTER (
            WHERE visit_type = 'inpatient'
              AND not_planned
        ) AS b_excl_denominator,

        COUNT(*) FILTER (
            WHERE visit_type = 'inpatient'
              AND not_planned
              AND inpatient_return
        ) AS b_excl_numerator,

        -- C: any return after inpatient discharge
        COUNT(*) FILTER (
            WHERE visit_type = 'inpatient'
              AND any_return
        ) AS c_numerator,

        -- A: any eligible encounter, any return
        COUNT(*) AS a_denominator,

        COUNT(*) FILTER (
            WHERE any_return
        ) AS a_numerator

    FROM per_index

    GROUP BY GROUPING SETS (
        (specialty_id),
        ()
    )
),

metrics AS (
    SELECT
        c.*,

        CASE
            WHEN is_network_total = 1 THEN 'Network total'
            ELSE COALESCE(s.specialty_name, 'Unknown')
        END AS specialty,

        b_all_numerator::numeric /
            NULLIF(b_all_denominator, 0) AS b_all_rate,

        b_excl_numerator::numeric /
            NULLIF(b_excl_denominator, 0) AS b_excl_rate,

        c_numerator::numeric /
            NULLIF(b_all_denominator, 0) AS c_rate,

        a_numerator::numeric /
            NULLIF(a_denominator, 0) AS a_rate

    FROM counts c
    LEFT JOIN clinical.specialties s USING (specialty_id)
),

selected AS (
    SELECT
        m.*,
        cfg.include_planned,
        cfg.observation_cutoff,

        CASE WHEN cfg.include_planned
            THEN b_all_numerator
            ELSE b_excl_numerator
        END AS headline_numerator,

        CASE WHEN cfg.include_planned
            THEN b_all_denominator
            ELSE b_excl_denominator
        END AS headline_denominator,

        CASE WHEN cfg.include_planned
            THEN b_all_rate
            ELSE b_excl_rate
        END AS headline_rate

    FROM metrics m
    CROSS JOIN settings cfg
),

intervals AS (
    SELECT
        *,

        (headline_rate + 3.8416 /
            (2.0 * NULLIF(headline_denominator, 0)))
        / (1 + 3.8416 /
            NULLIF(headline_denominator, 0))
        AS wilson_centre,

        1.96 * SQRT(
            headline_rate * (1 - headline_rate) /
                NULLIF(headline_denominator, 0)
            + 3.8416 /
                (4.0 * NULLIF(headline_denominator, 0)
                     * NULLIF(headline_denominator, 0))
        ) / (1 + 3.8416 /
            NULLIF(headline_denominator, 0))
        AS wilson_half_width

    FROM selected
),

ranked AS (
    SELECT
        *,

        CASE WHEN is_network_total = 0
            AND headline_denominator > 0
        THEN RANK() OVER (
            PARTITION BY is_network_total
            ORDER BY headline_rate DESC NULLS LAST
        )
        END AS headline_rank,

        CASE WHEN is_network_total = 0
            AND b_all_denominator > 0
        THEN RANK() OVER (
            PARTITION BY is_network_total
            ORDER BY b_all_rate DESC NULLS LAST
        )
        END AS b_all_rank,

        CASE WHEN is_network_total = 0
            AND b_excl_denominator > 0
        THEN RANK() OVER (
            PARTITION BY is_network_total
            ORDER BY b_excl_rate DESC NULLS LAST
        )
        END AS b_excl_rank

    FROM intervals
)

SELECT
    specialty_id,
    specialty,
    is_network_total,
    observation_cutoff,
    include_planned,

    headline_numerator,
    headline_denominator,
    ROUND(100 * headline_rate, 4) AS headline_rate_pct,
    headline_rank,

    ROUND(
        100 * (wilson_centre - wilson_half_width), 4
    ) AS headline_ci_lower_pct,

    ROUND(
        100 * (wilson_centre + wilson_half_width), 4
    ) AS headline_ci_upper_pct,

    b_all_numerator,
    b_all_denominator,
    ROUND(100 * b_all_rate, 4) AS b_all_rate_pct,
    b_all_rank,

    b_excl_numerator,
    b_excl_denominator,
    ROUND(100 * b_excl_rate, 4) AS b_excl_rate_pct,
    b_excl_rank,

    ROUND(
        100 * (b_excl_rate - b_all_rate), 4
    ) AS planned_exclusion_delta_pp,

    c_numerator,
    b_all_denominator AS c_denominator,
    ROUND(100 * c_rate, 4) AS c_rate_pct,

    a_numerator,
    a_denominator,
    ROUND(100 * a_rate, 4) AS a_rate_pct

FROM ranked

ORDER BY
    is_network_total DESC,
    headline_rank NULLS LAST,
    specialty_id;

COMMIT;
