-- T3.4: fail the entire refresh if the provider history violates its contract.
DO $$
DECLARE
    source_providers BIGINT;
    evidence_providers BIGINT;
    invalid_intervals BIGINT;
    overlapping_versions BIGINT;
    invalid_departments BIGINT;
    unsupported_versions BIGINT;
    pre_hire_versions BIGINT;
    invalid_provenance BIGINT;
BEGIN
    SELECT COUNT(*) INTO source_providers FROM clinical.providers;
    SELECT COUNT(DISTINCT provider_id)
      INTO evidence_providers
      FROM reporting.provider_department_evidence;

    SELECT COUNT(*) INTO invalid_intervals
    FROM reporting.dim_provider
    WHERE valid_to IS NULL OR valid_to <= valid_from;

    SELECT COUNT(*) INTO overlapping_versions
    FROM reporting.dim_provider a
    JOIN reporting.dim_provider b
      ON a.provider_id = b.provider_id
     AND a.provider_version_id < b.provider_version_id
     AND daterange(a.valid_from, a.valid_to, '[)')
         && daterange(b.valid_from, b.valid_to, '[)');

    SELECT COUNT(*) INTO invalid_departments
    FROM reporting.dim_provider v
    LEFT JOIN reporting.dim_department d ON d.department_id = v.department_id
    WHERE d.department_id IS NULL;

    SELECT COUNT(*) INTO unsupported_versions
    FROM reporting.dim_provider v
    LEFT JOIN reporting.provider_department_evidence e
      ON e.provider_id = v.provider_id
     AND e.department_id = v.department_id
    WHERE e.provider_id IS NULL
       OR v.valid_from < e.first_observed_date
       OR v.valid_to > e.last_observed_date + 1
       OR e.conflicting_days <> 0
       OR e.evidence_pattern NOT IN ('single_department', 'single_transition');

    SELECT COUNT(*) INTO pre_hire_versions
    FROM reporting.dim_provider v
    JOIN clinical.providers p ON p.provider_id = v.provider_id
    WHERE p.hired_at IS NULL OR v.valid_from < p.hired_at;

    SELECT COUNT(*) INTO invalid_provenance
    FROM reporting.dim_provider
    WHERE provenance <> 'inferred_between_observations'
       OR specialty_id IS NOT NULL;

    IF source_providers <> 318 THEN
        RAISE EXCEPTION 'Expected 318 providers, found %', source_providers;
    END IF;
    IF evidence_providers <> 318 THEN
        RAISE EXCEPTION 'Expected evidence for 318 providers, found %', evidence_providers;
    END IF;
    IF invalid_intervals + overlapping_versions + invalid_departments
       + unsupported_versions + pre_hire_versions + invalid_provenance > 0 THEN
        RAISE EXCEPTION
          'Provider history reconciliation failed: invalid_intervals=%, overlaps=%, invalid_departments=%, unsupported=%, pre_hire=%, provenance=%',
          invalid_intervals, overlapping_versions, invalid_departments,
          unsupported_versions, pre_hire_versions, invalid_provenance;
    END IF;

    RAISE NOTICE 'Provider history reconciled: providers %, evidence providers %, versions %',
        source_providers, evidence_providers,
        (SELECT COUNT(*) FROM reporting.dim_provider);
END $$;
