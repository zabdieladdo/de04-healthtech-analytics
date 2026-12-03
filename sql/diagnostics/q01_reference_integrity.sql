BEGIN READ ONLY;

-- Patient reference integrity
SELECT
    COUNT(DISTINCT e.patient_id) AS referenced_patient_ids,
    COUNT(DISTINCT p.patient_id) AS matched_patient_ids,
    COUNT(DISTINCT e.patient_id) FILTER (
        WHERE p.patient_id IS NULL
    ) AS orphan_patient_ids,
    COUNT(*) FILTER (
        WHERE p.patient_id IS NULL
    ) AS affected_encounters
FROM clinical.encounters e
LEFT JOIN clinical.patients p
    ON e.patient_id = p.patient_id;

-- Registered patients without encounters
SELECT COUNT(*) AS patients_without_encounters
FROM clinical.patients p
WHERE NOT EXISTS (
    SELECT 1
    FROM clinical.encounters e
    WHERE e.patient_id = p.patient_id
);

-- Specialty reference integrity
SELECT
    COUNT(*) FILTER (
        WHERE s.specialty_id IS NULL
    ) AS unmatched_specialties,
    COUNT(*) FILTER (
        WHERE p.provider_id IS NULL
    ) AS unmatched_providers,
    COUNT(*) FILTER (
        WHERE e.specialty_id <> p.specialty_id
    ) AS specialty_disagreements,
    COUNT(*) FILTER (
        WHERE e.specialty_id = p.specialty_id
    ) AS specialty_agreements
FROM clinical.encounters e
LEFT JOIN clinical.specialties s
    ON e.specialty_id = s.specialty_id
LEFT JOIN clinical.providers p
    ON e.provider_id = p.provider_id;

COMMIT;
