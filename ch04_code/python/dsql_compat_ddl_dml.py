#!/usr/bin/env python3
"""Amazon Aurora DSQL: The Definitive Guide, by Wendy L. Wise

Comprehensive test of DSQL schema and SQL feature compatibility vs PostgreSQL.
Run periodically to detect when new features are added.
Based on: https://docs.aws.amazon.com/aurora-dsql/latest/userguide/working-with-postgresql-compatibility-supported-sql-features.html
"""
import argparse
import time
from dsql_helper import connect


def test_sql(cur, conn, sql, schema="ch4_compat"):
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
                print(f"  ✓ REJECTED   {name}")
            else:
                failed += 1
                print(f"  ! ACCEPTED   {name}")
                print(f"               -> Feature may have been added!")
    return passed, failed


def main():
    parser = argparse.ArgumentParser(description="Test DSQL schema compatibility")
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

    cur.execute("DROP SCHEMA IF EXISTS ch4_compat CASCADE;")
    cur.execute("CREATE SCHEMA ch4_compat;")
    cur.execute("SET search_path TO ch4_compat;")

    total_pass = 0
    total_fail = 0

    # Setup tables needed for tests
    cur.execute("""CREATE TABLE ch4_compat.users (
        id uuid DEFAULT gen_random_uuid() PRIMARY KEY,
        email varchar(255) UNIQUE NOT NULL,
        name varchar(255),
        created_at timestamptz DEFAULT now()
    );""")
    cur.execute("INSERT INTO ch4_compat.users (email, name) VALUES ('test@example.com', 'Test User');")
    cur.execute("""CREATE TABLE ch4_compat.orders (
        id uuid DEFAULT gen_random_uuid() PRIMARY KEY,
        user_id uuid, total numeric(10,2)
    );""")

    # =========================================================================
    print("=" * 60)
    print("DDL — SUPPORTED (expected to succeed)")
    print("=" * 60)
    # =========================================================================

    supported_ddl = [
        ("CREATE TABLE with constraints", """
            CREATE TABLE ch4_compat.products (
                id uuid DEFAULT gen_random_uuid() PRIMARY KEY,
                name varchar(255) NOT NULL,
                price numeric(10,2) CHECK (price > 0),
                sku varchar(50) UNIQUE
            );"""),
        ("CREATE INDEX ASYNC", """
            CREATE INDEX ASYNC idx_users_email ON ch4_compat.users (email);"""),
        ("CREATE INDEX ASYNC (multi-column)", """
            CREATE INDEX ASYNC idx_products_name_price ON ch4_compat.products (name, price);"""),
        ("CREATE INDEX ASYNC (INCLUDE)", """
            CREATE INDEX ASYNC idx_users_incl ON ch4_compat.users (email) INCLUDE (name);"""),
        ("CREATE UNIQUE INDEX ASYNC", """
            CREATE UNIQUE INDEX ASYNC idx_users_email_uniq ON ch4_compat.users (email);"""),
        ("CREATE VIEW", """
            CREATE VIEW ch4_compat.active_users AS
            SELECT id, email, name FROM ch4_compat.users;"""),
        ("ALTER VIEW RENAME", """
            ALTER VIEW ch4_compat.active_users RENAME TO user_view;"""),
        ("ALTER VIEW RENAME (back)", """
            ALTER VIEW ch4_compat.user_view RENAME TO active_users;"""),
        ("CREATE SEQUENCE", """
            CREATE SEQUENCE ch4_compat.order_seq CACHE 1;"""),
        ("ALTER SEQUENCE", """
            ALTER SEQUENCE ch4_compat.order_seq INCREMENT BY 2;"""),
        ("CREATE FUNCTION (LANGUAGE SQL)", """
            CREATE FUNCTION ch4_compat.user_count()
            RETURNS bigint LANGUAGE SQL AS $$
                SELECT count(*) FROM ch4_compat.users;
            $$;"""),
        ("CREATE DOMAIN", """
            CREATE DOMAIN ch4_compat.email_type AS varchar(255)
            CHECK (VALUE ~ '^.+@.+$');"""),
        ("CREATE ROLE", """
            CREATE ROLE ch4_compat_reader;"""),
        ("ALTER TABLE ADD COLUMN", """
            ALTER TABLE ch4_compat.users ADD COLUMN bio text;"""),
        ("ALTER TABLE RENAME COLUMN", """
            ALTER TABLE ch4_compat.products RENAME COLUMN sku TO product_sku;"""),
        ("ALTER TABLE RENAME COLUMN (back)", """
            ALTER TABLE ch4_compat.products RENAME COLUMN product_sku TO sku;"""),
        ("ALTER TABLE RENAME TABLE", """
            ALTER TABLE ch4_compat.products RENAME TO items;"""),
        ("ALTER TABLE RENAME TABLE (back)", """
            ALTER TABLE ch4_compat.items RENAME TO products;"""),
        ("ALTER TABLE SET SCHEMA", """
            CREATE TABLE ch4_compat.moveme (id uuid PRIMARY KEY);"""),
        ("ALTER TABLE SET SCHEMA (exec)", """
            ALTER TABLE ch4_compat.moveme SET SCHEMA public;"""),
        ("ALTER TABLE SET SCHEMA (cleanup)", """
            DROP TABLE public.moveme;"""),
        ("ALTER TABLE OWNER TO", """
            ALTER TABLE ch4_compat.products OWNER TO CURRENT_USER;"""),
        ("ALTER TABLE SET STORAGE", """
            ALTER TABLE ch4_compat.products ALTER COLUMN name SET STORAGE EXTENDED;"""),
        ("ALTER TABLE RENAME CONSTRAINT", """
            ALTER TABLE ch4_compat.products RENAME CONSTRAINT products_sku_key TO products_sku_unique;"""),
        ("ALTER TABLE RENAME CONSTRAINT (back)", """
            ALTER TABLE ch4_compat.products RENAME CONSTRAINT products_sku_unique TO products_sku_key;"""),
        ("DROP INDEX", """
            DROP INDEX ch4_compat.idx_users_email;"""),
        ("DROP VIEW", """
            DROP VIEW ch4_compat.active_users;"""),
        ("DROP SEQUENCE", """
            DROP SEQUENCE ch4_compat.order_seq;"""),
        ("DROP FUNCTION", """
            DROP FUNCTION ch4_compat.user_count;"""),
        ("COMMENT ON", """
            COMMENT ON TABLE ch4_compat.users IS 'User accounts';"""),
        ("CREATE TABLE ... LIKE", """
            CREATE TABLE ch4_compat.users_copy (LIKE ch4_compat.users INCLUDING ALL);"""),
        ("CREATE TABLE GENERATED ALWAYS AS (stored)", """
            CREATE TABLE ch4_compat.gen_test (
                id uuid DEFAULT gen_random_uuid() PRIMARY KEY,
                first_name text, last_name text,
                full_name text GENERATED ALWAYS AS (first_name || ' ' || last_name) STORED
            );"""),
    ]

    p, f = run_tests(cur, conn, supported_ddl, expected_pass=True)
    total_pass += p
    total_fail += f

    # =========================================================================
    print()
    print("=" * 60)
    print("DML/QUERY — SUPPORTED (expected to succeed)")
    print("=" * 60)
    # =========================================================================

    supported_dml = [
        ("INSERT with RETURNING", """
            INSERT INTO ch4_compat.products (name, price, sku)
            VALUES ('Widget', 9.99, 'WDG-001') RETURNING id;"""),
        ("INSERT ON CONFLICT DO UPDATE", """
            INSERT INTO ch4_compat.users (id, email, name)
            VALUES (gen_random_uuid(), 'test@example.com', 'Updated')
            ON CONFLICT (email) DO UPDATE SET name = EXCLUDED.name;"""),
        ("INSERT ON CONFLICT DO NOTHING", """
            INSERT INTO ch4_compat.users (id, email, name)
            VALUES (gen_random_uuid(), 'test@example.com', 'Ignored')
            ON CONFLICT (email) DO NOTHING;"""),
        ("INSERT ON CONFLICT with WHERE", """
            INSERT INTO ch4_compat.users (id, email, name)
            VALUES (gen_random_uuid(), 'test@example.com', 'Conditional')
            ON CONFLICT (email) DO UPDATE SET name = EXCLUDED.name WHERE ch4_compat.users.name != EXCLUDED.name;"""),
        ("INSERT ... SELECT", """
            INSERT INTO ch4_compat.orders (user_id)
            SELECT id FROM ch4_compat.users LIMIT 1;"""),
        ("UPDATE with WHERE", """
            UPDATE ch4_compat.users SET name = 'Test' WHERE email = 'test@example.com';"""),
        ("UPDATE with FROM", """
            UPDATE ch4_compat.orders SET total = 100
            FROM ch4_compat.users WHERE ch4_compat.orders.user_id = ch4_compat.users.id;"""),
        ("DELETE with WHERE", """
            DELETE FROM ch4_compat.products WHERE sku = 'WDG-001';"""),
        ("DELETE with USING", """
            DELETE FROM ch4_compat.orders USING ch4_compat.users
            WHERE ch4_compat.orders.user_id = ch4_compat.users.id AND ch4_compat.users.name = 'nobody';"""),
        ("UPDATE with RETURNING", """
            UPDATE ch4_compat.users SET name = 'returned' WHERE email = 'test@example.com' RETURNING id, name;"""),
        ("DELETE with RETURNING", """
            DELETE FROM ch4_compat.orders WHERE total IS NULL RETURNING id;"""),
        ("SELECT with CTE", """
            WITH recent AS (
                SELECT * FROM ch4_compat.users WHERE created_at > now() - interval '7 days'
            ) SELECT count(*) FROM recent;"""),
        ("SELECT with RECURSIVE CTE", """
            WITH RECURSIVE nums AS (
                SELECT 1 AS n UNION ALL SELECT n+1 FROM nums WHERE n < 5
            ) SELECT * FROM nums;"""),
        ("SELECT with window function", """
            SELECT id, email, row_number() OVER (ORDER BY created_at) AS rn
            FROM ch4_compat.users;"""),
        ("SELECT with LATERAL join", """
            SELECT u.email, o.total FROM ch4_compat.users u,
            LATERAL (SELECT total FROM ch4_compat.orders WHERE user_id = u.id LIMIT 1) o;"""),
        ("SELECT with subquery", """
            SELECT * FROM ch4_compat.users
            WHERE id IN (SELECT id FROM ch4_compat.users LIMIT 1);"""),
        ("SELECT with UNION ALL", """
            SELECT email FROM ch4_compat.users
            UNION ALL SELECT email FROM ch4_compat.users;"""),
        ("SELECT with INTERSECT", """
            SELECT email FROM ch4_compat.users
            INTERSECT SELECT email FROM ch4_compat.users;"""),
        ("SELECT with EXCEPT", """
            SELECT email FROM ch4_compat.users
            EXCEPT SELECT 'nobody@example.com';"""),
        ("SELECT with GROUPING SETS", """
            SELECT name, count(*) FROM ch4_compat.users
            GROUP BY GROUPING SETS ((name), ());"""),
        ("SELECT with CUBE", """
            SELECT name, count(*) FROM ch4_compat.users GROUP BY CUBE (name);"""),
        ("SELECT with ROLLUP", """
            SELECT name, count(*) FROM ch4_compat.users GROUP BY ROLLUP (name);"""),
        ("SELECT with FETCH/OFFSET", """
            SELECT * FROM ch4_compat.users OFFSET 0 FETCH FIRST 5 ROWS ONLY;"""),
        ("SELECT FOR UPDATE (PK equality)", """
            SELECT * FROM ch4_compat.users
            WHERE email = 'test@example.com' FOR UPDATE;"""),
        ("SELECT FOR UPDATE SKIP LOCKED", """
            SELECT * FROM ch4_compat.users
            WHERE email = 'test@example.com' FOR UPDATE SKIP LOCKED;"""),
        ("SELECT FOR UPDATE NOWAIT", """
            SELECT * FROM ch4_compat.users
            WHERE email = 'test@example.com' FOR UPDATE NOWAIT;"""),
        ("TABLE command", """
            TABLE ch4_compat.users;"""),
        ("VALUES as standalone", """
            VALUES (1, 'a'), (2, 'b');"""),
        ("EXPLAIN", """
            EXPLAIN SELECT * FROM ch4_compat.users;"""),
        ("EXPLAIN ANALYZE", """
            EXPLAIN ANALYZE SELECT * FROM ch4_compat.users;"""),
        ("ANALYZE table", """
            ANALYZE ch4_compat.users;"""),
    ]

    p, f = run_tests(cur, conn, supported_dml, expected_pass=True)
    total_pass += p
    total_fail += f

    # =========================================================================
    print()
    print("=" * 60)
    print("DDL — UNSUPPORTED (expected to fail)")
    print("=" * 60)
    # =========================================================================

    unsupported_ddl = [
        # --- Foreign keys ---
        ("FOREIGN KEY constraint", """
            CREATE TABLE ch4_compat.fk_test (
                id uuid DEFAULT gen_random_uuid() PRIMARY KEY,
                user_id uuid REFERENCES ch4_compat.users(id)
            );"""),
        ("ALTER TABLE ADD FOREIGN KEY", """
            ALTER TABLE ch4_compat.products
            ADD CONSTRAINT fk_fake FOREIGN KEY (name) REFERENCES ch4_compat.users(email);"""),
        # --- Index ---
        ("CREATE INDEX (synchronous, no ASYNC)", """
            CREATE INDEX idx_sync ON ch4_compat.users (name);"""),
        ("CREATE INDEX ASYNC (partial/WHERE)", """
            CREATE INDEX ASYNC idx_users_active ON ch4_compat.users (email) WHERE name IS NOT NULL;"""),
        ("CREATE INDEX ASYNC (expression)", """
            CREATE INDEX ASYNC idx_users_lower ON ch4_compat.users (lower(email));"""),
        # --- Functions/Procedures/Triggers ---
        ("CREATE FUNCTION (PL/pgSQL)", """
            CREATE FUNCTION ch4_compat.greet(n text)
            RETURNS text LANGUAGE plpgsql AS $$
            BEGIN RETURN 'Hello, ' || n; END; $$;"""),
        ("CREATE PROCEDURE", """
            CREATE PROCEDURE ch4_compat.do_nothing()
            LANGUAGE SQL AS $$ SELECT 1; $$;"""),
        ("CREATE TRIGGER", """
            CREATE TRIGGER audit_insert AFTER INSERT ON ch4_compat.users
            FOR EACH ROW EXECUTE FUNCTION ch4_compat.user_count();"""),
        ("CREATE AGGREGATE", """
            CREATE AGGREGATE ch4_compat.my_sum(integer) (
                SFUNC = int4pl, STYPE = integer, INITCOND = '0'
            );"""),
        # --- Types ---
        ("CREATE TYPE (enum)", """
            CREATE TYPE ch4_compat.status AS ENUM ('active', 'inactive');"""),
        ("CREATE TYPE (composite)", """
            CREATE TYPE ch4_compat.address AS (street text, city text, zip text);"""),
        ("CREATE EXTENSION", """
            CREATE EXTENSION IF NOT EXISTS pg_trgm;"""),
        # --- Table features ---
        ("SERIAL / BIGSERIAL column", """
            CREATE TABLE ch4_compat.serial_test (id bigserial PRIMARY KEY, val text);"""),
        ("TABLE INHERITANCE", """
            CREATE TABLE ch4_compat.child_table () INHERITS (ch4_compat.users);"""),
        ("PARTITION BY", """
            CREATE TABLE ch4_compat.partitioned (
                id uuid, created_at date
            ) PARTITION BY RANGE (created_at);"""),
        ("MATERIALIZED VIEW", """
            CREATE MATERIALIZED VIEW ch4_compat.user_stats AS
            SELECT count(*) FROM ch4_compat.users;"""),
        ("CREATE TEMP TABLE", """
            CREATE TEMP TABLE tmp_work (id int, val text);"""),
        ("UNLOGGED TABLE", """
            CREATE UNLOGGED TABLE ch4_compat.unlogged_test (id uuid PRIMARY KEY);"""),
        # --- ALTER TABLE unsupported actions ---
        ("ALTER TABLE ALTER COLUMN TYPE", """
            ALTER TABLE ch4_compat.products ALTER COLUMN name TYPE text;"""),
        ("ALTER TABLE SET DEFAULT", """
            ALTER TABLE ch4_compat.products ALTER COLUMN name SET DEFAULT 'unnamed';"""),
        ("ALTER TABLE DROP DEFAULT", """
            ALTER TABLE ch4_compat.products ALTER COLUMN name DROP DEFAULT;"""),
        ("ALTER TABLE SET NOT NULL", """
            ALTER TABLE ch4_compat.products ALTER COLUMN price SET NOT NULL;"""),
        ("ALTER TABLE DROP NOT NULL", """
            ALTER TABLE ch4_compat.products ALTER COLUMN name DROP NOT NULL;"""),
        ("ALTER TABLE DROP COLUMN", """
            ALTER TABLE ch4_compat.users DROP COLUMN bio;"""),
        ("ALTER TABLE DROP CONSTRAINT", """
            ALTER TABLE ch4_compat.products DROP CONSTRAINT products_price_check;"""),
        ("ALTER TABLE ADD CHECK constraint", """
            ALTER TABLE ch4_compat.products ADD CONSTRAINT chk_name CHECK (name <> '');"""),
        ("ALTER TABLE ADD EXCLUDE constraint", """
            ALTER TABLE ch4_compat.products ADD EXCLUDE USING btree (name WITH =);"""),
        ("ALTER TABLE ADD GENERATED IDENTITY", """
            ALTER TABLE ch4_compat.products ALTER COLUMN name ADD GENERATED ALWAYS AS IDENTITY;"""),
        ("ALTER TABLE SET STATISTICS", """
            ALTER TABLE ch4_compat.products ALTER COLUMN name SET STATISTICS 100;"""),
        ("ALTER TABLE SET COMPRESSION", """
            ALTER TABLE ch4_compat.products ALTER COLUMN name SET COMPRESSION pglz;"""),
        ("ALTER TABLE ALTER CONSTRAINT", """
            ALTER TABLE ch4_compat.products ALTER CONSTRAINT products_sku_key DEFERRABLE;"""),
        ("ALTER TABLE VALIDATE CONSTRAINT", """
            ALTER TABLE ch4_compat.products VALIDATE CONSTRAINT products_price_check;"""),
        ("ALTER TABLE DISABLE TRIGGER", """
            ALTER TABLE ch4_compat.products DISABLE TRIGGER ALL;"""),
        ("ALTER TABLE ENABLE TRIGGER", """
            ALTER TABLE ch4_compat.products ENABLE TRIGGER ALL;"""),
        ("ALTER TABLE CLUSTER ON", """
            ALTER TABLE ch4_compat.products CLUSTER ON products_sku_key;"""),
        ("ALTER TABLE SET TABLESPACE", """
            ALTER TABLE ch4_compat.products SET TABLESPACE pg_default;"""),
        ("ALTER TABLE SET UNLOGGED", """
            ALTER TABLE ch4_compat.products SET UNLOGGED;"""),
        ("ALTER TABLE SET fillfactor", """
            ALTER TABLE ch4_compat.products SET (fillfactor = 70);"""),
        ("ALTER TABLE INHERIT", """
            ALTER TABLE ch4_compat.orders INHERIT ch4_compat.products;"""),
        ("ALTER TABLE REPLICA IDENTITY", """
            ALTER TABLE ch4_compat.products REPLICA IDENTITY FULL;"""),
        ("ALTER TABLE ATTACH PARTITION", """
            ALTER TABLE ch4_compat.products ATTACH PARTITION ch4_compat.orders DEFAULT;"""),
        # --- Foreign Data Wrappers ---
        ("CREATE FOREIGN DATA WRAPPER", """
            CREATE FOREIGN DATA WRAPPER ch4_compat_fdw;"""),
        ("CREATE SERVER (FDW)", """
            CREATE SERVER ch4_compat_srv FOREIGN DATA WRAPPER postgres_fdw;"""),
        ("CREATE FOREIGN TABLE", """
            CREATE FOREIGN TABLE ch4_compat.remote_users (id uuid, name text)
            SERVER ch4_compat_srv;"""),
        # --- Replication ---
        ("CREATE PUBLICATION", """
            CREATE PUBLICATION ch4_compat_pub FOR ALL TABLES;"""),
        ("CREATE SUBSCRIPTION", """
            CREATE SUBSCRIPTION ch4_compat_sub
            CONNECTION 'host=localhost' PUBLICATION ch4_compat_pub;"""),
        # --- Event triggers ---
        ("CREATE EVENT TRIGGER", """
            CREATE EVENT TRIGGER ch4_compat_evt ON ddl_command_start
            EXECUTE FUNCTION ch4_compat.user_count();"""),
        # --- Operators ---
        ("CREATE OPERATOR", """
            CREATE OPERATOR ch4_compat.=== (
                LEFTARG = integer, RIGHTARG = integer,
                FUNCTION = int4eq
            );"""),
        # --- Collation ---
        ("CREATE COLLATION", """
            CREATE COLLATION ch4_compat.my_collation (LOCALE = 'en_US.utf8');"""),
        # --- Text Search ---
        ("CREATE TEXT SEARCH CONFIG", """
            CREATE TEXT SEARCH CONFIGURATION ch4_compat.my_ts (COPY = english);"""),
        ("CREATE TEXT SEARCH DICTIONARY", """
            CREATE TEXT SEARCH DICTIONARY ch4_compat.my_dict (TEMPLATE = simple);"""),
        # --- Statistics ---
        ("CREATE STATISTICS", """
            CREATE STATISTICS ch4_compat.user_stats_ext (dependencies)
            ON name, email FROM ch4_compat.users;"""),
        # --- Cast ---
        ("CREATE CAST", """
            CREATE CAST (varchar AS integer) WITHOUT FUNCTION AS IMPLICIT;"""),
        # --- Access Method ---
        ("CREATE ACCESS METHOD", """
            CREATE ACCESS METHOD ch4_compat_am TYPE TABLE HANDLER heap_tableam_handler;"""),
        # --- Misc DDL ---
        ("ALTER DOMAIN (add constraint)", """
            ALTER DOMAIN ch4_compat.email_type ADD CONSTRAINT len_check CHECK (char_length(VALUE) > 3);"""),
        ("SECURITY LABEL", """
            SECURITY LABEL ON TABLE ch4_compat.users IS 'classified';"""),
        ("CREATE RULE", """
            CREATE RULE notify_insert AS ON INSERT TO ch4_compat.users DO NOTHING;"""),
    ]

    p, f = run_tests(cur, conn, unsupported_ddl, expected_pass=False)
    total_pass += p
    total_fail += f

    # =========================================================================
    print()
    print("=" * 60)
    print("DML/QUERY — UNSUPPORTED (expected to fail)")
    print("=" * 60)
    # =========================================================================

    unsupported_dml = [
        # --- FOR UPDATE restrictions ---
        ("SELECT FOR UPDATE (range scan)", """
            SELECT * FROM ch4_compat.users WHERE created_at > '2020-01-01' FOR UPDATE;"""),
        ("SELECT FOR UPDATE (multi-table)", """
            SELECT u.* FROM ch4_compat.users u
            JOIN ch4_compat.orders o ON true FOR UPDATE;"""),
        # --- MERGE (PG 15+) ---
        ("MERGE", """
            MERGE INTO ch4_compat.orders t USING ch4_compat.users s ON t.user_id = s.id
            WHEN MATCHED THEN UPDATE SET total = 0
            WHEN NOT MATCHED THEN INSERT (user_id) VALUES (s.id);"""),
        # --- FOR UPDATE variants ---
        ("FOR UPDATE SKIP LOCKED (range)", """
            SELECT * FROM ch4_compat.users WHERE created_at > '2020-01-01' FOR UPDATE SKIP LOCKED;"""),
        ("FOR UPDATE NOWAIT (range)", """
            SELECT * FROM ch4_compat.users WHERE created_at > '2020-01-01' FOR UPDATE NOWAIT;"""),
        # --- Pub/Sub ---
        ("LISTEN", """
            LISTEN ch4_compat_events;"""),
        ("NOTIFY", """
            NOTIFY ch4_compat_events, 'hello';"""),
        # --- COPY ---
        ("COPY TO", """
            COPY ch4_compat.users TO STDOUT;"""),
        ("COPY FROM", """
            COPY ch4_compat.users FROM STDIN;"""),
        # --- Table operations ---
        ("TRUNCATE", """
            TRUNCATE ch4_compat.products;"""),
        ("LOCK TABLE", """
            LOCK TABLE ch4_compat.users IN ACCESS EXCLUSIVE MODE;"""),
        # --- Maintenance ---
        ("VACUUM", """
            VACUUM ch4_compat.users;"""),
        ("VACUUM FULL", """
            VACUUM FULL ch4_compat.users;"""),
        ("CLUSTER table", """
            CLUSTER ch4_compat.users;"""),
        ("REINDEX", """
            REINDEX TABLE ch4_compat.users;"""),
        # --- Transactions/Cursors ---
        ("SAVEPOINT", """
            SAVEPOINT test_sp;"""),
        ("CURSOR (DECLARE)", """
            DECLARE cur CURSOR FOR SELECT * FROM ch4_compat.users;"""),
        # --- Prepared statements ---
        ("PREPARE statement", """
            PREPARE user_query AS SELECT * FROM ch4_compat.users WHERE email = $1;"""),
        # --- Anonymous blocks ---
        ("DO (anonymous block)", """
            DO $$ BEGIN RAISE NOTICE 'hello'; END $$;"""),
        ("CALL procedure", """
            CALL ch4_compat.do_nothing();"""),
        # --- SET/SHOW ---
        ("SET local config", """
            SET LOCAL work_mem = '64MB';"""),
        ("DISCARD ALL", """
            DISCARD ALL;"""),
        # --- Advisory locks ---
        ("Advisory lock", """
            SELECT pg_advisory_lock(1);"""),
        ("Advisory unlock", """
            SELECT pg_advisory_unlock(1);"""),
        # --- Deferrable constraints ---
        ("SET CONSTRAINTS DEFERRED", """
            SET CONSTRAINTS ALL DEFERRED;"""),
        # --- REFRESH ---
        ("REFRESH MATERIALIZED VIEW", """
            REFRESH MATERIALIZED VIEW ch4_compat.user_stats;"""),
    ]

    p, f = run_tests(cur, conn, unsupported_dml, expected_pass=False)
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

    # Cleanup with retry for OCC
    print()
    cur.execute("DROP ROLE IF EXISTS ch4_compat_reader;")
    for attempt in range(3):
        try:
            cur.execute("DROP SCHEMA IF EXISTS ch4_compat CASCADE;")
            print("Cleanup complete.")
            break
        except Exception:
            conn.rollback()
            time.sleep(1)

    cur.close()
    conn.close()


if __name__ == "__main__":
    main()
