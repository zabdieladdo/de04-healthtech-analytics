\set ON_ERROR_STOP on
\timing on

BEGIN READ ONLY;

SET LOCAL statement_timeout = '120s';

WITH sampled_patients AS MATERIALIZED (
    SELECT patient_id
    FROM clinical.patients
    ORDER BY MD5(patient_id::text), patient_id
    LIMIT 2000
),

sample_encounters AS MATERIALIZED (
    SELECT e.*
    FROM clinical.encounters e
    JOIN sampled_patients p USING (patient_id)
),

indexes AS MATERIALIZED (
    SELECT *
    FROM sample_encounters
    WHERE discharge_date >= admission_date
      AND discharge_date <= DATE '2026-08-31' - 30
),

reference_flags AS MATERIALIZED (
    SELECT
        i.encounter_id,

        EXISTS (
            SELECT 1
            FROM sample_encounters r
            WHERE r.patient_id = i.patient_id
              AND r.encounter_id <> i.encounter_id
              AND r.admission_date - i.discharge_date
                  BETWEEN 1 AND 30
        ) AS any_1_30,

        EXISTS (
            SELECT 1
            FROM sample_encounters r
            WHERE r.patient_id = i.patient_id
              AND r.encounter_id <> i.encounter_id
              AND r.visit_type = 'inpatient'
              AND r.admission_date - i.discharge_date
                  BETWEEN 1 AND 30
        ) AS inpatient_1_30,

        EXISTS (
            SELECT 1
            FROM sample_encounters r
            WHERE r.patient_id = i.patient_id
              AND r.encounter_id <> i.encounter_id
              AND r.admission_date - i.discharge_date
                  BETWEEN 0 AND 30
        ) AS any_0_30,

        EXISTS (
            SELECT 1
            FROM sample_encounters r
            WHERE r.patient_id = i.patient_id
              AND r.encounter_id <> i.encounter_id
              AND r.visit_type = 'inpatient'
              AND r.admission_date - i.discharge_date
                  BETWEEN 0 AND 30
        ) AS inpatient_0_30

    FROM indexes i
),

minimum_gaps AS (
    SELECT
        i.encounter_id,

        MIN(r.admission_date - i.discharge_date)
            FILTER (
                WHERE r.admission_date >= i.discharge_date
            ) AS any_gap_0,

        MIN(r.admission_date - i.discharge_date)
            FILTER (
                WHERE r.admission_date > i.discharge_date
            ) AS any_gap_1,

        MIN(r.admission_date - i.discharge_date)
            FILTER (
                WHERE r.visit_type = 'inpatient'
                  AND r.admission_date >= i.discharge_date
            ) AS inpatient_gap_0,

        MIN(r.admission_date - i.discharge_date)
            FILTER (
                WHERE r.visit_type = 'inpatient'
                  AND r.admission_date > i.discharge_date
            ) AS inpatient_gap_1

    FROM indexes i
    LEFT JOIN sample_encounters r
        ON r.patient_id = i.patient_id
       AND r.encounter_id <> i.encounter_id
    GROUP BY i.encounter_id
),

candidate_flags AS (
    SELECT
        encounter_id,
        COALESCE(any_gap_1 BETWEEN 1 AND 30, FALSE)
            AS any_1_30,
        COALESCE(inpatient_gap_1 BETWEEN 1 AND 30, FALSE)
            AS inpatient_1_30,
        COALESCE(any_gap_0 BETWEEN 0 AND 30, FALSE)
            AS any_0_30,
        COALESCE(inpatient_gap_0 BETWEEN 0 AND 30, FALSE)
            AS inpatient_0_30
    FROM minimum_gaps
),

comparison AS (
    SELECT
        r.encounter_id AS reference_id,
        c.encounter_id AS candidate_id,

        r.any_1_30 IS DISTINCT FROM c.any_1_30
            AS mismatch_any_1_30,

        r.inpatient_1_30 IS DISTINCT FROM c.inpatient_1_30
            AS mismatch_inpatient_1_30,

        r.any_0_30 IS DISTINCT FROM c.any_0_30
            AS mismatch_any_0_30,

        r.inpatient_0_30 IS DISTINCT FROM c.inpatient_0_30
            AS mismatch_inpatient_0_30

    FROM reference_flags r
    FULL OUTER JOIN candidate_flags c USING (encounter_id)
)

SELECT
    (SELECT COUNT(*) FROM sampled_patients)
        AS sampled_patients,

    (SELECT COUNT(*) FROM sample_encounters)
        AS sampled_encounters,

    (SELECT COUNT(*) FROM indexes)
        AS expected_indexes,

    COUNT(*) AS compared_indexes,

    COUNT(*) FILTER (
        WHERE reference_id IS NULL
           OR candidate_id IS NULL
    ) AS missing_indexes,

    COUNT(*) FILTER (WHERE mismatch_any_1_30)
        AS mismatch_any_1_30,

    COUNT(*) FILTER (WHERE mismatch_inpatient_1_30)
        AS mismatch_inpatient_1_30,

    COUNT(*) FILTER (WHERE mismatch_any_0_30)
        AS mismatch_any_0_30,

    COUNT(*) FILTER (WHERE mismatch_inpatient_0_30)
        AS mismatch_inpatient_0_30,

    CASE
        WHEN COUNT(*) = (SELECT COUNT(*) FROM indexes)
         AND COUNT(*) > 0
         AND COUNT(*) FILTER (
            WHERE reference_id IS NULL
               OR candidate_id IS NULL
               OR mismatch_any_1_30
               OR mismatch_inpatient_1_30
               OR mismatch_any_0_30
               OR mismatch_inpatient_0_30
         ) = 0
        THEN 'PASS'
        ELSE 'FAIL'
    END AS validation_status

FROM comparison;

COMMIT;
