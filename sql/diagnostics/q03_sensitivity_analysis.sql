\set ON_ERROR_STOP on
\timing on

BEGIN READ ONLY;

SET LOCAL statement_timeout = '120s';

WITH indexes AS MATERIALIZED (
    SELECT
        e.encounter_id,
        e.patient_id,
        e.specialty_id,
        e.visit_type,
        e.discharge_date,
        e.discharge_disposition,
        p.patient_id IS NOT NULL AS matched_patient,
        e.discharge_date <= DATE '2026-08-01' AS full_30,
        e.discharge_date <= DATE '2026-07-02' AS full_60
    FROM clinical.encounters e
    LEFT JOIN clinical.patients p USING (patient_id)
    WHERE e.discharge_date >= e.admission_date
      AND e.patient_id IS NOT NULL
),

linked AS (
    SELECT
        i.encounter_id,
        r.encounter_id AS return_id,
        r.visit_type AS return_type,
        r.admission_date - i.discharge_date AS gap,
        r.discharge_date < r.admission_date
            AS invalid_return_chronology
    FROM indexes i
    LEFT JOIN clinical.encounters r
        ON r.patient_id = i.patient_id
       AND r.encounter_id <> i.encounter_id
       AND r.admission_date >= i.discharge_date
       AND r.admission_date <= i.discharge_date + 60
),

gaps AS (
    SELECT
        encounter_id,

        MIN(gap) AS any_gap_0,

        MIN(gap) FILTER (
            WHERE gap >= 1
        ) AS any_gap_1,

        MIN(gap) FILTER (
            WHERE return_type = 'inpatient'
        ) AS inpatient_gap_0,

        MIN(gap) FILTER (
            WHERE return_type = 'inpatient'
              AND gap >= 1
        ) AS inpatient_gap_1,

        COALESCE(
            BOOL_OR(gap BETWEEN 31 AND 60),
            FALSE
        ) AS any_31_60,

        COALESCE(
            BOOL_OR(
                gap BETWEEN 31 AND 60
                AND return_type = 'inpatient'
            ), FALSE
        ) AS inpatient_31_60,

        COUNT(*) FILTER (
            WHERE gap BETWEEN 1 AND 30
              AND invalid_return_chronology
        ) AS invalid_return_links,

        COUNT(*) FILTER (
            WHERE gap BETWEEN 1 AND 30
              AND return_type = 'inpatient'
              AND invalid_return_chronology
        ) AS invalid_inpatient_links

    FROM linked
    GROUP BY encounter_id
),

flags AS MATERIALIZED (
    SELECT
        i.*,

        COALESCE(g.any_gap_0 BETWEEN 0 AND 30, FALSE)
            AS any_0_30,

        COALESCE(g.any_gap_1 BETWEEN 1 AND 30, FALSE)
            AS any_1_30,

        COALESCE(g.inpatient_gap_0 BETWEEN 0 AND 30, FALSE)
            AS inpatient_0_30,

        COALESCE(g.inpatient_gap_1 BETWEEN 1 AND 30, FALSE)
            AS inpatient_1_30,

        COALESCE(g.any_gap_0 = 0, FALSE)
            AS any_day_zero,

        COALESCE(g.inpatient_gap_0 = 0, FALSE)
            AS inpatient_day_zero,

        g.any_31_60,
        g.inpatient_31_60,
        g.invalid_return_links,
        g.invalid_inpatient_links,

        i.discharge_disposition IS DISTINCT FROM 'expired'
            AS non_expired

    FROM indexes i
    JOIN gaps g USING (encounter_id)
),

