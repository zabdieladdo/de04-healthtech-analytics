-- Layer 1: Independent dataset integrity measurements.
-- Expectations are derived from the measured factor-1 dataset.

BEGIN ISOLATION LEVEL REPEATABLE READ READ ONLY;

-- Validation-only execution policy.
-- Avoid dynamic shared memory pressure from the
-- combined integrity measurement statement.
-- ERR-SCALE-03: SQLSTATE 53100.
SET LOCAL max_parallel_workers_per_gather = 0;


SELECT
    'specialties' AS metric,
    count(*)::text AS measured_value,
    'constant' AS scaling_rule
FROM clinical.specialties

UNION ALL

SELECT 'departments', count(*)::text, 'constant'
FROM clinical.departments

UNION ALL

SELECT 'providers', count(*)::text, 'constant'
FROM clinical.providers

UNION ALL

SELECT 'patients', count(*)::text, 'multiply'
FROM clinical.patients

UNION ALL

SELECT 'encounters', count(*)::text, 'multiply'
FROM clinical.encounters

UNION ALL

SELECT 'diagnoses', count(*)::text, 'multiply'
FROM clinical.diagnoses

UNION ALL

SELECT 'procedures', count(*)::text, 'multiply'
FROM clinical.procedures

UNION ALL

SELECT 'billing', count(*)::text, 'multiply'
FROM clinical.billing

UNION ALL

SELECT
    'orphan_patient_encounters',
    count(*)::text,
    'multiply'
FROM clinical.encounters e
LEFT JOIN clinical.patients p
    ON p.patient_id = e.patient_id
WHERE e.patient_id IS NOT NULL
  AND p.patient_id IS NULL

UNION ALL

SELECT
    'distinct_orphan_patient_ids',
    count(DISTINCT e.patient_id)::text,
    'multiply'
FROM clinical.encounters e
LEFT JOIN clinical.patients p
    ON p.patient_id = e.patient_id
WHERE e.patient_id IS NOT NULL
  AND p.patient_id IS NULL

UNION ALL

SELECT
    'orphan_billing_records',
    count(*)::text,
    'multiply'
FROM clinical.billing b
LEFT JOIN clinical.encounters e
    ON e.encounter_id = b.encounter_id
WHERE b.encounter_id IS NOT NULL
  AND e.encounter_id IS NULL

UNION ALL

SELECT
    'distinct_orphan_billing_encounter_ids',
    count(DISTINCT b.encounter_id)::text,
    'multiply'
FROM clinical.billing b
LEFT JOIN clinical.encounters e
    ON e.encounter_id = b.encounter_id
WHERE b.encounter_id IS NOT NULL
  AND e.encounter_id IS NULL

UNION ALL

SELECT
    'unmatched_provider_encounters',
    count(*)::text,
    'multiply'
FROM clinical.encounters e
LEFT JOIN clinical.providers p
    ON p.provider_id = e.provider_id
WHERE e.provider_id IS NOT NULL
  AND p.provider_id IS NULL

UNION ALL

SELECT
    'distinct_unmatched_provider_ids',
    count(DISTINCT e.provider_id)::text,
    'constant'
FROM clinical.encounters e
LEFT JOIN clinical.providers p
    ON p.provider_id = e.provider_id
WHERE e.provider_id IS NOT NULL
  AND p.provider_id IS NULL

UNION ALL

SELECT
    'missing_department_references',
    count(*)::text,
    'multiply'
FROM clinical.encounters
WHERE department_id IS NULL


UNION ALL

SELECT 'total_signed_charges',
       sum(charge_amount)::text, 'multiply'
FROM clinical.billing

UNION ALL

SELECT 'total_recorded_payments',
       sum(paid_amount)::text, 'multiply'
FROM clinical.billing

UNION ALL

SELECT 'negative_charge_records',
       count(*)::text, 'multiply'
FROM clinical.billing
WHERE charge_amount < 0

UNION ALL

SELECT 'negative_charge_total',
       sum(charge_amount)::text, 'multiply'
FROM clinical.billing
WHERE charge_amount < 0

UNION ALL

SELECT 'overpayment_records',
       count(*)::text, 'multiply'
