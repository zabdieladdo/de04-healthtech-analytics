CREATE OR REPLACE VIEW reporting.v_reporting_health AS

WITH latest AS (
    SELECT *
    FROM reporting.refresh_run
    ORDER BY refresh_run_id DESC
    LIMIT 1
),
quality AS (
    SELECT
        COUNT(*) FILTER (
            WHERE disposition = 'retained'
        ) AS retained_count,

        COUNT(*) FILTER (
            WHERE disposition = 'collapsed'
        ) AS collapsed_count,

        COUNT(*) FILTER (
            WHERE disposition = 'excluded'
        ) AS excluded_count,

        COUNT(*) AS total_exceptions
    FROM reporting.data_quality_exception
)
SELECT
    current_database() AS database_name,

    l.refresh_run_id,
    l.status AS refresh_status,
    l.started_at,
    l.completed_at,

    ROUND(
        EXTRACT(EPOCH FROM (
            l.completed_at - l.started_at
        ))::numeric / 60, 2
    ) AS duration_minutes,

    ROUND(
        EXTRACT(EPOCH FROM (
            NOW() - COALESCE(l.completed_at, l.started_at)
        ))::numeric / 3600, 2
    ) AS hours_since_refresh,

    l.reconciliation_passed,

    COALESCE(l.exception_counts, '{}'::jsonb)
        AS refresh_exception_counts,

    q.retained_count,
    q.collapsed_count,
    q.excluded_count,
    q.total_exceptions,

    CASE
        WHEN l.refresh_run_id IS NULL
            THEN 'FAIL'

        WHEN l.status IN ('failed', 'abandoned')
            THEN 'FAIL'

        WHEN l.status = 'running'
         AND NOW() - l.started_at > INTERVAL '60 minutes'
            THEN 'WARNING'

        WHEN l.status = 'running'
            THEN 'RUNNING'

        WHEN l.status <> 'succeeded'
            THEN 'WARNING'

        WHEN l.reconciliation_passed IS DISTINCT FROM TRUE
            THEN 'FAIL'

        WHEN COALESCE(
            (l.exception_counts ->> 'excluded_billing')::bigint, 0
        ) > 0
          OR COALESCE(
            (l.exception_counts ->> 'excluded_procedures')::bigint, 0
        ) > 0
            THEN 'WARNING'

        WHEN NOW() - l.completed_at > INTERVAL '24 hours'
            THEN 'WARNING'

        ELSE 'PASS'
    END AS health_status

FROM quality q
LEFT JOIN latest l ON TRUE;