variants AS (
    SELECT
        f.encounter_id,
        f.specialty_id,
        v.scenario,
        m.metric,
        m.returned
    FROM flags f

    CROSS JOIN LATERAL (
        VALUES
        ('baseline',
            matched_patient AND full_30 AND non_expired,
            FALSE),

        ('day_zero',
            matched_patient AND full_30 AND non_expired,
            TRUE),

        ('include_expired',
            matched_patient AND full_30,
            FALSE),

        ('exclude_planned',
            matched_patient AND full_30 AND non_expired
            AND discharge_disposition
                IS DISTINCT FROM 'planned_readmission',
            FALSE),

        ('exclude_transfers',
            matched_patient AND full_30 AND non_expired
            AND discharge_disposition
                IS DISTINCT FROM 'transferred',
            FALSE),

        ('incomplete_followup',
            matched_patient AND non_expired,
            FALSE),

        ('include_orphans',
            full_30 AND non_expired,
            FALSE),

        ('combined',
            matched_patient AND full_30 AND non_expired
            AND discharge_disposition
                IS DISTINCT FROM 'planned_readmission'
            AND discharge_disposition
                IS DISTINCT FROM 'transferred',
            TRUE)
    ) AS v(scenario, eligible, include_zero)

    CROSS JOIN LATERAL (
        VALUES
        ('A', TRUE,
            CASE WHEN v.include_zero
                THEN any_0_30 ELSE any_1_30 END),

        ('B', visit_type = 'inpatient',
            CASE WHEN v.include_zero
                THEN inpatient_0_30 ELSE inpatient_1_30 END),

        ('C', visit_type = 'inpatient',
            CASE WHEN v.include_zero
                THEN any_0_30 ELSE any_1_30 END)
    ) AS m(metric, eligible, returned)

    WHERE v.eligible AND m.eligible
),

specialty_counts AS (
    SELECT
        scenario,
        metric,
        specialty_id,
        COUNT(*) AS denominator,
        COUNT(*) FILTER (WHERE returned) AS numerator
    FROM variants
    GROUP BY scenario, metric, specialty_id
),

ranked AS (
    SELECT
        c.*,
        COALESCE(s.specialty_name, 'Unknown') AS specialty,
        numerator::numeric / denominator AS rate,

        ROW_NUMBER() OVER (
            PARTITION BY scenario, metric
            ORDER BY numerator::numeric / denominator DESC,
                     c.specialty_id
        ) AS specialty_rank

    FROM specialty_counts c
    LEFT JOIN clinical.specialties s USING (specialty_id)
),

overall AS (
    SELECT
        scenario,
        metric,
        SUM(denominator)::bigint AS denominator,
        SUM(numerator)::bigint AS numerator,
        SUM(numerator)::numeric / SUM(denominator) AS rate,

        STRING_AGG(
            specialty, ' > ' ORDER BY specialty_rank
        ) FILTER (
            WHERE specialty_rank <= 3
        ) AS top_three

    FROM ranked
    GROUP BY scenario, metric
),

intervals AS (
    SELECT
        *,
        (rate + 3.8416 / (2 * denominator))
            / (1 + 3.8416 / denominator) AS centre,

        1.96 * SQRT(
            rate * (1 - rate) / denominator
            + 3.8416 / (4.0 * denominator * denominator)
        ) / (1 + 3.8416 / denominator) AS half_width

    FROM ranked
    WHERE scenario = 'baseline'
),

window_comparison AS (
    SELECT
        w.metric,
        w.window_name,
        COUNT(*) AS denominator,
        COUNT(*) FILTER (WHERE w.returned) AS numerator
    FROM flags f

    CROSS JOIN LATERAL (
        VALUES
        ('B', 'days_01_30', inpatient_1_30),
        ('B', 'days_31_60', inpatient_31_60),
        ('C', 'days_01_30', any_1_30),
        ('C', 'days_31_60', any_31_60)
    ) AS w(metric, window_name, returned)

    WHERE visit_type = 'inpatient'
      AND matched_patient
      AND non_expired
      AND full_60
    GROUP BY w.metric, w.window_name
),

disposition AS (
    SELECT
        discharge_disposition,
        COUNT(*) AS denominator,
        COUNT(*) FILTER (
            WHERE inpatient_1_30
        ) AS b_returns,
        COUNT(*) FILTER (
            WHERE any_1_30
        ) AS c_returns,
        COUNT(*) FILTER (
            WHERE inpatient_day_zero
        ) AS b_day_zero,
        COUNT(*) FILTER (
            WHERE any_day_zero
        ) AS c_day_zero
    FROM flags
    WHERE visit_type = 'inpatient'
      AND matched_patient
      AND full_30
    GROUP BY discharge_disposition
),

missing_candidates AS (
    SELECT COUNT(*) AS n
    FROM clinical.encounters e
    JOIN clinical.patients p USING (patient_id)
    WHERE e.visit_type = 'inpatient'
      AND e.discharge_date IS NULL
      AND e.admission_date < DATE '2026-08-01'
      AND e.discharge_disposition IS DISTINCT FROM 'expired'
),

