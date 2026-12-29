#!/usr/bin/env python3
"""Amazon Aurora DSQL: The Definitive Guide, by Wendy L. Wise

Comprehensive test of DSQL schema and permission features vs PostgreSQL.
Run periodically to detect when new permission features are added.
"""
import argparse
import time
from dsql_helper import connect


def test_sql(cur, conn, sql, schema="ch4_perms"):
    """Execute SQL and return (success, message)."""
    try:
        cur.execute(sql)
        return True, "accepted"
    except Exception as e:
        conn.rollback()
        cur.execute(f"SET search_path TO {schema};")
        msg = e.diag.message_primary if hasattr(e, 'diag') and e.diag else str(e)
        return False, msg


def run_tests(cur, conn, tests, expected_pass):
    """Run a list of tests and report results."""
    passed = 0
    failed = 0
    for name, sql in tests:
        success, msg = test_sql(cur, conn, sql)
        if expected_pass:
            if success:
                passed += 1
                print(f"  ✓ PASS       {name}")
            else:
                failed += 1
                print(f"  ✗ FAIL       {name}")
                print(f"               -> {msg[:80]}")
        else:
            if not success:
                passed += 1
                print(f"  ✓ REJECTED   {name:<45} -> {str(msg)[:70]}")
            else:
                failed += 1
                print(f"  ! ACCEPTED   {name}")
                print(f"               -> Feature may have been added!")
    return passed, failed


