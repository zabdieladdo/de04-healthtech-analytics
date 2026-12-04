
BEGIN;

SET LOCAL search_path TO reporting, clinical, public;

-- ============================================================
-- 005.1 FACT ENCOUNTER
-- Grain: exactly one source encounter.
-- ============================================================

CREATE TABLE reporting.fact_encounter (
    encounter_id INTEGER PRIMARY KEY,

    patient_id INTEGER,
    patient_matched BOOLEAN NOT NULL,

    provider_id INTEGER,
    provider_version_id BIGINT,

    source_specialty_id INTEGER,
    specialty_id INTEGER
        REFERENCES reporting.dim_specialty(specialty_id),

    source_department_id INTEGER,
    department_id INTEGER
        REFERENCES reporting.dim_department(department_id),

    encounter_specialty_status TEXT NOT NULL
        CHECK (
            encounter_specialty_status IN (
                'recorded',
                'missing',
                'unmapped'
            )
        ),

    specialty_comparison TEXT NOT NULL
        CHECK (
            specialty_comparison IN (
                'agrees',
                'differs',
                'unavailable'
            )
        ),

    encounter_department_status TEXT NOT NULL
        CHECK (
            encounter_department_status IN (
                'recorded',
                'missing',
                'unmapped'
            )
        ),

    visit_type TEXT,
    admission_date DATE,
    discharge_date DATE,
    admission_source TEXT,
    discharge_disposition TEXT,

    CONSTRAINT ck_encounter_patient_match
        CHECK (
            NOT patient_matched
            OR patient_id IS NOT NULL
        ),

    CONSTRAINT ck_encounter_provider_version
        CHECK (
            provider_version_id IS NULL
            OR provider_id IS NOT NULL
        ),

    CONSTRAINT fk_encounter_provider_version
        FOREIGN KEY (provider_id, provider_version_id)
        REFERENCES reporting.dim_provider (
            provider_id,
            provider_version_id
        ),

    CONSTRAINT ck_encounter_specialty_resolution
        CHECK (
            (
                encounter_specialty_status = 'recorded'
                AND source_specialty_id IS NOT NULL
                AND specialty_id IS NOT NULL
                AND specialty_id = source_specialty_id
            )
            OR
            (
                encounter_specialty_status = 'missing'
                AND source_specialty_id IS NULL
                AND specialty_id IS NULL
            )
            OR
            (
                encounter_specialty_status = 'unmapped'
                AND source_specialty_id IS NOT NULL
                AND specialty_id IS NULL
            )
        ),

    CONSTRAINT ck_encounter_department_resolution
        CHECK (
            (
                encounter_department_status = 'recorded'
                AND source_department_id IS NOT NULL
                AND department_id IS NOT NULL
                AND department_id = source_department_id
            )
            OR
            (
                encounter_department_status = 'missing'
                AND source_department_id IS NULL
                AND department_id IS NULL
            )
            OR
            (
                encounter_department_status = 'unmapped'
                AND source_department_id IS NOT NULL
                AND department_id IS NULL
            )
        )
);

COMMENT ON TABLE reporting.fact_encounter IS
'Grain: one source encounter. Raw identifiers are preserved separately from resolved reporting references.';

CREATE INDEX ix_fact_encounter_patient
    ON reporting.fact_encounter(patient_id);

CREATE INDEX ix_fact_encounter_provider_version
    ON reporting.fact_encounter(provider_version_id);

CREATE INDEX ix_fact_encounter_specialty_date
    ON reporting.fact_encounter(specialty_id, admission_date);

CREATE INDEX ix_fact_encounter_department_date
    ON reporting.fact_encounter(department_id, admission_date);

CREATE INDEX ix_fact_encounter_admission_date
    ON reporting.fact_encounter(admission_date);


-- ============================================================
-- 005.2 FACT BILLING
-- Grain: exactly one source billing record.
-- ============================================================

