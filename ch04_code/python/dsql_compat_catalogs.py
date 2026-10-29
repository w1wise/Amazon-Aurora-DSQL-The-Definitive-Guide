#!/usr/bin/env python3
"""Amazon Aurora DSQL: The Definitive Guide, by Wendy L. Wise

Comprehensive test of DSQL system catalog and information_schema access.
Run periodically to detect when new catalog views become available.
Important for ORM/tool compatibility (SQLAlchemy, Django, Prisma, etc.)
"""
import argparse
import time
from dsql_helper import connect


def test_catalog(cur, conn, name, sql):
    """Query a catalog view and return (success, row_count or error)."""
    try:
        cur.execute(sql)
        rows = cur.fetchall()
        return True, len(rows)
    except Exception as e:
        conn.rollback()
        msg = e.diag.message_primary if hasattr(e, 'diag') and e.diag else str(e)
        return False, msg


def run_tests(cur, conn, tests, expected_pass):
    """Run catalog tests and report results."""
    passed = 0
    failed = 0
    for name, sql in tests:
        success, result = test_catalog(cur, conn, name, sql)
        if expected_pass:
            if success:
                passed += 1
                print(f"  ✓ PASS       {name:<45} ({result} rows)")
            else:
                failed += 1
                print(f"  ✗ FAIL       {name}")
                print(f"               -> {str(result)[:80]}")
        else:
            if not success:
                passed += 1
                print(f"  ✓ REJECTED   {name:<45} -> {str(result)[:70]}")
            else:
                failed += 1
                print(f"  ! ACCEPTED   {name:<45} ({result} rows)")
                print(f"               -> Feature may have been added!")
    return passed, failed


