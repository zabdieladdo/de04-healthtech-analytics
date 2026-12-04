# HealthTech Reporting Health Monitor

## Purpose

Provide operational visibility into the reporting
refresh pipeline across the 1x, 4x and 12x databases.

## Components

- sql/reporting/monitoring/001_reporting_health.sql
- scripts/check_reporting_health.py
- reporting.refresh_run
- reporting.data_quality_exception

## Monitoring controls

1. Latest refresh status.
2. Refresh start and completion timestamps.
3. Refresh duration.
4. Refresh freshness.
5. Reconciliation outcome.
6. Retained, collapsed and excluded exceptions.

## Health policies

| Condition | Status |
|---|---|
| Successful and reconciled refresh | PASS |
| Failed or abandoned refresh | FAIL |
| Missing refresh | FAIL |
| Reconciliation failure | FAIL |
| Running longer than 60 minutes | WARNING |
| Excluded billing or procedures | WARNING |
| Refresh older than 24 hours | WARNING |
| Other non-successful status | WARNING |

## Data quality interpretation

Retained orphan encounters are reported and preserved.
Collapsed duplicate pairs are reported separately.

Neither category automatically means that the
refresh failed.

Excluded records require operational attention.

## Operational scope

The health check is read-only.

It does not modify clinical source records,
reporting facts, dimensions or refresh history.

## Limitations

The thresholds are initial monitoring policies,
not formally approved production SLAs.

The check evaluates the latest refresh in each
database independently.

Automated scheduling and alert delivery remain
future enhancements.

