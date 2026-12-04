# Backup and Recovery Verification

Date: 2026-12-04
Status: PASS

## Backup and restoration results

| Database | Backup size | Checksum | Archive readable | Restore duration | Fingerprints |
|---|---:|---|---|---:|---|
| healthtech_default | 40 MB | PASS | PASS | 4.645 s | Match |
| healthtech_stress | 121 MB | PASS | PASS | 23.265 s | Match |

PostgreSQL version: 16.15.
Format: PostgreSQL custom archive.
Both archives contain 29 TOC entries.
Backup files have owner-only permissions.

## Recovery method

Both backups were independently restored into
healthtech_restore_check using pg_restore with
--exit-on-error and --single-transaction.

All eight clinical table fingerprints matched
their respective source databases.

## Cleanup and source protection

The temporary restore database was removed.

The final database inventory contained only:

- healthtech
- healthtech_baseline
- healthtech_default
- healthtech_mutation
- healthtech_stress
- postgres

The original clinical database fingerprints matched
the pre-scaling fingerprints at Phase 3 closure.

All ten original source-file checksums passed.

## Operational considerations

Logical backups do not preserve planner statistics.
Run VACUUM (ANALYZE) on restored workload databases
before performance benchmarking.

Observed restoration durations exclude fingerprint
verification and are not production recovery-time
guarantees.

Backups remain local and are excluded from Git.
