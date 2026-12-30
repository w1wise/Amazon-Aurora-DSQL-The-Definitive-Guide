-- Which IAM identities can become which database roles?
SELECT arn, pg_role_name, grantor_pg_role_name
FROM sys.iam_pg_role_mappings
ORDER BY pg_role_name, arn;

-- What can each role do to each table and view?
-- (information_schema hides grants that don't involve your own roles.)
SELECT pg_get_userbyid(a.grantee) AS grantee,
       n.nspname || '.' || c.relname AS object,
       string_agg(a.privilege_type, ', '
                  ORDER BY a.privilege_type) AS privileges
FROM pg_class c
JOIN pg_namespace n ON n.oid = c.relnamespace
CROSS JOIN LATERAL aclexplode(c.relacl) a
WHERE n.nspname IN ('payments', 'tenant_api')
GROUP BY a.grantee, n.nspname, c.relname
ORDER BY grantee, object;
