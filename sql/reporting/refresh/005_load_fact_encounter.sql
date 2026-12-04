
-- ============================================================
-- 005. LOAD FACT ENCOUNTER
-- Grain: exactly one source encounter.
-- Run inside the driver's T3 transaction.
-- ============================================================

SET LOCAL search_path TO reporting, clinical, public;

INSERT INTO reporting.fact_encounter (
    encounter_id,
    patient_id,
    patient_matched,
    provider_id,
    provider_version_id,
    source_specialty_id,
    specialty_id,
    source_department_id,
    department_id,
    encounter_specialty_status,
    specialty_comparison,
    encounter_department_status,
    visit_type,
    admission_date,
    discharge_date,
    admission_source,
    discharge_disposition
)
SELECT
    e.encounter_id,

    -- Preserve the original patient identifier.
    e.patient_id,

    EXISTS (
        SELECT 1
        FROM clinical.patients p
        WHERE p.patient_id = e.patient_id
    ) AS patient_matched,

    -- Preserve the original provider identifier.
    e.provider_id,

    -- Resolve only within observed provider-version dates.
    pv.provider_version_id,

    e.specialty_id AS source_specialty_id,
    ds.specialty_id,

    e.department_id AS source_department_id,
    dd.department_id,

    -- Encounter specialty resolution.
    CASE
        WHEN e.specialty_id IS NULL
            THEN 'missing'
        WHEN ds.specialty_id IS NULL
            THEN 'unmapped'
        ELSE 'recorded'
    END AS encounter_specialty_status,

    -- Compare encounter specialty with the provider's
    -- current source specialty at refresh time.
    CASE
        WHEN e.specialty_id IS NULL
          OR cp.specialty_id IS NULL
            THEN 'unavailable'
        WHEN e.specialty_id = cp.specialty_id
            THEN 'agrees'
        ELSE 'differs'
    END AS specialty_comparison,

    -- Encounter department is independent of provider
    -- department assignment.
    CASE
        WHEN e.department_id IS NULL
            THEN 'missing'
        WHEN dd.department_id IS NULL
            THEN 'unmapped'
        ELSE 'recorded'
    END AS encounter_department_status,

    e.visit_type,
    e.admission_date,
    e.discharge_date,
    e.admission_source,
    e.discharge_disposition

FROM clinical.encounters e

LEFT JOIN clinical.providers cp
    ON cp.provider_id = e.provider_id

LEFT JOIN reporting.dim_specialty ds
    ON ds.specialty_id = e.specialty_id

LEFT JOIN reporting.dim_department dd
    ON dd.department_id = e.department_id

LEFT JOIN reporting.dim_provider pv
    ON pv.provider_id = e.provider_id
   AND e.admission_date IS NOT NULL
   AND e.admission_date >= pv.valid_from
   AND (
       pv.valid_to IS NULL
       OR e.admission_date < pv.valid_to
   );

-- ============================================================
-- ACCEPTANCE ASSERTIONS
-- ============================================================

DO $$
DECLARE
    source_count BIGINT;
    loaded_count BIGINT;
BEGIN
    SELECT COUNT(*)
    INTO source_count
    FROM clinical.encounters;

    SELECT COUNT(*)
    INTO loaded_count
    FROM reporting.fact_encounter;

    IF source_count <> loaded_count THEN
        RAISE EXCEPTION
            'Encounter reconciliation failed: source %, loaded %',
            source_count,
            loaded_count;
    END IF;

    IF EXISTS (
        SELECT encounter_id
        FROM reporting.fact_encounter
        GROUP BY encounter_id
        HAVING COUNT(*) > 1
    ) THEN
        RAISE EXCEPTION
            'Duplicate encounter grain detected';
    END IF;

    IF EXISTS (
        SELECT 1
        FROM reporting.fact_encounter
        WHERE patient_matched = TRUE
          AND patient_id IS NULL
    ) THEN
        RAISE EXCEPTION
            'Invalid patient matching detected';
    END IF;

    RAISE NOTICE
        'Encounter fact loaded successfully: % rows',
        loaded_count;
END;
$$;
