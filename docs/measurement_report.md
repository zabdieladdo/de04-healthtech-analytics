# Performance Measurement Report

Date: 2026-12-04
Status: Baseline accepted; reporting-layer comparison pending.

## 1. Objective

Establish the performance of the four clinical reporting
queries before implementing the reporting layer.

## 2. Engineering targets

| Measurement | Target |
|---|---:|
| Default-scale warm median | <= 2 seconds |
| Stress-scale warm median | <= 5 seconds |
| Stress-scale restart-cold | <= 10 seconds |

These are engineering targets, not contractual client SLAs.

## 3. Environment and workload

- PostgreSQL 16.15.
- Container allocation: 1 CPU, 1 GiB memory.
- shared_buffers: 128 MiB.
- work_mem: 4 MiB.
- Docker shared memory: 64 MiB.
- max_parallel_workers_per_gather: 2.
- Original clinical schema unchanged.

| Scale | Encounters | Patients |
|---|---:|---:|
| Factor 1 | 138,688 | 40,520 |
| Factor 4 (default) | 554,752 | 162,080 |
| Factor 12 (stress) | 1,664,256 | 486,240 |

Population counts were verified during scaling validation.
Resource settings were verified during benchmark preflight
and controlled restarts.

## 4. Measurement methodology

- Fixed order: factor 1, 4, 12; Q01 through Q04.
- One restart-cold execution per scenario.
- Five warm executions per scenario.
- Fresh psql invocation for every timed execution.
- Primary metric: main SELECT elapsed time.
- Secondary metric: whole-script wall time retained in evidence.
- Original SQL guards and parameters preserved.
- Separate EXPLAIN ANALYZE with BUFFERS, TIMING OFF,
  FORMAT JSON.
- Mandatory normalized, ordered result-hash comparison
  against frozen correctness references.
- Smoke measurements excluded.
- Operating-system caches not cleared.

## 5. Formal baseline results

All timings are milliseconds.

| Factor | Query | Cold | Warm min | Warm median | Warm max |
|---:|---|---:|---:|---:|---:|
| 1 | Q01 | 262.713 | 262.874 | 282.152 | 349.007 |
| 1 | Q02 | 3373.197 | 2264.336 | 2680.643 | 2822.203 |
| 1 | Q03 | 433.887 | 380.606 | 469.304 | 508.610 |
| 1 | Q04 | 245.040 | 250.982 | 273.602 | 429.008 |
| 4 | Q01 | 1625.670 | 1303.718 | 1358.380 | 1635.246 |
| 4 | Q02 | 8953.901 | 7026.245 | 7492.507 | 7985.892 |
| 4 | Q03 | 1605.772 | 1674.101 | 1700.284 | 1772.976 |
| 4 | Q04 | 1372.628 | 1242.946 | 1297.196 | 1395.031 |
| 12 | Q01 | 8484.528 | 6233.059 | 6369.325 | 6684.910 |
| 12 | Q02 | 25623.061 | 20633.622 | 21204.142 | 30101.434 |
| 12 | Q03 | 5372.144 | 4964.443 | 5241.002 | 5431.003 |
| 12 | Q04 | 4279.186 | 4423.172 | 4905.406 | 5920.385 |

## 6. Engineering target assessment

| Factor | Query | Warm target | Result | Cold target | Result |
|---:|---|---|---|---|---|
| 1 | Q01 | N/A | N/A | N/A | N/A |
| 1 | Q02 | N/A | N/A | N/A | N/A |
| 1 | Q03 | N/A | N/A | N/A | N/A |
| 1 | Q04 | N/A | N/A | N/A | N/A |
| 4 | Q01 | 2s | PASS | N/A | N/A |
| 4 | Q02 | 2s | FAIL | N/A | N/A |
| 4 | Q03 | 2s | PASS | N/A | N/A |
| 4 | Q04 | 2s | PASS | N/A | N/A |
| 12 | Q01 | 5s | FAIL | 10s | PASS |
| 12 | Q02 | 5s | FAIL | 10s | FAIL |
| 12 | Q03 | 5s | FAIL | 10s | PASS |
| 12 | Q04 | 5s | PASS | 10s | PASS |

Overall: 7/12 targets achieved.

Benchmark execution and correctness acceptance passed.
Baseline performance acceptance was partial.

## 7. Execution-plan evidence

