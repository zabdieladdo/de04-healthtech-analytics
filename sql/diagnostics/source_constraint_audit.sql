\set ON_ERROR_STOP on
\pset pager off
\timing on

BEGIN READ ONLY;

\echo === 1. DECLARED TABLE CONSTRAINTS ===

SELECT
    n.nspname AS schema_name,
    r.relname AS table_name,
    c.conname AS constraint_name,
    CASE c.contype
        WHEN 'p' THEN 'PRIMARY KEY'
        WHEN 'f' THEN 'FOREIGN KEY'
        WHEN 'u' THEN 'UNIQUE'
        WHEN 'c' THEN 'CHECK'
        WHEN 'x' THEN 'EXCLUSION'
        ELSE c.contype::text
    END AS constraint_type,
    pg_get_constraintdef(c.oid) AS definition,
    c.convalidated AS validated
FROM pg_constraint c
JOIN pg_class r ON r.oid = c.conrelid
JOIN pg_namespace n ON n.oid = r.relnamespace
WHERE n.nspname = 'clinical'
ORDER BY r.relname, c.contype, c.conname;

\echo === 2. CONSTRAINT COUNTS BY TABLE ===

SELECT
    t.table_name,
    COUNT(c.constraint_name) FILTER (
        WHERE c.constraint_type = 'PRIMARY KEY'
    ) AS primary_keys,
    COUNT(c.constraint_name) FILTER (
        WHERE c.constraint_type = 'FOREIGN KEY'
    ) AS foreign_keys,
    COUNT(c.constraint_name) FILTER (
        WHERE c.constraint_type = 'UNIQUE'
    ) AS unique_constraints,
    COUNT(c.constraint_name) FILTER (
        WHERE c.constraint_type = 'CHECK'
    ) AS information_schema_checks
FROM information_schema.tables t
LEFT JOIN information_schema.table_constraints c
    ON c.table_schema = t.table_schema
   AND c.table_name = t.table_name
WHERE t.table_schema = 'clinical'
  AND t.table_type = 'BASE TABLE'
GROUP BY t.table_name
ORDER BY t.table_name;

\echo === 3. COLUMN NULLABILITY ===

SELECT
    table_name,
    COUNT(*) AS total_columns,
    COUNT(*) FILTER (
        WHERE is_nullable = 'NO'
    ) AS not_nullable,
    COUNT(*) FILTER (
        WHERE is_nullable = 'YES'
    ) AS nullable
FROM information_schema.columns
WHERE table_schema = 'clinical'
GROUP BY table_name
ORDER BY table_name;

\echo === 4. ALL INDEXES AND UNIQUENESS ===

SELECT
    t.relname AS table_name,
    i.relname AS index_name,
    x.indisprimary AS primary_index,
    x.indisunique AS unique_index,
    x.indisvalid AS valid_index,
    pg_get_indexdef(i.oid) AS definition
FROM pg_index x
JOIN pg_class t ON t.oid = x.indrelid
JOIN pg_class i ON i.oid = x.indexrelid
JOIN pg_namespace n ON n.oid = t.relnamespace
WHERE n.nspname = 'clinical'
ORDER BY t.relname, i.relname;

\echo === 5. BILLING BUSINESS-KEY CANDIDATES ===

SELECT
    column_name,
    data_type,
    is_nullable
FROM information_schema.columns
WHERE table_schema = 'clinical'
  AND table_name = 'billing'
ORDER BY ordinal_position;

COMMIT;