def main():
    parser = argparse.ArgumentParser(description="Test DSQL schema and permissions")
    parser.add_argument("--cluster-id", required=True)
    parser.add_argument("--region", default="us-east-1")
    args = parser.parse_args()

    conn = connect(args.cluster_id, args.region)
    conn.autocommit = True
    cur = conn.cursor()

    # Print version info for tracking compatibility over time
    cur.execute("SELECT version();")
    print(f"DSQL Version: {cur.fetchone()['version']}")
    print(f"Test baseline: PostgreSQL 16")
    print()

    # Setup - clean slate
    cur.execute("DROP SCHEMA IF EXISTS ch4_perms CASCADE;")
    cur.execute("DROP SCHEMA IF EXISTS ch4_perms_extra CASCADE;")
    cur.execute("DROP SCHEMA IF EXISTS ch4_auth_schema CASCADE;")
    cur.execute("DROP SCHEMA IF EXISTS ch4_nested CASCADE;")
    for role in ['ch4_test_role', 'ch4_test_user', 'ch4_group', 'ch4_grantee', 'ch4_rolecreator', 'ch4_schema_owner']:
        try:
            cur.execute(f"DROP ROLE IF EXISTS {role};")
        except Exception:
            conn.rollback()

    cur.execute("CREATE SCHEMA ch4_perms;")
    cur.execute("SET search_path TO ch4_perms;")

    # Create objects needed for permission tests
    cur.execute("""CREATE TABLE ch4_perms.users (
        id uuid DEFAULT gen_random_uuid() PRIMARY KEY,
        name varchar(255) NOT NULL,
        email varchar(255) UNIQUE NOT NULL,
        created_at timestamptz DEFAULT now()
    );""")
    cur.execute("""CREATE TABLE ch4_perms.orders (
        id uuid DEFAULT gen_random_uuid() PRIMARY KEY,
        user_id uuid,
        total numeric(10,2)
    );""")
    cur.execute("CREATE SEQUENCE ch4_perms.order_seq CACHE 1;")
    cur.execute("""CREATE FUNCTION ch4_perms.user_count()
        RETURNS bigint LANGUAGE SQL AS $$ SELECT count(*) FROM ch4_perms.users; $$;""")
    cur.execute("""CREATE VIEW ch4_perms.user_emails AS
        SELECT id, email FROM ch4_perms.users;""")
    cur.execute("""CREATE DOMAIN ch4_perms.email_type AS varchar(255)
        CHECK (VALUE ~ '^.+@.+$');""")

    total_pass = 0
    total_fail = 0

    # =========================================================================
    print("=" * 60)
    print("SCHEMA OPERATIONS — SUPPORTED (expected to succeed)")
    print("=" * 60)
    # =========================================================================

    supported_schema = [
        ("CREATE SCHEMA", """
            CREATE SCHEMA ch4_perms_extra;"""),
        ("CREATE TABLE in schema", """
            CREATE TABLE ch4_perms_extra.items (id uuid PRIMARY KEY, val text);"""),
        ("SET search_path", """
            SET search_path TO ch4_perms;"""),
        ("ALTER SCHEMA RENAME", """
            ALTER SCHEMA ch4_perms_extra RENAME TO ch4_perms_renamed;"""),
        ("ALTER SCHEMA OWNER TO", """
            ALTER SCHEMA ch4_perms_renamed OWNER TO CURRENT_USER;"""),
        ("DROP SCHEMA CASCADE", """
            DROP SCHEMA ch4_perms_renamed CASCADE;"""),
        # PostgreSQL requires the creator to be a member of the owning role
        ("CREATE SCHEMA AUTHORIZATION (setup: role)", """
            CREATE ROLE ch4_schema_owner;"""),
        ("CREATE SCHEMA AUTHORIZATION (setup: membership)", """
            GRANT ch4_schema_owner TO CURRENT_USER;"""),
        ("CREATE SCHEMA AUTHORIZATION", """
            CREATE SCHEMA ch4_auth_schema AUTHORIZATION ch4_schema_owner;"""),
        ("CREATE SCHEMA AUTHORIZATION (cleanup)", """
            DROP SCHEMA ch4_auth_schema;"""),
        ("CREATE SCHEMA with nested CREATE SEQUENCE and GRANT", """
            CREATE SCHEMA ch4_nested
                CREATE SEQUENCE nested_seq CACHE 1
                GRANT USAGE ON SCHEMA ch4_nested TO ch4_schema_owner;"""),
        ("CREATE SCHEMA nested (cleanup)", """
            DROP SCHEMA ch4_nested CASCADE;"""),
    ]

    p, f = run_tests(cur, conn, supported_schema, expected_pass=True)
    total_pass += p
    total_fail += f

    # =========================================================================
    print()
    print("=" * 60)
    print("ROLE CREATION — SUPPORTED (expected to succeed)")
    print("=" * 60)
    # =========================================================================

    supported_role_create = [
        ("CREATE ROLE", """
            CREATE ROLE ch4_test_role;"""),
        ("CREATE ROLE WITH LOGIN", """
            CREATE ROLE ch4_test_user WITH LOGIN;"""),
        ("CREATE GROUP (deprecated syntax)", """
            CREATE GROUP ch4_group;"""),
        ("CREATE ROLE for grant option test", """
            CREATE ROLE ch4_grantee;"""),
        ("ALTER ROLE RENAME", """
            ALTER ROLE ch4_group RENAME TO ch4_group_renamed;"""),
        ("ALTER ROLE RENAME (back)", """
            ALTER ROLE ch4_group_renamed RENAME TO ch4_group;"""),
        ("CREATE ROLE WITH CREATEROLE", """
            CREATE ROLE ch4_rolecreator WITH CREATEROLE;"""),
        ("ALTER ROLE SET (config)", """
            ALTER ROLE ch4_test_role SET search_path TO ch4_perms;"""),
    ]

    p, f = run_tests(cur, conn, supported_role_create, expected_pass=True)
    total_pass += p
    total_fail += f

    # =========================================================================
    print()
    print("=" * 60)
    print("GRANT/REVOKE ON SCHEMAS — SUPPORTED (expected to succeed)")
    print("=" * 60)
    # =========================================================================

    supported_schema_grants = [
        ("GRANT USAGE ON SCHEMA", """
            GRANT USAGE ON SCHEMA ch4_perms TO ch4_test_role;"""),
        ("GRANT CREATE ON SCHEMA", """
            GRANT CREATE ON SCHEMA ch4_perms TO ch4_test_role;"""),
        ("GRANT ALL ON SCHEMA", """
            GRANT ALL ON SCHEMA ch4_perms TO ch4_test_role;"""),
        ("REVOKE CREATE ON SCHEMA", """
            REVOKE CREATE ON SCHEMA ch4_perms FROM ch4_test_role;"""),
        ("REVOKE ALL ON SCHEMA", """
            REVOKE ALL ON SCHEMA ch4_perms FROM ch4_test_role;"""),
    ]

    p, f = run_tests(cur, conn, supported_schema_grants, expected_pass=True)
    total_pass += p
    total_fail += f

    # =========================================================================
    print()
    print("=" * 60)
    print("GRANT/REVOKE ON TABLES — SUPPORTED (expected to succeed)")
    print("=" * 60)
    # =========================================================================

    supported_table_grants = [
        ("GRANT SELECT ON TABLE", """
            GRANT SELECT ON ch4_perms.users TO ch4_test_role;"""),
        ("GRANT INSERT ON TABLE", """
            GRANT INSERT ON ch4_perms.users TO ch4_test_role;"""),
        ("GRANT UPDATE ON TABLE", """
            GRANT UPDATE ON ch4_perms.users TO ch4_test_role;"""),
        ("GRANT DELETE ON TABLE", """
            GRANT DELETE ON ch4_perms.users TO ch4_test_role;"""),
        ("GRANT TRIGGER ON TABLE", """
            GRANT TRIGGER ON ch4_perms.users TO ch4_test_role;"""),
        ("GRANT ALL ON TABLE", """
            GRANT ALL ON ch4_perms.users TO ch4_test_role;"""),
        ("GRANT ON ALL TABLES IN SCHEMA", """
            GRANT SELECT ON ALL TABLES IN SCHEMA ch4_perms TO ch4_test_role;"""),
        ("REVOKE SELECT ON TABLE", """
            REVOKE SELECT ON ch4_perms.users FROM ch4_test_role;"""),
        ("REVOKE ALL ON TABLE", """
            REVOKE ALL ON ch4_perms.users FROM ch4_test_role;"""),
        ("REVOKE ALL ON ALL TABLES", """
            REVOKE ALL ON ALL TABLES IN SCHEMA ch4_perms FROM ch4_test_role;"""),
    ]

    p, f = run_tests(cur, conn, supported_table_grants, expected_pass=True)
    total_pass += p
    total_fail += f

    # =========================================================================
    print()
    print("=" * 60)
    print("GRANT/REVOKE ON OTHER OBJECTS — SUPPORTED (expected to succeed)")
    print("=" * 60)
    # =========================================================================

    supported_other_grants = [
        ("GRANT USAGE ON SEQUENCE", """
            GRANT USAGE ON SEQUENCE ch4_perms.order_seq TO ch4_test_role;"""),
        ("GRANT SELECT ON SEQUENCE", """
            GRANT SELECT ON SEQUENCE ch4_perms.order_seq TO ch4_test_role;"""),
        ("GRANT ALL ON SEQUENCE", """
            GRANT ALL ON SEQUENCE ch4_perms.order_seq TO ch4_test_role;"""),
        ("GRANT ON ALL SEQUENCES IN SCHEMA", """
            GRANT USAGE ON ALL SEQUENCES IN SCHEMA ch4_perms TO ch4_test_role;"""),
        ("REVOKE ALL ON SEQUENCE", """
            REVOKE ALL ON SEQUENCE ch4_perms.order_seq FROM ch4_test_role;"""),
        ("REVOKE ON ALL SEQUENCES IN SCHEMA", """
            REVOKE ALL ON ALL SEQUENCES IN SCHEMA ch4_perms FROM ch4_test_role;"""),
        ("GRANT EXECUTE ON FUNCTION", """
            GRANT EXECUTE ON FUNCTION ch4_perms.user_count() TO ch4_test_role;"""),
        # Accepted, even though DSQL has no TRUNCATE statement
        ("GRANT TRUNCATE ON TABLE", """
            GRANT TRUNCATE ON ch4_perms.users TO ch4_test_role;"""),
        ("GRANT REFERENCES ON TABLE", """
            GRANT REFERENCES ON ch4_perms.users TO ch4_test_role;"""),
        ("GRANT USAGE ON TYPE", """
            GRANT USAGE ON TYPE ch4_perms.email_type TO ch4_test_role;"""),
        ("GRANT EXECUTE ON ROUTINE", """
            GRANT EXECUTE ON ROUTINE ch4_perms.user_count() TO ch4_test_role;"""),
        ("GRANT ON ALL FUNCTIONS IN SCHEMA", """
            GRANT EXECUTE ON ALL FUNCTIONS IN SCHEMA ch4_perms TO ch4_test_role;"""),
        ("REVOKE EXECUTE ON FUNCTION", """
            REVOKE EXECUTE ON FUNCTION ch4_perms.user_count() FROM ch4_test_role;"""),
        ("REVOKE ON ALL FUNCTIONS IN SCHEMA", """
            REVOKE EXECUTE ON ALL FUNCTIONS IN SCHEMA ch4_perms FROM ch4_test_role;"""),
        ("GRANT SELECT ON VIEW", """
            GRANT SELECT ON ch4_perms.user_emails TO ch4_test_role;"""),
        ("REVOKE SELECT ON VIEW", """
            REVOKE SELECT ON ch4_perms.user_emails FROM ch4_test_role;"""),
        ("GRANT role TO role", """
            GRANT ch4_test_role TO ch4_test_user;"""),
        ("REVOKE role FROM role", """
            REVOKE ch4_test_role FROM ch4_test_user;"""),
        ("GRANT USAGE ON DOMAIN", """
            GRANT USAGE ON DOMAIN ch4_perms.email_type TO ch4_test_role;"""),
    ]

    p, f = run_tests(cur, conn, supported_other_grants, expected_pass=True)
    total_pass += p
    total_fail += f

    # =========================================================================
    print()
    print("=" * 60)
    print("DEFAULT PRIVILEGES — SUPPORTED (expected to succeed)")
    print("=" * 60)
    # =========================================================================

    supported_default_privs = [
        ("ALTER DEFAULT PRIVILEGES (tables)", """
            ALTER DEFAULT PRIVILEGES IN SCHEMA ch4_perms
            GRANT SELECT ON TABLES TO ch4_test_role;"""),
        ("ALTER DEFAULT PRIVILEGES (sequences)", """
            ALTER DEFAULT PRIVILEGES IN SCHEMA ch4_perms
            GRANT USAGE ON SEQUENCES TO ch4_test_role;"""),
        ("ALTER DEFAULT PRIVILEGES (functions)", """
            ALTER DEFAULT PRIVILEGES IN SCHEMA ch4_perms
            GRANT EXECUTE ON FUNCTIONS TO ch4_test_role;"""),
        ("ALTER DEFAULT PRIVILEGES (types)", """
            ALTER DEFAULT PRIVILEGES IN SCHEMA ch4_perms
            GRANT USAGE ON TYPES TO ch4_test_role;"""),
        ("REVOKE DEFAULT PRIVILEGES (tables)", """
            ALTER DEFAULT PRIVILEGES IN SCHEMA ch4_perms
            REVOKE SELECT ON TABLES FROM ch4_test_role;"""),
    ]

    p, f = run_tests(cur, conn, supported_default_privs, expected_pass=True)
    total_pass += p
    total_fail += f

    # =========================================================================
    print()
    print("=" * 60)
    print("ADVANCED GRANT OPTIONS — SUPPORTED (expected to succeed)")
    print("=" * 60)
    # =========================================================================

    supported_advanced = [
        ("GRANT WITH GRANT OPTION", """
            GRANT SELECT ON ch4_perms.users TO ch4_test_role WITH GRANT OPTION;"""),
        ("REVOKE GRANT OPTION FOR", """
            REVOKE GRANT OPTION FOR SELECT ON ch4_perms.users FROM ch4_test_role;"""),
        ("REVOKE with CASCADE", """
            GRANT SELECT ON ch4_perms.users TO ch4_test_role WITH GRANT OPTION;"""),
        ("REVOKE CASCADE (exec)", """
            REVOKE SELECT ON ch4_perms.users FROM ch4_test_role CASCADE;"""),
        ("Column-level GRANT", """
            GRANT SELECT (email) ON ch4_perms.users TO ch4_test_role;"""),
        ("Column-level REVOKE", """
            REVOKE SELECT (email) ON ch4_perms.users FROM ch4_test_role;"""),
        ("SECURITY DEFINER function", """
            CREATE FUNCTION ch4_perms.secure_fn()
            RETURNS bigint LANGUAGE SQL SECURITY DEFINER AS $$
                SELECT count(*) FROM ch4_perms.users;
            $$;"""),
    ]

    p, f = run_tests(cur, conn, supported_advanced, expected_pass=True)
    total_pass += p
    total_fail += f

    # =========================================================================
    print()
    print("=" * 60)
    print("PRIVILEGE INTROSPECTION — SUPPORTED (expected to succeed)")
    print("=" * 60)
    # =========================================================================

    # Re-grant for introspection tests
    cur.execute("GRANT SELECT ON ch4_perms.users TO ch4_test_role;")

    supported_introspection = [
        ("information_schema.tables", """
            SELECT table_name FROM information_schema.tables
            WHERE table_schema = 'ch4_perms';"""),
        ("information_schema.columns", """
            SELECT column_name, data_type FROM information_schema.columns
            WHERE table_schema = 'ch4_perms' AND table_name = 'users';"""),
        ("information_schema.schemata", """
            SELECT schema_name FROM information_schema.schemata
            WHERE schema_name = 'ch4_perms';"""),
        ("pg_catalog.pg_roles", """
            SELECT rolname FROM pg_catalog.pg_roles
            WHERE rolname = 'ch4_test_role';"""),
        ("has_table_privilege()", """
            SELECT has_table_privilege('ch4_test_role', 'ch4_perms.users', 'SELECT');"""),
        ("has_schema_privilege()", """
            SELECT has_schema_privilege('ch4_test_role', 'ch4_perms', 'USAGE');"""),
        ("has_sequence_privilege()", """
            SELECT has_sequence_privilege(CURRENT_USER, 'ch4_perms.order_seq', 'USAGE');"""),
        ("pg_has_role()", """
            SELECT pg_has_role(CURRENT_USER, 'ch4_test_role', 'MEMBER');"""),
        ("information_schema.table_privileges", """
            SELECT grantee, privilege_type FROM information_schema.table_privileges
            WHERE table_schema = 'ch4_perms' AND table_name = 'users';"""),
    ]

    p, f = run_tests(cur, conn, supported_introspection, expected_pass=True)
    total_pass += p
    total_fail += f

    # =========================================================================
    print()
    print("=" * 60)
    print("PERMISSION FEATURES — UNSUPPORTED (expected to fail)")
    print("=" * 60)
    # =========================================================================

    unsupported_perms = [
        ("ROW LEVEL SECURITY (CREATE POLICY)", """
            CREATE POLICY user_isolation ON ch4_perms.users
            USING (id = current_setting('app.user_id')::uuid);"""),
        ("ALTER TABLE ENABLE RLS", """
            ALTER TABLE ch4_perms.users ENABLE ROW LEVEL SECURITY;"""),
        ("ALTER TABLE FORCE RLS", """
            ALTER TABLE ch4_perms.users FORCE ROW LEVEL SECURITY;"""),
        ("CREATE ROLE WITH PASSWORD", """
            CREATE ROLE ch4_pw_role WITH PASSWORD 'secret123';"""),
        ("CREATE ROLE WITH SUPERUSER", """
            CREATE ROLE ch4_super WITH SUPERUSER;"""),
        ("CREATE ROLE WITH CREATEDB", """
            CREATE ROLE ch4_dbcreator WITH CREATEDB;"""),
        ("CREATE ROLE WITH REPLICATION", """
            CREATE ROLE ch4_repl WITH REPLICATION;"""),
        ("CREATE ROLE WITH BYPASSRLS", """
            CREATE ROLE ch4_bypass WITH BYPASSRLS;"""),
        ("SET ROLE", """
            SET ROLE ch4_test_role;"""),
        ("REASSIGN OWNED", """
            REASSIGN OWNED BY ch4_test_role TO CURRENT_USER;"""),
        ("CREATE DATABASE", """
            CREATE DATABASE ch4_testdb;"""),
        ("CREATE TABLESPACE", """
            CREATE TABLESPACE ch4_space LOCATION '/tmp/ch4';"""),
        ("GRANT ON DATABASE", """
            GRANT CONNECT ON DATABASE postgres TO ch4_test_role;"""),
        ("pg_read_all_data role", """
            GRANT pg_read_all_data TO ch4_test_role;"""),
        ("pg_write_all_data role", """
            GRANT pg_write_all_data TO ch4_test_role;"""),
    ]

    p, f = run_tests(cur, conn, unsupported_perms, expected_pass=False)
    total_pass += p
    total_fail += f

    # =========================================================================
    # SUMMARY
    # =========================================================================
    print()
    print("=" * 60)
    print("SUMMARY")
    print("=" * 60)
    total = total_pass + total_fail
    print(f"  Total tests:  {total}")
    print(f"  As expected:  {total_pass}")
    print(f"  Unexpected:   {total_fail}")

    if total_fail > 0:
        print(f"\n  ⚠️  {total_fail} CHANGE(S) DETECTED — review results above")
    else:
        print("\n  ✓ All features behaving as expected")

    # Cleanup
    print()
    try:
        cur.execute("ALTER DEFAULT PRIVILEGES IN SCHEMA ch4_perms REVOKE ALL ON TABLES FROM ch4_test_role;")
    except Exception:
        conn.rollback()
    try:
        cur.execute("ALTER DEFAULT PRIVILEGES IN SCHEMA ch4_perms REVOKE ALL ON SEQUENCES FROM ch4_test_role;")
    except Exception:
        conn.rollback()
    try:
        cur.execute("ALTER DEFAULT PRIVILEGES IN SCHEMA ch4_perms REVOKE ALL ON FUNCTIONS FROM ch4_test_role;")
    except Exception:
        conn.rollback()
    try:
        cur.execute("REVOKE ALL ON ALL TABLES IN SCHEMA ch4_perms FROM ch4_test_role;")
    except Exception:
        conn.rollback()
    try:
        cur.execute("REVOKE ALL ON ALL SEQUENCES IN SCHEMA ch4_perms FROM ch4_test_role;")
    except Exception:
        conn.rollback()
    try:
        cur.execute("REVOKE ALL ON SCHEMA ch4_perms FROM ch4_test_role;")
    except Exception:
        conn.rollback()

    for attempt in range(3):
        try:
            cur.execute("DROP SCHEMA IF EXISTS ch4_perms CASCADE;")
            break
        except Exception:
            conn.rollback()
            time.sleep(1)

    try:
        cur.execute("REVOKE ch4_schema_owner FROM CURRENT_USER;")
    except Exception:
        conn.rollback()
    for role in ['ch4_test_user', 'ch4_grantee', 'ch4_rolecreator', 'ch4_test_role', 'ch4_group', 'ch4_schema_owner']:
        try:
            cur.execute(f"DROP ROLE IF EXISTS {role};")
        except Exception:
            conn.rollback()

    print("Cleanup complete.")
    cur.close()
    conn.close()


if __name__ == "__main__":
    main()
