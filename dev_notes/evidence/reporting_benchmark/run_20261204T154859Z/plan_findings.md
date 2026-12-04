# Reporting Model Execution Plan Findings

## Benchmark context

- PostgreSQL 16.15
- Dataset scales: 1x, 4x and 12x
- work_mem: 4MB
- shared_buffers: 128MB
- effective_cache_size: 4GB
- Warmups: 1
- Measured repetitions: 3
- Total measured executions: 63

## Q02: Diagnosis and Procedure Combinations

At 12x:
- Median execution time: 11,722.995 ms
- Actual diagnosis triples: 2,821,512
- Top-level sort temporary blocks written: 74,122
- Large intermediate hash joins spill to temporary storage.
- A merge join estimated approximately 65 trillion rows
  but actually produced approximately 2.82 million.

Finding:
Severe cardinality-estimation errors and substantial
intermediate join, hash and sorting costs.

## Q03: Readmission Rates

At 12x:
- Median planned=true execution: 5,825.524 ms
- An important join produced 1,556,196 rows.
- Estimated rows: 181,153.
- Top-level sort temporary blocks written: 52,838.

Finding:
Join cardinality underestimation, hash-operation memory
pressure and expensive sorting/window operations.

## Q04: Monthly Revenue

At 12x:
- Median as_recorded execution: 5,346.984 ms
- Billing rows processed: 1,639,344.
- Final output: 312 rows.
- Estimated final output: approximately 29.5 million rows.
- Top-level sort temporary blocks written: 15,163.

Finding:
Significant cardinality-estimation error and expensive
aggregation/join processing.

## Optimization recommendations

1. Investigate Q02 intermediate join cardinality and
   repeated sorting/window operations.
2. Investigate Q03 join estimates and hash-operation spills.
3. Investigate Q04 planner estimates and aggregation strategy.
4. Evaluate PostgreSQL statistics and ANALYZE coverage.
5. Test any optimization independently against the frozen
   correctness references.
6. Repeat benchmarks after optimization using identical
   measurement conditions.

No production query changes are justified solely by
these diagnostic observations.

