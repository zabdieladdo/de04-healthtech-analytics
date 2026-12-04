BEGIN;

SET LOCAL search_path TO reporting, clinical, public;

-- =====================================================
-- 1. LOAD AND VALIDATE VERSIONED DIAGNOSIS SEED
-- =====================================================

CREATE TEMP TABLE stg_diagnosis_code_map (
    raw_code TEXT NOT NULL PRIMARY KEY,
    canonical_code TEXT NOT NULL,
    mapping_reason TEXT NOT NULL,
    source_row_count BIGINT NOT NULL
) ON COMMIT DROP;

\copy stg_diagnosis_code_map FROM '/tmp/diagnosis_code_map.csv' WITH (FORMAT CSV, HEADER TRUE)

DO $$
BEGIN
    IF (SELECT COUNT(*) FROM stg_diagnosis_code_map) <> 37 THEN
        RAISE EXCEPTION 'Expected 37 diagnosis mappings';
    END IF;

    IF (SELECT COUNT(DISTINCT canonical_code)
        FROM stg_diagnosis_code_map) <> 20 THEN
        RAISE EXCEPTION 'Expected 20 canonical codes';
    END IF;

    IF (SELECT SUM(source_row_count)
        FROM stg_diagnosis_code_map) <> 255612 THEN
        RAISE EXCEPTION 'Diagnosis source count mismatch';
    END IF;

    IF EXISTS (
        SELECT 1
        FROM stg_diagnosis_code_map s
        LEFT JOIN (
            SELECT icd10_code, COUNT(*) AS actual_count
            FROM clinical.diagnoses
            GROUP BY icd10_code
        ) d ON d.icd10_code = s.raw_code
        WHERE d.icd10_code IS NULL
           OR d.actual_count <> s.source_row_count
    ) THEN
        RAISE EXCEPTION 'Diagnosis seed row counts do not match source';
    END IF;

    IF (SELECT COUNT(DISTINCT icd10_code)
        FROM clinical.diagnoses) <> 37 THEN
        RAISE EXCEPTION 'Unexpected number of source diagnosis codes';
    END IF;
END $$;

-- =====================================================
-- 2. PREVENT ACCIDENTAL RELOAD
-- =====================================================

DO $$
BEGIN
    IF EXISTS (
        SELECT 1
        FROM reporting.dim_specialty
        UNION ALL
        SELECT 1 FROM reporting.dim_department
        UNION ALL
        SELECT 1 FROM reporting.dim_diagnosis
        UNION ALL
        SELECT 1 FROM reporting.dim_procedure
        UNION ALL
        SELECT 1 FROM reporting.diagnosis_code_map
    ) THEN
        RAISE EXCEPTION 'Reference dimensions are not empty';
    END IF;
END $$;

-- =====================================================
-- 3. SPECIALTIES
-- =====================================================

INSERT INTO reporting.dim_specialty (
    specialty_id,
    specialty_name
)
SELECT specialty_id, specialty_name
FROM clinical.specialties;

-- =====================================================
-- 4. DEPARTMENTS
-- =====================================================

INSERT INTO reporting.dim_department (
    department_id,
    department_name,
    hospital_id,
    hospital_name
)
SELECT
    department_id,
    department_name,
    hospital_id,
    hospital_name
FROM clinical.departments;

-- =====================================================
-- 5. PROCEDURES
-- One row per distinct procedure code.
-- =====================================================

INSERT INTO reporting.dim_procedure (
    cpt_code,
    cpt_description
)
SELECT
    cpt_code,
    MIN(cpt_description)
FROM clinical.procedures
GROUP BY cpt_code;

-- =====================================================
-- 6. CANONICAL DIAGNOSES
-- Descriptions are consistent within each mapping.
-- =====================================================

INSERT INTO reporting.dim_diagnosis (
    icd10_code,
    icd10_description
)
SELECT
    s.canonical_code,
    MIN(d.icd10_description)
FROM stg_diagnosis_code_map s
JOIN clinical.diagnoses d
    ON d.icd10_code = s.raw_code
GROUP BY s.canonical_code;

-- =====================================================
-- 7. PERSIST THE VERSIONED MAPPING
-- =====================================================

INSERT INTO reporting.diagnosis_code_map (
    raw_code,
    canonical_code,
    mapping_reason,
    source_row_count
)
SELECT
    raw_code,
    canonical_code,
    mapping_reason,
    source_row_count
FROM stg_diagnosis_code_map;

-- =====================================================
-- 8. ACCEPTANCE ASSERTIONS
-- =====================================================

DO $$
BEGIN
    IF (SELECT COUNT(*) FROM reporting.dim_specialty) <> 12
       OR (SELECT COUNT(*) FROM reporting.dim_department) <> 33
       OR (SELECT COUNT(*) FROM reporting.dim_diagnosis) <> 20
       OR (SELECT COUNT(*) FROM reporting.dim_procedure) <> 15
       OR (SELECT COUNT(*) FROM reporting.diagnosis_code_map) <> 37
    THEN
        RAISE EXCEPTION 'Dimension acceptance counts failed';
    END IF;

    IF EXISTS (
        SELECT 1
        FROM reporting.dim_diagnosis d
        LEFT JOIN (
            SELECT DISTINCT canonical_code
            FROM reporting.diagnosis_code_map
        ) m ON m.canonical_code = d.icd10_code
        WHERE m.canonical_code IS NULL
    ) THEN
        RAISE EXCEPTION 'Unmapped canonical diagnosis found';
    END IF;
END $$;

COMMIT;