results AS (

    SELECT
        '01_sensitivity' AS section,
        o.metric,
        o.scenario AS category,
        o.denominator,
        o.numerator,
        ROUND(100 * o.rate, 4) AS rate_pct,
        ROUND(100 * (o.rate - b.rate), 4) AS delta_pp,
        o.top_three ||
            CASE WHEN o.top_three = b.top_three
                THEN ' [unchanged]'
                ELSE ' [changed]'
            END AS detail
    FROM overall o
    JOIN overall b
        ON b.metric = o.metric
       AND b.scenario = 'baseline'

    UNION ALL

    SELECT
        '02_specialty_baseline',
        metric,
        specialty,
        denominator,
        numerator,
        ROUND(100 * rate, 4),
        NULL,
        FORMAT(
            'Rank %s; Wilson 95%%: %s to %s',
            specialty_rank,
            ROUND(100 * (centre - half_width), 2),
            ROUND(100 * (centre + half_width), 2)
        )
    FROM intervals

    UNION ALL

    SELECT
        '03_comparison_window',
        metric,
        window_name,
        denominator,
        numerator,
        ROUND(100.0 * numerator / denominator, 4),
        NULL,
        'Same complete 60-day cohort'
    FROM window_comparison

    UNION ALL

    SELECT
        '04_disposition',
        'B',
        discharge_disposition,
        denominator,
        b_returns,
        ROUND(100.0 * b_returns / denominator, 4),
        NULL,
        FORMAT('Day-zero indexes: %s', b_day_zero)
    FROM disposition

    UNION ALL

    SELECT
        '04_disposition',
        'C',
        discharge_disposition,
        denominator,
        c_returns,
        ROUND(100.0 * c_returns / denominator, 4),
        NULL,
        FORMAT('Day-zero indexes: %s', c_day_zero)
    FROM disposition

    UNION ALL

    SELECT
        '05_quality',
        'B/C',
        'Missing or unmapped index specialty',
        COUNT(*),
        COUNT(*) FILTER (
            WHERE s.specialty_id IS NULL
        ),
        NULL,
        NULL,
        'Frozen inpatient population'
    FROM flags f
    LEFT JOIN clinical.specialties s USING (specialty_id)
    WHERE visit_type = 'inpatient'
      AND matched_patient AND full_30 AND non_expired

    UNION ALL

    SELECT
        '05_quality',
        'B',
        'Indexes linked to invalid-chronology returns',
        COUNT(*),
        COUNT(*) FILTER (
            WHERE invalid_inpatient_links > 0
        ),
        NULL,
        NULL,
        FORMAT('Qualifying links: %s',
            SUM(invalid_inpatient_links))
    FROM flags
    WHERE visit_type = 'inpatient'
      AND matched_patient AND full_30 AND non_expired

    UNION ALL

    SELECT
        '05_quality',
        'C',
        'Indexes linked to invalid-chronology returns',
        COUNT(*),
        COUNT(*) FILTER (
            WHERE invalid_return_links > 0
        ),
        NULL,
        NULL,
        FORMAT('Qualifying links: %s',
            SUM(invalid_return_links))
    FROM flags
    WHERE visit_type = 'inpatient'
      AND matched_patient AND full_30 AND non_expired

    UNION ALL

    SELECT
        '06_missing_discharge_bounds',
        'B',
        'Lower bound',
        o.denominator + m.n,
        o.numerator,
        ROUND(
            100.0 * o.numerator /
            (o.denominator + m.n), 4
        ),
        NULL,
        FORMAT('Added hypothetical indexes: %s', m.n)
    FROM overall o CROSS JOIN missing_candidates m
    WHERE o.metric = 'B' AND o.scenario = 'baseline'

    UNION ALL

    SELECT
        '06_missing_discharge_bounds',
        'B',
        'Upper bound',
        o.denominator + m.n,
        o.numerator + m.n,
        ROUND(
            100.0 * (o.numerator + m.n) /
            (o.denominator + m.n), 4
        ),
        NULL,
        FORMAT('Added hypothetical indexes: %s', m.n)
    FROM overall o CROSS JOIN missing_candidates m
    WHERE o.metric = 'B' AND o.scenario = 'baseline'
)

SELECT *
FROM results
ORDER BY section, metric, category;

COMMIT;