These are separate plan executions, not warm timing samples.

| Factor | Query | Plan ms | Output rows | Temp read MiB | Temp written MiB | JIT |
|---:|---|---:|---:|---:|---:|---|
| 1 | Q01 | 285.137 | 864 | 6.898 | 6.922 | No |
| 1 | Q02 | 2407.409 | 300 | 53.203 | 53.266 | Yes |
| 1 | Q03 | 550.640 | 13 | 11.758 | 14.484 | No |
| 1 | Q04 | 459.082 | 312 | 7.203 | 7.227 | No |
| 4 | Q01 | 1327.754 | 864 | 41.086 | 41.180 | Yes |
| 4 | Q02 | 7899.494 | 300 | 307.586 | 324.555 | Yes |
| 4 | Q03 | 1788.340 | 13 | 119.359 | 131.062 | No |
| 4 | Q04 | 1287.543 | 312 | 28.789 | 28.891 | Yes |
| 12 | Q01 | 6355.346 | 864 | 82.750 | 83.031 | Yes |
| 12 | Q02 | 29221.245 | 300 | 1093.125 | 1186.461 | Yes |
| 12 | Q03 | 5363.970 | 13 | 443.961 | 481.820 | Yes |
| 12 | Q04 | 5748.020 | 312 | 86.359 | 86.656 | Yes |

## 8. Performance findings

### PF-01 — Expensive combination processing

Q02 misses all three engineering targets.
Stress warm median: 21.204 seconds.

Repeated normalization, joins, aggregation and sorting
produce only 300 final combinations.

Candidate: normalized diagnosis/procedure bridges and
precomputed combination and marginal counts.

### PF-02 — Cardinality estimation errors

At stress scale, the Q02 combination join estimates
3,393,560,210,434 rows but produces 2,821,512.

Q03 estimates 200 intermediate aggregate rows but
produces 1,556,196.

Candidate: materialized reporting relations with
appropriate statistics and constraints.

### PF-03 — External sorting and scalability

Q01 warm latency increases 4.69x for 3x workload growth.
Temporary writes increase approximately 2x.

External sorting occurs at every scale.
The cause of the full latency increase is not established.

Candidate: monthly encounter summaries preserving
non-additive distinct patient counts.

### PF-04 — Readmission processing

Q03 stress warm median: 5.241 seconds.
Major hash operations require up to 16 batches.

Candidate: indexed patient histories and encounter-level
eligibility and return flags calculated during refresh.

### PF-05 — Financial performance headroom

Q04 meets all three engineering targets.
Stress warm median: 4.905 seconds.
Slowest stress warm execution: 5.920 seconds.

Duplicate-detection sorting spills at every scale.

Candidate: separate billing fact, duplicate-candidate
flags and monthly financial summaries.

### PF-06 — Repeated large-to-small aggregation

Final output sizes remain constant across all scales,
while intermediate processing grows substantially.

Candidate: purpose-built reporting summaries refreshed
under a controlled batch process.

### Interpretation and alternative approaches

These findings establish observed plan behaviour,
not exclusive causes of execution latency.

TIMING OFF prevents per-node timing attribution.
Temporary block activity is a resource-use proxy.

JIT was present in Q02 at every scale, but its individual
performance contribution was not measured.

Alternative levers remain untested: session work_mem,
JIT settings, statistics, reporting indexes and query
rewrites. Clinical schema changes remain excluded.

Precomputation is a proposed design direction, not
a demonstrated performance improvement.

## 9. Correctness and evidence acceptance

- Completed scenarios: 12/12.
- Timed results: 72/72.
- Execution plans: 12/12.
- Ledger events: 168/168.
- Returned rows verified: 26,802.
- Original source checksums: 10/10 passed.
- Scenario summaries and artifact checksums passed.

Timed results were compared with frozen reference hashes
derived from previously validated query outputs.

Completed-attempt verification checked ledger records,
metadata, result and plan artifact hashes, and timing
summary consistency.

This supplements the earlier independent correctness
validation across all three workload sizes.

## 10. Limitations

- Each restart-cold measurement is a single observation.
- Cold runs show no consistent latency penalty.
- Restart-cold does not clear operating-system caches.
- Q04 validation guards can warm billing buffers.
- Each execution plan represents one separate execution.
- Five warm runs support median and range, not reliable p95.
- Temporary block activity is not peak disk consumption
  or confirmed physical disk I/O.
