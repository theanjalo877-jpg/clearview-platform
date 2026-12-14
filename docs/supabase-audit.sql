-- Read-only. Run in Supabase SQL Editor. Replace REPLACE_WITH_LOGIN with the
-- actual database role (for postgres.projectref on a pooler, usually postgres).
-- SQL Editor current_user alone does not establish the app's identity.
WITH expected(name) AS (VALUES ('cv_users'), ('cv_workspaces'), ('cv_memberships'),
  ('cv_upload_batches'), ('cv_snapshots'), ('cv_scenario_runs'), ('cv_audit_log'), ('cv_mfa'))
SELECT e.name, c.oid IS NOT NULL AS present, c.relrowsecurity AS rls,
       c.relforcerowsecurity AS forced, pg_get_userbyid(c.relowner) AS owner
FROM expected e LEFT JOIN pg_class c ON c.relnamespace = 'public'::regnamespace
  AND c.relname = e.name AND c.relkind = 'r' ORDER BY 1;

-- Normally no policies for these server-only tables. Investigate any permissive policy.
SELECT tablename, policyname, permissive, roles, cmd, qual, with_check
FROM pg_policies WHERE schemaname='public' AND left(tablename,3)='cv_' ORDER BY 1,2;

-- Expect eight primary keys (cv_mfa included), unique email and unique (workspace_id,user_id).
SELECT t.relname, c.conname, c.convalidated, pg_get_constraintdef(c.oid) AS definition
FROM pg_constraint c JOIN pg_class t ON t.oid=c.conrelid
WHERE t.relnamespace='public'::regnamespace AND left(t.relname,3)='cv_' ORDER BY 1,2;

-- Check index validity and column order.
SELECT t.relname, i.indisvalid, i.indisready, pg_get_indexdef(i.indexrelid) AS definition
FROM pg_index i JOIN pg_class t ON t.oid=i.indrelid
WHERE t.relnamespace='public'::regnamespace AND left(t.relname,3)='cv_' ORDER BY 1,4;

-- Effective privileges including inherited grants. RLS can still restrict rows.
SELECT r.rolname, r.rolsuper, r.rolbypassrls, t.relname, r.oid=t.relowner AS owns,
       has_schema_privilege(r.oid,'public','USAGE') AS schema_usage,
       array_agg(p ORDER BY p) FILTER (WHERE has_table_privilege(r.oid,t.oid,p)) AS grants
FROM pg_roles r CROSS JOIN pg_class t
CROSS JOIN unnest(ARRAY['SELECT','INSERT','UPDATE','DELETE','TRUNCATE','REFERENCES','TRIGGER']) AS perm(p)
WHERE r.rolname IN ('anon','authenticated','service_role','REPLACE_WITH_LOGIN')
  AND t.relnamespace='public'::regnamespace AND t.relkind='r' AND left(t.relname,3)='cv_'
GROUP BY r.oid,r.rolname,r.rolsuper,r.rolbypassrls,t.relname,t.relowner ORDER BY 1,4;

SELECT r.rolname, s.relname, has_sequence_privilege(r.oid,s.oid,'USAGE') AS can_use,
       has_sequence_privilege(r.oid,s.oid,'UPDATE') AS can_reset
FROM pg_roles r CROSS JOIN pg_class s
WHERE s.relnamespace='public'::regnamespace AND s.relkind='S' AND left(s.relname,3)='cv_'
  AND r.rolname IN ('anon','authenticated','service_role','REPLACE_WITH_LOGIN') ORDER BY 1,2;

-- Backups bucket: expect one row, public = false (created by the app on the first cloud backup).
SELECT id, name, public FROM storage.buckets WHERE id = 'clearview-backups';
