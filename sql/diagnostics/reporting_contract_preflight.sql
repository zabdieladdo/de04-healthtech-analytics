\set ON_ERROR_STOP on

BEGIN ISOLATION LEVEL REPEATABLE READ READ ONLY;

\echo '=== BILLING MANDATORY FIELDS ==='

SELECT
    COUNT(*) AS billing_rows,
    COUNT(*) FILTER (
        WHERE charge_amount IS NULL
    ) AS missing_charge,
    COUNT(*) FILTER (
        WHERE paid_amount IS NULL
    ) AS missing_paid,
    COUNT(*) FILTER (
        WHERE billed_at IS NULL
    ) AS missing_billed_date
FROM clinical.billing;

\echo '=== DIAGNOSIS INTEGRITY ==='

SELECT
    COUNT(*) AS diagnosis_rows,
    COUNT(*) FILTER (
        WHERE d.is_primary IS NULL
    ) AS missing_primary_flag,
    COUNT(*) FILTER (
        WHERE d.encounter_id IS NULL
    ) AS missing_encounter_id,
    COUNT(*) FILTER (
        WHERE d.encounter_id IS NOT NULL
          AND e.encounter_id IS NULL
    ) AS orphan_encounter,
    COUNT(*) FILTER (
        WHERE d.icd10_code IS NULL
           OR BTRIM(d.icd10_code) = ''
    ) AS missing_code
FROM clinical.diagnoses d
LEFT JOIN clinical.encounters e
    ON e.encounter_id = d.encounter_id;

\echo '=== PROCEDURE INTEGRITY ==='

SELECT
    COUNT(*) AS procedure_rows,
    COUNT(*) FILTER (
        WHERE p.encounter_id IS NULL
    ) AS missing_encounter_id,
    COUNT(*) FILTER (
        WHERE p.encounter_id IS NOT NULL
          AND e.encounter_id IS NULL
    ) AS orphan_encounter,
    COUNT(*) FILTER (
        WHERE p.cpt_code IS NULL
           OR BTRIM(p.cpt_code) = ''
    ) AS missing_code
FROM clinical.procedures p
LEFT JOIN clinical.encounters e
    ON e.encounter_id = p.encounter_id;

\echo '=== DIAGNOSIS NORMALIZATION EVIDENCE ==='

WITH code_groups AS (
    SELECT
        REPLACE(icd10_code, '.', '') AS comparison_key,
        COUNT(DISTINCT icd10_code) AS raw_variants,
        COUNT(DISTINCT icd10_description)
            AS description_variants,
        COUNT(*) AS source_rows
    FROM clinical.diagnoses
    WHERE icd10_code IS NOT NULL
    GROUP BY 1
)
SELECT
    SUM(raw_variants) AS raw_codes,
    COUNT(*) AS candidate_canonical_codes,
    COUNT(*) FILTER (
        WHERE raw_variants > 1
    ) AS equivalence_groups,
    COUNT(*) FILTER (
        WHERE description_variants > 1
    ) AS conflicting_description_groups,
    SUM(source_rows) AS source_rows
FROM code_groups;

\echo '=== PROCEDURE DIMENSION EVIDENCE ==='

SELECT
    COUNT(DISTINCT cpt_code) AS distinct_codes,
    COUNT(DISTINCT (cpt_code, cpt_description))
        AS distinct_code_description_pairs
FROM clinical.procedures;

\echo '=== EXACT FINANCIAL RECONCILIATION TARGET ==='

SELECT
    COUNT(*) AS billing_rows,
    SUM(charge_amount) AS total_charges,
    SUM(paid_amount) AS total_paid,
    SUM(charge_amount) - SUM(paid_amount)
        AS charge_payment_difference
FROM clinical.billing;

COMMIT;
