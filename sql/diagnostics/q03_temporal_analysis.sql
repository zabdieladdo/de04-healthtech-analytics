BEGIN READ ONLY;

SET LOCAL statement_timeout = '60s';

\echo === 1. AUGUST ADMISSIONS AND MISSING DISCHARGES ===

SELECT
    admission_date,
    visit_type,
    COUNT(*) AS admissions,
    COUNT(*) FILTER (
        WHERE discharge_date IS NULL
    ) AS missing_discharge,
    ROUND(
        100.0 * COUNT(*) FILTER (
            WHERE discharge_date IS NULL
        ) / COUNT(*),
        2
    ) AS missing_pct
FROM clinical.encounters
WHERE admission_date >= DATE '2026-08-01'
GROUP BY admission_date, visit_type
ORDER BY admission_date, visit_type;


\echo === 2. CONSOLIDATED TEMPORAL ANALYSIS ===

WITH eligible AS (
    SELECT
        e.encounter_id,
        e.patient_id,
        e.visit_type,
        e.admission_date,
        e.discharge_date,
        e.discharge_disposition
    FROM clinical.encounters e
    JOIN clinical.patients p USING (patient_id)
    WHERE e.discharge_date >= e.admission_date
      AND e.discharge_date <= DATE '2026-08-31' - 30
),

linked AS (
    SELECT
        i.encounter_id,
        i.visit_type,
        i.discharge_disposition,
        r.visit_type AS return_visit_type,
        r.admission_date - i.discharge_date AS gap_days
    FROM eligible i
    LEFT JOIN clinical.encounters r
        ON r.patient_id = i.patient_id
       AND r.encounter_id <> i.encounter_id
       AND r.admission_date >= i.admission_date
),

per_index AS MATERIALIZED (
    SELECT
        encounter_id,
        visit_type,
        discharge_disposition,

        MIN(gap_days) AS earliest_gap,

        MIN(gap_days) FILTER (
            WHERE gap_days > 0
        ) AS first_positive_gap,

        COALESCE(
            BOOL_OR(gap_days < 0), FALSE
        ) AS has_overlap,

        COALESCE(
            BOOL_OR(gap_days = 0), FALSE
        ) AS has_day_zero,

        COALESCE(
            BOOL_OR(gap_days BETWEEN 1 AND 30),
            FALSE
        ) AS any_return,

        COALESCE(
            BOOL_OR(
                gap_days BETWEEN 1 AND 30
                AND return_visit_type = 'inpatient'
            ),
            FALSE
        ) AS inpatient_return

    FROM linked
    GROUP BY
        encounter_id,
        visit_type,
        discharge_disposition
),

summary AS (

    SELECT
        'definition' AS analysis,
        'A - Any index, any return' AS category,
        COUNT(*) AS denominator,
        COUNT(*) FILTER (
            WHERE any_return
        ) AS numerator
    FROM per_index
    WHERE discharge_disposition IS DISTINCT FROM 'expired'

    UNION ALL

    SELECT
        'definition',
        'B - Inpatient index, inpatient return',
        COUNT(*),
        COUNT(*) FILTER (WHERE inpatient_return)
    FROM per_index
    WHERE visit_type = 'inpatient'
      AND discharge_disposition IS DISTINCT FROM 'expired'

    UNION ALL

    SELECT
        'definition',
        'C - Inpatient index, any return',
        COUNT(*),
        COUNT(*) FILTER (WHERE any_return)
    FROM per_index
    WHERE visit_type = 'inpatient'
      AND discharge_disposition IS DISTINCT FROM 'expired'

    UNION ALL

    SELECT
        'disposition_all',
        discharge_disposition,
        COUNT(*),
        COUNT(*) FILTER (WHERE any_return)
    FROM per_index
    GROUP BY discharge_disposition

    UNION ALL

    SELECT
        'disposition_inpatient',
        discharge_disposition,
        COUNT(*),
        COUNT(*) FILTER (WHERE any_return)
    FROM per_index
    WHERE visit_type = 'inpatient'
    GROUP BY discharge_disposition

    UNION ALL

    SELECT
        'temporal_quality',
        'Has overlapping candidate',
        COUNT(*),
        COUNT(*) FILTER (WHERE has_overlap)
    FROM per_index

    UNION ALL

    SELECT
        'temporal_quality',
        'Has day-zero return',
        COUNT(*),
        COUNT(*) FILTER (WHERE has_day_zero)
    FROM per_index

    UNION ALL

    SELECT
        'temporal_quality',
        'Day-zero return without day 1-30 return',
        COUNT(*),
        COUNT(*) FILTER (
            WHERE has_day_zero AND NOT any_return
        )
    FROM per_index

    UNION ALL

    SELECT
        'positive_gap_distribution',
        '01 - Days 1-7',
        COUNT(*),
        COUNT(*) FILTER (
            WHERE first_positive_gap BETWEEN 1 AND 7
        )
    FROM per_index

    UNION ALL

    SELECT
        'positive_gap_distribution',
        '02 - Days 8-14',
        COUNT(*),
        COUNT(*) FILTER (
            WHERE first_positive_gap BETWEEN 8 AND 14
        )
    FROM per_index

    UNION ALL

    SELECT
        'positive_gap_distribution',
        '03 - Days 15-30',
        COUNT(*),
        COUNT(*) FILTER (
            WHERE first_positive_gap BETWEEN 15 AND 30
        )
    FROM per_index

    UNION ALL

    SELECT
        'positive_gap_distribution',
        '04 - Days 31+',
        COUNT(*),
        COUNT(*) FILTER (
            WHERE first_positive_gap > 30
        )
    FROM per_index

    UNION ALL

    SELECT
        'positive_gap_distribution',
        '05 - No positive gap observed',
        COUNT(*),
        COUNT(*) FILTER (
            WHERE first_positive_gap IS NULL
        )
    FROM per_index
)

SELECT
    analysis,
    category,
    denominator,
    numerator,
    ROUND(
        100.0 * numerator / NULLIF(denominator, 0),
        4
    ) AS percentage
FROM summary
ORDER BY analysis, category;

COMMIT;