FROM clinical.billing
WHERE paid_amount > charge_amount

UNION ALL

SELECT 'suspected_duplicate_billing_groups',
       count(*)::text, 'multiply'
FROM (
    SELECT encounter_id, charge_amount, paid_amount,
           payer_type, billed_at, payment_status
    FROM clinical.billing
    GROUP BY encounter_id, charge_amount, paid_amount,
             payer_type, billed_at, payment_status
    HAVING count(*) > 1
) duplicates

UNION ALL

SELECT 'suspected_excess_billing_records',
       coalesce(sum(n - 1), 0)::text, 'multiply'
FROM (
    SELECT count(*) AS n
    FROM clinical.billing
    GROUP BY encounter_id, charge_amount, paid_amount,
             payer_type, billed_at, payment_status
    HAVING count(*) > 1
) duplicates

UNION ALL

SELECT 'repeated_diagnosis_excess',
       coalesce(sum(n - 1), 0)::text, 'multiply'
FROM (
    SELECT count(*) AS n
    FROM clinical.diagnoses
    GROUP BY encounter_id, icd10_code
    HAVING count(*) > 1
) duplicates

UNION ALL

SELECT 'orphan_diagnosis_records',
       count(*)::text, 'multiply'
FROM clinical.diagnoses d
WHERE d.encounter_id IS NOT NULL
AND NOT EXISTS (
    SELECT 1 FROM clinical.encounters e
    WHERE e.encounter_id = d.encounter_id
)

UNION ALL

SELECT 'orphan_procedure_records',
       count(*)::text, 'multiply'
FROM clinical.procedures p
WHERE p.encounter_id IS NOT NULL
AND NOT EXISTS (
    SELECT 1 FROM clinical.encounters e
    WHERE e.encounter_id = p.encounter_id
)

UNION ALL

SELECT 'encounters_with_diagnoses',
       count(DISTINCT encounter_id)::text, 'multiply'
FROM clinical.diagnoses

UNION ALL

SELECT 'encounters_with_procedures',
       count(DISTINCT encounter_id)::text, 'multiply'
FROM clinical.procedures

UNION ALL

SELECT 'encounters_with_billing',
       count(*)::text, 'multiply'
FROM clinical.encounters e
WHERE EXISTS (
    SELECT 1 FROM clinical.billing b
    WHERE b.encounter_id = e.encounter_id
)

UNION ALL

SELECT 'specialty_disagreements',
       count(*)::text, 'multiply'
FROM clinical.encounters e
JOIN clinical.providers p
    ON p.provider_id = e.provider_id
WHERE e.specialty_id <> p.specialty_id

UNION ALL

SELECT 'missing_discharge_dates',
       count(*)::text, 'multiply'
FROM clinical.encounters
WHERE discharge_date IS NULL

UNION ALL

SELECT 'invalid_discharge_dates',
       count(*)::text, 'multiply'
FROM clinical.encounters
WHERE discharge_date < admission_date

UNION ALL

SELECT 'missing_inpatient_discharge_dates',
       count(*)::text, 'multiply'
FROM clinical.encounters
WHERE visit_type = 'inpatient'
AND discharge_date IS NULL

UNION ALL

SELECT 'invalid_inpatient_discharge_dates',
       count(*)::text, 'multiply'
FROM clinical.encounters
WHERE visit_type = 'inpatient'
AND discharge_date < admission_date

UNION ALL

SELECT 'earliest_admission_date',
       min(admission_date)::text, 'constant'
FROM clinical.encounters

UNION ALL

SELECT 'latest_admission_date',
       max(admission_date)::text, 'constant'
FROM clinical.encounters

UNION ALL

SELECT 'encounters_without_activity',
       count(*)::text, 'multiply'
FROM clinical.encounters e
WHERE NOT EXISTS (
    SELECT 1 FROM clinical.diagnoses d
    WHERE d.encounter_id = e.encounter_id
)
AND NOT EXISTS (
    SELECT 1 FROM clinical.procedures p
    WHERE p.encounter_id = e.encounter_id
)
AND NOT EXISTS (
    SELECT 1 FROM clinical.billing b
    WHERE b.encounter_id = e.encounter_id
)

ORDER BY metric;

COMMIT;
