BEGIN;

CREATE SCHEMA IF NOT EXISTS reporting;

CREATE EXTENSION IF NOT EXISTS btree_gist;

SET LOCAL search_path TO reporting, public;

-- =====================================================
-- 1. CORE DIMENSIONS
-- =====================================================

CREATE TABLE dim_specialty (
    specialty_id INTEGER PRIMARY KEY,
    specialty_name TEXT
);

COMMENT ON TABLE dim_specialty IS
'Grain: one source specialty.';

CREATE TABLE dim_department (
    department_id INTEGER PRIMARY KEY,
    department_name TEXT,
    hospital_id INTEGER,
    hospital_name TEXT
);

COMMENT ON TABLE dim_department IS
'Grain: one source department. Hospital attributes retained here.';

CREATE TABLE dim_diagnosis (
    icd10_code TEXT PRIMARY KEY,
    icd10_description TEXT
);

COMMENT ON TABLE dim_diagnosis IS
'Grain: one canonical diagnosis code.';

CREATE TABLE dim_procedure (
    cpt_code TEXT PRIMARY KEY,
    cpt_description TEXT
);

COMMENT ON TABLE dim_procedure IS
'Grain: one procedure code.';

-- =====================================================
-- 2. REFRESH AUDIT
-- Created before snapshots because snapshots reference it.
-- =====================================================

CREATE TABLE refresh_run (
    refresh_run_id BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    started_at TIMESTAMPTZ NOT NULL,
    completed_at TIMESTAMPTZ,
    observation_cutoff DATE NOT NULL,

    status TEXT NOT NULL CHECK (
        status IN (
            'pending',
            'running',
            'succeeded',
            'failed',
            'skipped_locked',
            'abandoned'
        )
    ),

    source_counts JSONB,
    loaded_counts JSONB,
    exception_counts JSONB,
    reconciliation_passed BOOLEAN,
    error_message TEXT
);

CREATE UNIQUE INDEX uq_refresh_run_single_running
ON refresh_run ((1))
WHERE status = 'running';

COMMENT ON TABLE refresh_run IS
'Grain: one refresh attempt. Persistent operational audit.';

-- =====================================================
-- 3. PROVIDER VERSION DIMENSION
-- valid_from inclusive; valid_to exclusive.
-- =====================================================

CREATE TABLE dim_provider (
    provider_version_id BIGINT
        GENERATED ALWAYS AS IDENTITY PRIMARY KEY,

    provider_id INTEGER NOT NULL,

    department_id INTEGER
        REFERENCES dim_department(department_id),

    specialty_id INTEGER
        REFERENCES dim_specialty(specialty_id),

    valid_from DATE NOT NULL,
    valid_to DATE,

    provenance TEXT NOT NULL CHECK (
        provenance IN (
            'recorded_observation',
            'recorded_snapshot',
            'inferred_backward'
        )
    ),

    confidence TEXT NOT NULL CHECK (
        confidence IN (
            'moderate',
            'low',
            'unknown',
            'recorded'
        )
    ),

    CONSTRAINT ck_provider_validity
        CHECK (valid_to IS NULL OR valid_to > valid_from),

    CONSTRAINT uq_provider_version_ownership
        UNIQUE (provider_id, provider_version_id),

    CONSTRAINT ex_provider_nonoverlapping_versions
        EXCLUDE USING gist (
            provider_id WITH =,
            daterange(valid_from, valid_to, '[)') WITH &&
        )
);

CREATE UNIQUE INDEX uq_provider_open_version
ON dim_provider(provider_id)
WHERE valid_to IS NULL;

COMMENT ON TABLE dim_provider IS
'Grain: one resolved or inferred provider version.';

-- =====================================================
-- 4. PERSISTENT PROVIDER ASSIGNMENT SNAPSHOTS
-- Raw department and specialty identifiers are retained.
-- =====================================================

CREATE TABLE provider_assignment_snapshot (
    provider_id INTEGER NOT NULL,
    observed_at TIMESTAMPTZ NOT NULL,

    department_id INTEGER,
    specialty_id INTEGER,

    refresh_run_id BIGINT NOT NULL
        REFERENCES refresh_run(refresh_run_id),

    PRIMARY KEY (provider_id, observed_at)
);

COMMENT ON TABLE provider_assignment_snapshot IS
'Grain: one captured provider attribute change.
Append-only business history. Not part of staging swaps.';

-- =====================================================
-- 5. REBUILDABLE PROVIDER DEPARTMENT EVIDENCE
-- =====================================================

CREATE TABLE provider_department_evidence (
    provider_id INTEGER NOT NULL,
    department_id INTEGER NOT NULL
        REFERENCES dim_department(department_id),

    first_observed_date DATE NOT NULL,
    last_observed_date DATE NOT NULL,

    observed_encounters BIGINT NOT NULL
        CHECK (observed_encounters > 0),

    observed_days INTEGER NOT NULL
        CHECK (observed_days > 0),

    evidence_pattern TEXT NOT NULL CHECK (
        evidence_pattern IN (
            'single_department',
            'single_transition',
            'repeated_switching',
            'same_day_conflict'
        )
    ),

    conflicting_days INTEGER NOT NULL
        CHECK (conflicting_days >= 0),

    confidence TEXT NOT NULL CHECK (
        confidence IN (
            'moderate',
            'low',
            'unknown',
            'recorded'
        )
    ),

    PRIMARY KEY (provider_id, department_id),

    CHECK (first_observed_date <= last_observed_date)
);

COMMENT ON TABLE provider_department_evidence IS
'Grain: one provider and observed department pair.
Provider-level classifications are deliberately denormalized.';

-- =====================================================
-- 6. VERSIONED DIAGNOSIS CODE MAPPING
-- =====================================================

CREATE TABLE diagnosis_code_map (
    raw_code TEXT PRIMARY KEY,

    canonical_code TEXT NOT NULL
        REFERENCES dim_diagnosis(icd10_code),

    mapping_reason TEXT NOT NULL,

    source_row_count BIGINT NOT NULL
        CHECK (source_row_count >= 0)
);

COMMENT ON TABLE diagnosis_code_map IS
'Grain: one raw diagnosis code mapping.
Reference mappings are loaded from a version-controlled seed.';

-- =====================================================
-- 7. DATA QUALITY EXCEPTIONS
-- =====================================================

CREATE TABLE data_quality_exception (
    source_table TEXT NOT NULL,
    source_record_id INTEGER NOT NULL,
    exception_code TEXT NOT NULL,

    disposition TEXT NOT NULL CHECK (
        disposition IN (
            'retained',
            'collapsed',
            'excluded'
        )
    ),

    details JSONB,

    PRIMARY KEY (
        source_table,
        source_record_id,
        exception_code
    )
);

COMMENT ON TABLE data_quality_exception IS
'Grain: one quality issue for one source record.
Rebuildable; no manual resolution supported.';

COMMIT;
