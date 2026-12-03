BEGIN READ ONLY;

WITH eligible AS (
    SELECT e.encounter_id
    FROM clinical.encounters e
    WHERE EXISTS (
        SELECT 1
        FROM clinical.diagnoses d
        WHERE d.encounter_id = e.encounter_id
          AND NULLIF(BTRIM(d.icd10_code), '') IS NOT NULL
    )
    AND EXISTS (
        SELECT 1
        FROM clinical.procedures p
        WHERE p.encounter_id = e.encounter_id
          AND NULLIF(BTRIM(p.cpt_code), '') IS NOT NULL
    )
)

SELECT
    'population' AS metric,
    'ALL' AS code,
    COUNT(*) AS encounter_count
FROM eligible

UNION ALL

SELECT
    'diagnosis',
    REPLACE(d.icd10_code, '.', ''),
    COUNT(DISTINCT d.encounter_id)
FROM clinical.diagnoses d
JOIN eligible e USING (encounter_id)
WHERE NULLIF(BTRIM(d.icd10_code), '') IS NOT NULL
GROUP BY 2

UNION ALL

SELECT
    'primary_diagnosis',
    REPLACE(d.icd10_code, '.', ''),
    COUNT(DISTINCT d.encounter_id)
FROM clinical.diagnoses d
JOIN eligible e USING (encounter_id)
WHERE d.is_primary IS TRUE
  AND NULLIF(BTRIM(d.icd10_code), '') IS NOT NULL
GROUP BY 2

UNION ALL

SELECT
    'procedure',
    p.cpt_code,
    COUNT(DISTINCT p.encounter_id)
FROM clinical.procedures p
JOIN eligible e USING (encounter_id)
WHERE NULLIF(BTRIM(p.cpt_code), '') IS NOT NULL
GROUP BY 2;

COMMIT;