CREATE TABLE reporting.fact_billing (
    billing_id INTEGER PRIMARY KEY,

    source_encounter_id INTEGER,

    encounter_id INTEGER
        REFERENCES reporting.fact_encounter(encounter_id),

    charge_amount NUMERIC(12,2) NOT NULL,
    paid_amount NUMERIC(12,2) NOT NULL,

    payer_type TEXT,
    billed_at DATE NOT NULL,
    payment_status TEXT,

    is_duplicate_candidate BOOLEAN NOT NULL,

    CONSTRAINT ck_billing_encounter_resolution
        CHECK (
            encounter_id IS NULL
            OR encounter_id IS NOT DISTINCT FROM
               source_encounter_id
        )
);

COMMENT ON TABLE reporting.fact_billing IS
'Grain: one source billing record. Orphan records and duplicate candidates are retained.';

CREATE INDEX ix_fact_billing_encounter
    ON reporting.fact_billing(encounter_id);

CREATE INDEX ix_fact_billing_date
    ON reporting.fact_billing(billed_at);

CREATE INDEX ix_fact_billing_date_encounter
    ON reporting.fact_billing(billed_at, encounter_id);


-- ============================================================
-- 005.3 BRIDGE ENCOUNTER DIAGNOSIS
-- Grain: one encounter and canonical diagnosis pair.
-- ============================================================

CREATE TABLE reporting.bridge_encounter_diagnosis (
    encounter_id INTEGER NOT NULL
        REFERENCES reporting.fact_encounter(encounter_id),

    icd10_code TEXT NOT NULL
        REFERENCES reporting.dim_diagnosis(icd10_code),

    is_primary BOOLEAN NOT NULL,

    source_row_count BIGINT NOT NULL
        CHECK (source_row_count > 0),

    CONSTRAINT pk_bridge_encounter_diagnosis
        PRIMARY KEY (encounter_id, icd10_code)
);

COMMENT ON TABLE reporting.bridge_encounter_diagnosis IS
'Grain: one encounter and canonical diagnosis pair. Repeated mapped pairs are aggregated.';

CREATE INDEX ix_bridge_diagnosis_code
    ON reporting.bridge_encounter_diagnosis(icd10_code);


-- ============================================================
-- 005.4 BRIDGE ENCOUNTER PROCEDURE
-- Grain: one encounter and procedure code pair.
-- ============================================================

CREATE TABLE reporting.bridge_encounter_procedure (
    encounter_id INTEGER NOT NULL
        REFERENCES reporting.fact_encounter(encounter_id),

    cpt_code TEXT NOT NULL
        REFERENCES reporting.dim_procedure(cpt_code),

    source_row_count BIGINT NOT NULL
        CHECK (source_row_count > 0),

    CONSTRAINT pk_bridge_encounter_procedure
        PRIMARY KEY (encounter_id, cpt_code)
);

COMMENT ON TABLE reporting.bridge_encounter_procedure IS
'Grain: one encounter and procedure code pair. Repeated procedure pairs are aggregated.';

CREATE INDEX ix_bridge_procedure_code
    ON reporting.bridge_encounter_procedure(cpt_code);


-- ============================================================
-- 005.5 ACCEPTANCE PRECONDITIONS
-- ============================================================

DO $$
BEGIN
    IF (
        SELECT COUNT(*) FROM reporting.dim_specialty
    ) <> 12 THEN
        RAISE EXCEPTION
            'Specialty dimension acceptance failed';
    END IF;

    IF (
        SELECT COUNT(*) FROM reporting.dim_department
    ) <> 33 THEN
        RAISE EXCEPTION
            'Department dimension acceptance failed';
    END IF;

    IF (
        SELECT COUNT(*) FROM reporting.dim_diagnosis
    ) <> 20 THEN
        RAISE EXCEPTION
            'Diagnosis dimension acceptance failed';
    END IF;

    IF (
        SELECT COUNT(*) FROM reporting.dim_procedure
    ) <> 15 THEN
        RAISE EXCEPTION
            'Procedure dimension acceptance failed';
    END IF;

    IF EXISTS (
        SELECT 1
        FROM reporting.fact_encounter
    ) OR EXISTS (
        SELECT 1
        FROM reporting.fact_billing
    ) OR EXISTS (
        SELECT 1
        FROM reporting.bridge_encounter_diagnosis
    ) OR EXISTS (
        SELECT 1
        FROM reporting.bridge_encounter_procedure
    ) THEN
        RAISE EXCEPTION
            'New fact or bridge tables unexpectedly contain data';
    END IF;
END;
$$;

COMMIT;