def main():
    parser = argparse.ArgumentParser(description="Test DSQL catalog access")
    parser.add_argument("--cluster-id", required=True)
    parser.add_argument("--region", default="us-east-1")
    args = parser.parse_args()

    conn = connect(args.cluster_id, args.region)
    conn.autocommit = True
    cur = conn.cursor()

    # Print version info
    cur.execute("SELECT version();")
    print(f"DSQL Version: {cur.fetchone()['version']}")
    print(f"Test baseline: PostgreSQL 16")
    print()

    # Setup test objects so catalogs have something to report
    cur.execute("DROP SCHEMA IF EXISTS ch4_cat CASCADE;")
    cur.execute("CREATE SCHEMA ch4_cat;")
    cur.execute("""CREATE TABLE ch4_cat.users (
        id uuid DEFAULT gen_random_uuid() PRIMARY KEY,
        email varchar(255) UNIQUE NOT NULL,
        name text,
        created_at timestamptz DEFAULT now()
    );""")
    cur.execute("CREATE INDEX ASYNC idx_cat_users_name ON ch4_cat.users (name);")
    cur.execute("""CREATE VIEW ch4_cat.user_emails AS SELECT id, email FROM ch4_cat.users;""")
    cur.execute("CREATE SEQUENCE ch4_cat.test_seq CACHE 1;")
    cur.execute("""CREATE FUNCTION ch4_cat.count_users()
        RETURNS bigint LANGUAGE SQL AS $$ SELECT count(*) FROM ch4_cat.users; $$;""")

    total_pass = 0
    total_fail = 0

    # =========================================================================
    print("=" * 60)
    print("pg_catalog CORE TABLES — SUPPORTED (expected to succeed)")
    print("=" * 60)
    # =========================================================================

    supported_pg_core = [
        # Schema/namespace
        ("pg_namespace", "SELECT nspname FROM pg_catalog.pg_namespace WHERE nspname = 'ch4_cat';"),
        # Tables and columns
        ("pg_class (tables)", "SELECT relname FROM pg_catalog.pg_class WHERE relnamespace = (SELECT oid FROM pg_namespace WHERE nspname = 'ch4_cat') AND relkind = 'r';"),
        ("pg_class (views)", "SELECT relname FROM pg_catalog.pg_class WHERE relnamespace = (SELECT oid FROM pg_namespace WHERE nspname = 'ch4_cat') AND relkind = 'v';"),
        ("pg_class (indexes)", "SELECT relname FROM pg_catalog.pg_class WHERE relnamespace = (SELECT oid FROM pg_namespace WHERE nspname = 'ch4_cat') AND relkind = 'i';"),
        ("pg_class (sequences)", "SELECT relname FROM pg_catalog.pg_class WHERE relnamespace = (SELECT oid FROM pg_namespace WHERE nspname = 'ch4_cat') AND relkind = 'S';"),
        ("pg_attribute", "SELECT attname, atttypid FROM pg_catalog.pg_attribute WHERE attrelid = (SELECT oid FROM pg_class WHERE relname = 'users' AND relnamespace = (SELECT oid FROM pg_namespace WHERE nspname = 'ch4_cat')) AND attnum > 0;"),
        ("pg_type", "SELECT typname FROM pg_catalog.pg_type WHERE typname = 'uuid';"),
        # Constraints
        ("pg_constraint (all)", "SELECT conname, contype FROM pg_catalog.pg_constraint WHERE connamespace = (SELECT oid FROM pg_namespace WHERE nspname = 'ch4_cat');"),
        # Indexes
        ("pg_index", "SELECT indexrelid FROM pg_catalog.pg_index LIMIT 5;"),
        ("pg_indexes (view)", "SELECT indexname FROM pg_indexes WHERE schemaname = 'ch4_cat';"),
        # Functions
        ("pg_proc", "SELECT proname FROM pg_catalog.pg_proc WHERE pronamespace = (SELECT oid FROM pg_namespace WHERE nspname = 'ch4_cat');"),
        ("pg_language", "SELECT lanname FROM pg_catalog.pg_language;"),
        # Roles
        ("pg_roles", "SELECT rolname FROM pg_catalog.pg_roles LIMIT 5;"),
        ("pg_auth_members", "SELECT * FROM pg_catalog.pg_auth_members LIMIT 5;"),
        # Convenience views
        ("pg_tables", "SELECT tablename FROM pg_tables WHERE schemaname = 'ch4_cat';"),
        ("pg_views", "SELECT viewname FROM pg_views WHERE schemaname = 'ch4_cat';"),
        # Settings
        ("pg_settings", "SELECT name, setting FROM pg_catalog.pg_settings LIMIT 5;"),
        # Sequences
        ("pg_sequences", "SELECT sequencename FROM pg_sequences WHERE schemaname = 'ch4_cat';"),
        # Dependencies and descriptions
        ("pg_depend", "SELECT * FROM pg_catalog.pg_depend LIMIT 5;"),
        ("pg_description", "SELECT * FROM pg_catalog.pg_description LIMIT 5;"),
        # Database/tablespace
        ("pg_database", "SELECT datname FROM pg_catalog.pg_database;"),
        ("pg_tablespace", "SELECT spcname FROM pg_catalog.pg_tablespace;"),
        # Access methods
        ("pg_am", "SELECT amname FROM pg_catalog.pg_am;"),
        # Collations
        ("pg_collation", "SELECT collname FROM pg_catalog.pg_collation LIMIT 5;"),
        # These return empty if features unused but are queryable
        ("pg_policy", "SELECT * FROM pg_catalog.pg_policy;"),
        ("pg_foreign_server", "SELECT * FROM pg_catalog.pg_foreign_server;"),
        ("pg_foreign_table", "SELECT * FROM pg_catalog.pg_foreign_table;"),
        ("pg_foreign_data_wrapper", "SELECT * FROM pg_catalog.pg_foreign_data_wrapper;"),
        ("pg_event_trigger", "SELECT * FROM pg_catalog.pg_event_trigger;"),
        ("pg_statistic_ext", "SELECT * FROM pg_catalog.pg_statistic_ext;"),
        ("pg_partitioned_table", "SELECT * FROM pg_catalog.pg_partitioned_table;"),
        ("pg_rules", "SELECT * FROM pg_rules LIMIT 5;"),
        ("pg_relation_size()", "SELECT pg_relation_size('ch4_cat.users');"),
    ]

    p, f = run_tests(cur, conn, supported_pg_core, expected_pass=True)
    total_pass += p
    total_fail += f

    # =========================================================================
    print()
    print("=" * 60)
    print("pg_catalog STATISTICS — SUPPORTED (expected to succeed)")
    print("=" * 60)
    # =========================================================================

    supported_pg_stats = [
        ("pg_stat_user_tables", "SELECT relname, n_live_tup FROM pg_stat_user_tables WHERE schemaname = 'ch4_cat';"),
        ("pg_stat_user_indexes", "SELECT relname, indexrelname FROM pg_stat_user_indexes WHERE schemaname = 'ch4_cat';"),
        ("pg_stat_activity", "SELECT pid, state, query FROM pg_stat_activity LIMIT 5;"),
        ("pg_stat_database", "SELECT datname FROM pg_stat_database LIMIT 5;"),
        ("pg_statio_user_tables", "SELECT relname FROM pg_statio_user_tables WHERE schemaname = 'ch4_cat';"),
        ("pg_stats", "SELECT tablename, attname FROM pg_stats WHERE schemaname = 'ch4_cat' LIMIT 5;"),
        ("pg_stat_replication", "SELECT * FROM pg_stat_replication;"),
        ("pg_stat_bgwriter", "SELECT * FROM pg_stat_bgwriter;"),
        ("pg_stat_wal", "SELECT * FROM pg_stat_wal;"),
        ("pg_stat_archiver", "SELECT * FROM pg_stat_archiver;"),
        ("pg_stat_io", "SELECT * FROM pg_stat_io;"),
        ("pg_statio_all_sequences", "SELECT * FROM pg_statio_all_sequences;"),
        ("pg_replication_slots", "SELECT * FROM pg_catalog.pg_replication_slots;"),
        ("pg_publication", "SELECT * FROM pg_catalog.pg_publication;"),
        ("pg_extension", "SELECT * FROM pg_catalog.pg_extension;"),
        ("pg_available_extensions", "SELECT * FROM pg_available_extensions;"),
        ("pg_trigger", "SELECT * FROM pg_catalog.pg_trigger;"),
        ("pg_locks", "SELECT * FROM pg_catalog.pg_locks;"),
        ("pg_prepared_xacts", "SELECT * FROM pg_catalog.pg_prepared_xacts;"),
        ("pg_cursors", "SELECT * FROM pg_catalog.pg_cursors;"),
        ("pg_prepared_statements", "SELECT * FROM pg_catalog.pg_prepared_statements;"),
    ]

    p, f = run_tests(cur, conn, supported_pg_stats, expected_pass=True)
    total_pass += p
    total_fail += f

    # =========================================================================
    print()
    print("=" * 60)
    print("information_schema — SUPPORTED (expected to succeed)")
    print("=" * 60)
    # =========================================================================

    supported_info_schema = [
        # Core tables
        ("information_schema.tables", "SELECT table_name FROM information_schema.tables WHERE table_schema = 'ch4_cat';"),
        ("information_schema.columns", "SELECT column_name, data_type FROM information_schema.columns WHERE table_schema = 'ch4_cat' AND table_name = 'users';"),
        ("information_schema.views", "SELECT table_name FROM information_schema.views WHERE table_schema = 'ch4_cat';"),
        ("information_schema.sequences", "SELECT sequence_name FROM information_schema.sequences WHERE sequence_schema = 'ch4_cat';"),
        ("information_schema.routines", "SELECT routine_name FROM information_schema.routines WHERE routine_schema = 'ch4_cat';"),
        # Constraints
        ("information_schema.table_constraints", "SELECT constraint_name, constraint_type FROM information_schema.table_constraints WHERE table_schema = 'ch4_cat';"),
        ("information_schema.key_column_usage", "SELECT column_name, constraint_name FROM information_schema.key_column_usage WHERE table_schema = 'ch4_cat';"),
        ("information_schema.check_constraints", "SELECT constraint_name FROM information_schema.check_constraints LIMIT 5;"),
        ("information_schema.referential_constraints", "SELECT * FROM information_schema.referential_constraints LIMIT 5;"),
        # Privileges
        ("information_schema.table_privileges", "SELECT grantee, privilege_type FROM information_schema.table_privileges WHERE table_schema = 'ch4_cat';"),
        ("information_schema.column_privileges", "SELECT * FROM information_schema.column_privileges LIMIT 5;"),
        ("information_schema.role_table_grants", "SELECT * FROM information_schema.role_table_grants WHERE table_schema = 'ch4_cat';"),
        # Domains
        ("information_schema.domains", "SELECT * FROM information_schema.domains LIMIT 5;"),
        ("information_schema.domain_constraints", "SELECT * FROM information_schema.domain_constraints LIMIT 5;"),
        # Schemata
        ("information_schema.schemata", "SELECT schema_name FROM information_schema.schemata WHERE schema_name = 'ch4_cat';"),
        # Parameters
        ("information_schema.parameters", "SELECT * FROM information_schema.parameters LIMIT 5;"),
        # Triggers (view exists even if triggers unsupported)
        ("information_schema.triggers", "SELECT * FROM information_schema.triggers LIMIT 5;"),
    ]

    p, f = run_tests(cur, conn, supported_info_schema, expected_pass=True)
    total_pass += p
    total_fail += f

    # =========================================================================
    print()
    print("=" * 60)
    print("PRIVILEGE INTROSPECTION FUNCTIONS — SUPPORTED")
    print("=" * 60)
    # =========================================================================

    supported_priv_funcs = [
        ("has_table_privilege()", "SELECT has_table_privilege(CURRENT_USER, 'ch4_cat.users', 'SELECT');"),
        ("has_schema_privilege()", "SELECT has_schema_privilege(CURRENT_USER, 'ch4_cat', 'USAGE');"),
        ("has_sequence_privilege()", "SELECT has_sequence_privilege(CURRENT_USER, 'ch4_cat.test_seq', 'USAGE');"),
        ("has_function_privilege()", "SELECT has_function_privilege(CURRENT_USER, 'ch4_cat.count_users()', 'EXECUTE');"),
        ("has_column_privilege()", "SELECT has_column_privilege(CURRENT_USER, 'ch4_cat.users', 'email', 'SELECT');"),
        ("pg_has_role()", "SELECT pg_has_role(CURRENT_USER, CURRENT_USER, 'MEMBER');"),
        ("current_user", "SELECT current_user;"),
        ("current_schema", "SELECT current_schema;"),
        ("current_database()", "SELECT current_database();"),
        ("version()", "SELECT version();"),
    ]

    p, f = run_tests(cur, conn, supported_priv_funcs, expected_pass=True)
    total_pass += p
    total_fail += f

    # =========================================================================
    print()
    print("=" * 60)
    print("pg_catalog — UNSUPPORTED (expected to fail)")
    print("=" * 60)
    # =========================================================================

    unsupported_pg = [
        # Config files (server-side only)
        ("pg_file_settings", "SELECT * FROM pg_file_settings;"),
        ("pg_hba_file_rules", "SELECT * FROM pg_hba_file_rules;"),
        # Subscriptions (requires superuser)
        ("pg_subscription", "SELECT * FROM pg_catalog.pg_subscription;"),
        # Size functions (some may work)
        ("pg_total_relation_size()", "SELECT pg_total_relation_size('ch4_cat.users');"),
        ("pg_table_size()", "SELECT pg_table_size('ch4_cat.users');"),
        ("pg_indexes_size()", "SELECT pg_indexes_size('ch4_cat.users');"),
        ("pg_database_size()", "SELECT pg_database_size(current_database());"),
    ]

    p, f = run_tests(cur, conn, unsupported_pg, expected_pass=False)
    total_pass += p
    total_fail += f

    # =========================================================================
    print()
    print("=" * 60)
    print("SYSTEM ADMIN FUNCTIONS — UNSUPPORTED (expected to fail)")
    print("=" * 60)
    # =========================================================================

    unsupported_admin = [
        ("pg_backend_pid()", "SELECT pg_backend_pid();"),
        ("pg_reload_conf()", "SELECT pg_reload_conf();"),
        ("pg_rotate_logfile()", "SELECT pg_rotate_logfile();"),
        ("pg_terminate_backend()", "SELECT pg_terminate_backend(0);"),
        ("pg_cancel_backend()", "SELECT pg_cancel_backend(0);"),
        ("pg_switch_wal()", "SELECT pg_switch_wal();"),
        ("pg_current_wal_lsn()", "SELECT pg_current_wal_lsn();"),
        ("pg_wal_replay_pause()", "SELECT pg_wal_replay_pause();"),
        ("set_config() persistent", "SELECT set_config('work_mem', '64MB', false);"),
        ("pg_create_restore_point()", "SELECT pg_create_restore_point('test');"),
        ("pg_export_snapshot()", "SELECT pg_export_snapshot();"),
        ("pg_advisory_lock()", "SELECT pg_advisory_lock(1);"),
        ("pg_advisory_unlock()", "SELECT pg_advisory_unlock(1);"),
    ]

    p, f = run_tests(cur, conn, unsupported_admin, expected_pass=False)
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
        print("\n  ✓ All catalog access behaving as expected")

    # Cleanup
    print()
    for attempt in range(3):
        try:
            cur.execute("DROP SCHEMA IF EXISTS ch4_cat CASCADE;")
            print("Cleanup complete.")
            break
        except Exception:
            conn.rollback()
            time.sleep(1)

    cur.close()
    conn.close()


if __name__ == "__main__":
    main()
