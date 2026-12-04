-- T3.2: evidence at provider/department grain from recorded encounters.
-- Same-day conflicting departments are counted and are never used to infer
-- a clean assignment transition.

DELETE FROM reporting.provider_department_evidence;

WITH provider_days AS (
    SELECT
        e.provider_id,
        e.department_id,
        e.admission_date,
        COUNT(*)::BIGINT AS encounter_count
    FROM clinical.encounters e
    JOIN clinical.providers p ON p.provider_id = e.provider_id
    WHERE e.provider_id IS NOT NULL
      AND e.department_id IS NOT NULL
      AND e.admission_date IS NOT NULL
    GROUP BY e.provider_id, e.department_id, e.admission_date
),
daily_conflicts AS (
    SELECT
        provider_id,
        admission_date,
        COUNT(DISTINCT department_id) > 1 AS has_conflict
    FROM provider_days
    GROUP BY provider_id, admission_date
),
provider_conflicts AS (
    SELECT
        provider_id,
        COUNT(*) FILTER (WHERE has_conflict)::INTEGER AS conflicting_days
    FROM daily_conflicts
    GROUP BY provider_id
),
clean_days AS (
    SELECT
        provider_id,
        admission_date,
        MIN(department_id) AS department_id
    FROM provider_days
    GROUP BY provider_id, admission_date
    HAVING COUNT(DISTINCT department_id) = 1
),
transitions AS (
    SELECT
        provider_id,
        COUNT(*) FILTER (
            WHERE previous_department IS NOT NULL
              AND department_id <> previous_department
        )::INTEGER AS transition_count
    FROM (
        SELECT
            provider_id,
            admission_date,
            department_id,
            LAG(department_id) OVER (
                PARTITION BY provider_id ORDER BY admission_date
            ) AS previous_department
        FROM clean_days
    ) ordered_days
    GROUP BY provider_id
),
provider_patterns AS (
    SELECT
        p.provider_id,
        COUNT(DISTINCT pd.department_id)::INTEGER AS department_count,
        COALESCE(pc.conflicting_days, 0)::INTEGER AS conflicting_days,
        COALESCE(t.transition_count, 0)::INTEGER AS transition_count,
        CASE
            WHEN COALESCE(pc.conflicting_days, 0) > 0
                THEN 'same_day_conflict'
            WHEN COUNT(DISTINCT pd.department_id) = 1
                THEN 'single_department'
            WHEN COUNT(DISTINCT pd.department_id) = 2
             AND COALESCE(t.transition_count, 0) = 1
                THEN 'single_transition'
            WHEN COUNT(DISTINCT pd.department_id) > 1
             AND COALESCE(t.transition_count, 0) > 1
                THEN 'repeated_switching'
            ELSE 'same_day_conflict'
        END AS evidence_pattern
    FROM clinical.providers p
    LEFT JOIN provider_days pd ON pd.provider_id = p.provider_id
    LEFT JOIN provider_conflicts pc ON pc.provider_id = p.provider_id
    LEFT JOIN transitions t ON t.provider_id = p.provider_id
    GROUP BY p.provider_id, pc.conflicting_days, t.transition_count
),
evidence AS (
    SELECT
        pd.provider_id,
        pd.department_id,
        MIN(pd.admission_date) AS first_observed_date,
        MAX(pd.admission_date) AS last_observed_date,
        SUM(pd.encounter_count)::BIGINT AS observed_encounters,
        COUNT(DISTINCT pd.admission_date)::INTEGER AS observed_days,
        pp.evidence_pattern,
        pp.conflicting_days,
        CASE
            WHEN pp.evidence_pattern = 'single_department'
                THEN 'moderate'
            ELSE 'low'
        END AS confidence
    FROM provider_days pd
    JOIN provider_patterns pp ON pp.provider_id = pd.provider_id
    GROUP BY
        pd.provider_id, pd.department_id,
        pp.evidence_pattern, pp.conflicting_days
)
INSERT INTO reporting.provider_department_evidence (
    provider_id, department_id, first_observed_date, last_observed_date,
    observed_encounters, observed_days, evidence_pattern,
    conflicting_days, confidence
)
SELECT
    provider_id, department_id, first_observed_date, last_observed_date,
    observed_encounters, observed_days, evidence_pattern,
    conflicting_days, confidence
FROM evidence;