- Parent buffer counters include descendant activity.
- Actual plan rows are reported per loop.
- Individual contributions of JIT and other plan operations
  remain unquantified.
- Kloudkart resource usage was inspected during preflight;
  continuous inactivity was not independently established.
- Synthetic replication preserves patient-history density.
- Default workload has more patients than the client brief.
- Production concurrency and contractual SLA compliance
  have not been established.

## 11. Reporting-layer performance comparison

The reporting-layer implementation was subsequently measured
using the same three workload scales: 1x, 4x and 12x.

This is a separate benchmark from the frozen original
baseline measurement in Sections 5-10.

### 11.1 Measurement methodology

- PostgreSQL 16.15.
- One warm-up per scenario.
- Three measured repetitions per scenario.
- Seven query variants at each dataset scale.
- 63 measured executions in total.
- Median execution time used for comparison.
- Execution plans captured separately.
- Database settings and benchmark metadata preserved.

### 11.2 Reporting benchmark results

Median execution time in milliseconds:

| Query variant | 1x | 4x | 12x |
|---|---:|---:|---:|
| Q01 standard | 276.586 | 1321.286 | 4508.616 |
| Q02 support 0.001 | 1294.621 | 3749.326 | 11722.995 |
| Q02 support 0.01 | 1190.042 | 3670.382 | 10103.089 |
| Q03 planned=true | 421.857 | 1907.022 | 5825.524 |
| Q03 planned=false | 527.994 | 1874.301 | 5767.407 |
| Q04 as_recorded | 622.048 | 1094.938 | 5346.984 |
| Q04 net | 503.665 | 1050.818 | 3536.425 |

### 11.3 Execution-plan findings

Q02 is the most expensive reporting query at 12x.
Its execution plan shows substantial intermediate joins,
hash operations and sorting, with temporary block writes.

Q03 exhibits significant join cardinality underestimation
and temporary storage activity in its aggregation and
window-processing stages.

Q04 processes over 1.6 million billing records at 12x.
Its plan shows expensive joins and aggregation, alongside
a substantial estimated-versus-actual row discrepancy.

Q01 also scales with the larger encounter population,
with aggregation and temporary storage activity.

Detailed findings are preserved in:
dev_notes/evidence/reporting_benchmark/run_20261204T154859Z/plan_findings.md

### 11.4 Interpretation

The reporting benchmark establishes measured execution
performance for the implemented reporting model.

It does not establish production SLA compliance or a
controlled before-and-after performance improvement.

The original and reporting benchmark results must not
be interpreted as a direct performance comparison
without accounting for their separate measurement
conditions and query definitions.

### 11.5 Recommended optimization work

1. Investigate Q02 intermediate join cardinality.
2. Evaluate Q03 hash operations and window processing.
3. Investigate Q04 aggregation and planner estimates.
4. Evaluate PostgreSQL statistics and ANALYZE coverage.
5. Test proposed changes against frozen correctness
   references before accepting performance improvements.
6. Repeat benchmarks under identical conditions.

No unverified optimization is included in this release.

## 12. Evidence references

Local raw evidence:

- dev_notes/evidence/benchmark/suite_formal/
- dev_notes/evidence/benchmark/formal_acceptance.log
- dev_notes/evidence/benchmark/formal_plan_analysis.log

Reviewer-accessible evidence:

- evidence/benchmark/scenario_summary.csv
- evidence/benchmark/suite_summary.json
- evidence/benchmark/suite_manifest.json
- evidence/benchmark/runs.jsonl
- evidence/benchmark/formal_acceptance.txt
- evidence/benchmark/formal_plan_analysis.txt
- evidence/benchmark/plans/
- evidence/benchmark_references.json
- evidence/baseline_queries.sha256
- evidence/source_checksums.sha256

- dev_notes/evidence/reporting_benchmark/run_20261204T154859Z/metadata.json
- dev_notes/evidence/reporting_benchmark/run_20261204T154859Z/benchmark_medians.csv
- dev_notes/evidence/reporting_benchmark/run_20261204T154859Z/benchmark_results.csv
- dev_notes/evidence/reporting_benchmark/run_20261204T154859Z/plan_analysis.csv
- dev_notes/evidence/reporting_benchmark/run_20261204T154859Z/plan_findings.md

Raw query-result files and database backups remain local.
