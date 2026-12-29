#!/usr/bin/env python3
"""Amazon Aurora DSQL: The Definitive Guide, by Wendy L. Wise

Comprehensive test of DSQL schema and SQL feature compatibility vs PostgreSQL.
Run periodically to detect when new features are added.
Based on: https://docs.aws.amazon.com/aurora-dsql/latest/userguide/working-with-postgresql-compatibility-supported-sql-features.html
Release notes: https://docs.aws.amazon.com/aurora-dsql/latest/userguide/release-notes.html
"""
import argparse
import io

from dsql_helper import connect, drop_schema, error_message, report, run_tests

SCHEMA = "ch4_compat"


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
    print("Test baseline: PostgreSQL 16")
    print()

    cur.execute(f"DROP SCHEMA IF EXISTS {SCHEMA} CASCADE;")
    cur.execute(f"CREATE SCHEMA {SCHEMA};")
    cur.execute(f"SET search_path TO {SCHEMA};")

    total_pass = 0
    total_fail = 0

    def run(tests, expected_pass):
        nonlocal total_pass, total_fail
        p, f = run_tests(cur, conn, tests, expected_pass, schema=SCHEMA)
        total_pass += p
        total_fail += f

    def section(title):
        print()
        print("=" * 60)
        print(title)
        print("=" * 60)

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
    # Objects that the trigger tests reference
    cur.execute("""CREATE TABLE ch4_compat.orders_audit (
        id uuid DEFAULT gen_random_uuid() PRIMARY KEY,
        order_id uuid, op text, changed_at timestamptz DEFAULT now()
    );""")

    # =========================================================================
    section("DDL — SUPPORTED (expected to succeed)")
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
        ("CREATE UNIQUE INDEX ASYNC NULLS NOT DISTINCT", """
            CREATE UNIQUE INDEX ASYNC idx_products_sku_nnd ON ch4_compat.products (sku) NULLS NOT DISTINCT;"""),
        ("CREATE INDEX ASYNC (partial/WHERE)", """
            CREATE INDEX ASYNC idx_users_active ON ch4_compat.users (email) WHERE name IS NOT NULL;"""),
        ("CREATE INDEX ASYNC (expression)", """
            CREATE INDEX ASYNC idx_users_lower ON ch4_compat.users ((lower(email)));"""),
        ("CREATE VIEW", """
            CREATE VIEW ch4_compat.active_users AS
            SELECT id, email, name FROM ch4_compat.users;"""),
        ("ALTER VIEW RENAME", """
            ALTER VIEW ch4_compat.active_users RENAME TO user_view;"""),
        ("ALTER VIEW RENAME (back)", """
            ALTER VIEW ch4_compat.user_view RENAME TO active_users;"""),
        ("CREATE SEQUENCE CACHE 1", """
            CREATE SEQUENCE ch4_compat.order_seq CACHE 1;"""),
        ("CREATE SEQUENCE CACHE 65536", """
            CREATE SEQUENCE ch4_compat.fast_seq CACHE 65536;"""),
        ("ALTER SEQUENCE", """
            ALTER SEQUENCE ch4_compat.order_seq INCREMENT BY 2;"""),
        ("CREATE TABLE with IDENTITY (bigint, CACHE 65536)", """
            CREATE TABLE ch4_compat.cases (
                case_no bigint GENERATED ALWAYS AS IDENTITY (CACHE 65536) PRIMARY KEY,
                note text
            );"""),
        ("CREATE FUNCTION (LANGUAGE SQL)", """
            CREATE FUNCTION ch4_compat.user_count()
            RETURNS bigint LANGUAGE SQL AS $$
                SELECT count(*) FROM ch4_compat.users;
            $$;"""),
        ("ALTER FUNCTION RENAME", """
            ALTER FUNCTION ch4_compat.user_count() RENAME TO user_total;"""),
        ("ALTER ROUTINE RENAME (back)", """
            ALTER ROUTINE ch4_compat.user_total() RENAME TO user_count;"""),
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
        ("ALTER TABLE SET SCHEMA (setup)", """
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
        ("ALTER TABLE SET DEFAULT", """
            ALTER TABLE ch4_compat.products ALTER COLUMN name SET DEFAULT 'unnamed';"""),
        ("ALTER TABLE DROP DEFAULT", """
            ALTER TABLE ch4_compat.products ALTER COLUMN name DROP DEFAULT;"""),
        ("ALTER TABLE DROP NOT NULL", """
            ALTER TABLE ch4_compat.products ALTER COLUMN name DROP NOT NULL;"""),
        ("ALTER TABLE DROP COLUMN", """
            ALTER TABLE ch4_compat.users DROP COLUMN bio;"""),
        ("ALTER TABLE ADD CHECK ... NOT VALID", """
            ALTER TABLE ch4_compat.products ADD CONSTRAINT chk_name CHECK (name <> '') NOT VALID;"""),
        ("ALTER TABLE ASYNC VALIDATE CONSTRAINT", """
            ALTER TABLE ASYNC ch4_compat.products VALIDATE CONSTRAINT chk_name;"""),
        ("ALTER TABLE DROP CONSTRAINT", """
            ALTER TABLE ch4_compat.products DROP CONSTRAINT products_price_check;"""),
        ("ALTER TABLE ADD FOREIGN KEY ... NOT VALID", """
            ALTER TABLE ch4_compat.orders ADD CONSTRAINT fk_orders_user
            FOREIGN KEY (user_id) REFERENCES ch4_compat.users(id) NOT VALID;"""),
        ("ALTER TABLE ALTER CONSTRAINT (FK) DEFERRABLE", """
            ALTER TABLE ch4_compat.orders ALTER CONSTRAINT fk_orders_user DEFERRABLE;"""),
        ("CREATE TABLE with FOREIGN KEY", """
            CREATE TABLE ch4_compat.fk_test (
                id uuid DEFAULT gen_random_uuid() PRIMARY KEY,
                user_id uuid REFERENCES ch4_compat.users(id)
            );"""),
        ("ALTER TABLE ADD GENERATED IDENTITY (bigint)", """
            CREATE TABLE ch4_compat.ident_later (id bigint NOT NULL PRIMARY KEY, v text);"""),
        ("ALTER TABLE ADD GENERATED IDENTITY (exec)", """
            ALTER TABLE ch4_compat.ident_later ALTER COLUMN id
            ADD GENERATED ALWAYS AS IDENTITY (CACHE 65536);"""),
        ("CREATE STATISTICS", """
            CREATE STATISTICS ch4_compat.user_stats_ext (dependencies)
            ON name, email FROM ch4_compat.users;"""),
        ("DROP STATISTICS", """
            DROP STATISTICS ch4_compat.user_stats_ext;"""),
        ("CREATE TABLE with jsonb column", """
            CREATE TABLE ch4_compat.docs (id uuid PRIMARY KEY DEFAULT gen_random_uuid(), doc jsonb);"""),
        ("CREATE INDEX ASYNC on jsonb expression", """
            CREATE INDEX ASYNC idx_docs_color ON ch4_compat.docs ((doc->>'color'));"""),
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
    run(supported_ddl, expected_pass=True)

    # =========================================================================
    section("PL/pgSQL — SUPPORTED (expected to succeed)")
    # =========================================================================

    supported_plpgsql = [
        ("CREATE FUNCTION (PL/pgSQL)", """
            CREATE FUNCTION ch4_compat.greet(n text)
            RETURNS text LANGUAGE plpgsql AS $$
            BEGIN RETURN 'Hello, ' || n; END; $$;"""),
        ("SELECT a PL/pgSQL function", """
            SELECT ch4_compat.greet('DSQL');"""),
        ("CREATE PROCEDURE (PL/pgSQL)", """
            CREATE PROCEDURE ch4_compat.add_order(p_total numeric)
            LANGUAGE plpgsql AS $$
            BEGIN
                INSERT INTO ch4_compat.orders (total) VALUES (p_total);
            END; $$;"""),
        ("CALL procedure", """
            CALL ch4_compat.add_order(12.50);"""),
        ("CREATE PROCEDURE with COMMIT inside", """
            CREATE PROCEDURE ch4_compat.add_two_orders()
            LANGUAGE plpgsql AS $$
            BEGIN
                INSERT INTO ch4_compat.orders (total) VALUES (1);
                COMMIT;
                INSERT INTO ch4_compat.orders (total) VALUES (2);
            END; $$;"""),
        ("CALL procedure with COMMIT inside", """
            CALL ch4_compat.add_two_orders();"""),
        ("DO (anonymous block)", """
            DO $$ BEGIN RAISE NOTICE 'hello'; END $$;"""),
        ("DO with a FOR ... IN query loop", """
            DO $$
            DECLARE r record;
            BEGIN
                FOR r IN SELECT id FROM ch4_compat.orders LOOP
                    RAISE NOTICE 'order %', r.id;
                END LOOP;
            END $$;"""),
        # Works, although the DSQL docs only describe PL/pgSQL procedures
        ("CREATE PROCEDURE (LANGUAGE SQL)", """
            CREATE PROCEDURE ch4_compat.add_free_order()
            LANGUAGE SQL AS $$ INSERT INTO ch4_compat.orders (total) VALUES (0); $$;"""),
        ("CALL procedure (LANGUAGE SQL)", """
            CALL ch4_compat.add_free_order();"""),
        ("DROP PROCEDURE", """
            DROP PROCEDURE ch4_compat.add_two_orders;"""),
    ]
    run(supported_plpgsql, expected_pass=True)

    # =========================================================================
    section("TRIGGERS — SUPPORTED (expected to succeed)")
    # =========================================================================

    supported_triggers = [
        ("CREATE FUNCTION ... RETURNS trigger", """
            CREATE FUNCTION ch4_compat.log_order() RETURNS trigger
            LANGUAGE plpgsql AS $$
            BEGIN
                INSERT INTO ch4_compat.orders_audit (order_id, op)
                VALUES (NEW.id, TG_OP);
                RETURN NEW;
            END; $$;"""),
        ("CREATE TRIGGER (AFTER, row level)", """
            CREATE TRIGGER orders_audit_row AFTER INSERT ON ch4_compat.orders
            FOR EACH ROW EXECUTE FUNCTION ch4_compat.log_order();"""),
        ("INSERT that fires the trigger", """
            INSERT INTO ch4_compat.orders (total) VALUES (42);"""),
        # Division by zero fails the test if the trigger wrote nothing
        ("Trigger wrote its audit row", """
            SELECT 1 / count(*) FROM ch4_compat.orders_audit WHERE op = 'INSERT';"""),
        ("CREATE TRIGGER (UPDATE OF ... WHEN)", """
            CREATE TRIGGER orders_audit_total AFTER UPDATE OF total ON ch4_compat.orders
            FOR EACH ROW WHEN (OLD.total IS DISTINCT FROM NEW.total)
            EXECUTE FUNCTION ch4_compat.log_order();"""),
        ("CREATE FUNCTION for a BEFORE trigger", """
            CREATE FUNCTION ch4_compat.round_total() RETURNS trigger
            LANGUAGE plpgsql AS $$
            BEGIN
                NEW.total := round(NEW.total);
                RETURN NEW;
            END; $$;"""),
        ("CREATE TRIGGER (BEFORE, row level)", """
            CREATE TRIGGER orders_round BEFORE INSERT ON ch4_compat.orders
            FOR EACH ROW EXECUTE FUNCTION ch4_compat.round_total();"""),
        ("CREATE FUNCTION for a statement trigger", """
            CREATE FUNCTION ch4_compat.log_statement() RETURNS trigger
            LANGUAGE plpgsql AS $$
            BEGIN
                INSERT INTO ch4_compat.orders_audit (order_id, op)
                SELECT id, 'STATEMENT' FROM new_rows;
                RETURN NULL;
            END; $$;"""),
        ("CREATE TRIGGER (statement, transition table)", """
            CREATE TRIGGER orders_audit_stmt AFTER INSERT ON ch4_compat.orders
            REFERENCING NEW TABLE AS new_rows
            FOR EACH STATEMENT EXECUTE FUNCTION ch4_compat.log_statement();"""),
        ("CREATE VIEW for an INSTEAD OF trigger", """
            CREATE VIEW ch4_compat.order_view AS
            SELECT id, total FROM ch4_compat.orders;"""),
        ("CREATE TRIGGER (INSTEAD OF)", """
            CREATE TRIGGER order_view_insert INSTEAD OF INSERT ON ch4_compat.order_view
            FOR EACH ROW EXECUTE FUNCTION ch4_compat.log_order();"""),
        ("CREATE CONSTRAINT TRIGGER (DEFERRABLE)", """
            CREATE CONSTRAINT TRIGGER orders_check AFTER INSERT ON ch4_compat.orders
            DEFERRABLE INITIALLY DEFERRED
            FOR EACH ROW EXECUTE FUNCTION ch4_compat.log_order();"""),
        ("CREATE OR REPLACE TRIGGER", """
            CREATE OR REPLACE TRIGGER orders_audit_row AFTER INSERT ON ch4_compat.orders
            FOR EACH ROW EXECUTE FUNCTION ch4_compat.log_order();"""),
        ("ALTER TRIGGER RENAME", """
            ALTER TRIGGER orders_audit_row ON ch4_compat.orders RENAME TO orders_history;"""),
        ("COMMENT ON TRIGGER", """
            COMMENT ON TRIGGER orders_history ON ch4_compat.orders IS 'Audit trail';"""),
        ("ALTER TABLE DISABLE TRIGGER (one)", """
            ALTER TABLE ch4_compat.orders DISABLE TRIGGER orders_history;"""),
        ("ALTER TABLE ENABLE TRIGGER USER", """
            ALTER TABLE ch4_compat.orders ENABLE TRIGGER USER;"""),
        ("ALTER TABLE ENABLE TRIGGER ALL (no foreign keys)", """
            ALTER TABLE ch4_compat.products ENABLE TRIGGER ALL;"""),
        ("pg_get_triggerdef()", """
            SELECT pg_get_triggerdef(oid) FROM pg_trigger WHERE tgname = 'orders_history';"""),
        ("DROP TRIGGER", """
            DROP TRIGGER orders_history ON ch4_compat.orders;"""),
        # Leave no triggers behind for the DML tests that follow
        ("DROP FUNCTION ... CASCADE (statement trigger)", """
            DROP FUNCTION ch4_compat.log_statement() CASCADE;"""),
        ("DROP FUNCTION ... CASCADE (BEFORE trigger)", """
            DROP FUNCTION ch4_compat.round_total() CASCADE;"""),
        ("ALTER TABLE DISABLE TRIGGER USER", """
            ALTER TABLE ch4_compat.orders DISABLE TRIGGER USER;"""),
    ]
    run(supported_triggers, expected_pass=True)

    # =========================================================================
    section("DML/QUERY — SUPPORTED (expected to succeed)")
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
        ("INSERT into IDENTITY column", """
            INSERT INTO ch4_compat.cases (note) VALUES ('first') RETURNING case_no;"""),
        ("nextval() on sequence", """
            SELECT nextval('ch4_compat.fast_seq');"""),
        ("INSERT jsonb", """
            INSERT INTO ch4_compat.docs (doc) VALUES ('{"color": "blue", "size": 3}');"""),
        ("jsonb operators on stored column", """
            SELECT doc->>'color', doc @> '{"size": 3}' FROM ch4_compat.docs;"""),
        ("UPDATE with WHERE", """
            UPDATE ch4_compat.users SET name = 'Test' WHERE email = 'test@example.com';"""),
        ("UPDATE primary key column", """
            UPDATE ch4_compat.products SET id = gen_random_uuid() WHERE sku = 'WDG-001';"""),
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
        ("SELECT FOR UPDATE (equality)", """
            SELECT * FROM ch4_compat.users
            WHERE email = 'test@example.com' FOR UPDATE;"""),
        ("SELECT FOR UPDATE (range scan)", """
            SELECT * FROM ch4_compat.users WHERE created_at > '2020-01-01' FOR UPDATE;"""),
        ("SELECT FOR UPDATE (multi-table)", """
            SELECT u.* FROM ch4_compat.users u
            JOIN ch4_compat.orders o ON true FOR UPDATE;"""),
        ("SELECT FOR UPDATE SKIP LOCKED", """
            SELECT * FROM ch4_compat.users WHERE created_at > '2020-01-01' FOR UPDATE SKIP LOCKED;"""),
        ("SELECT FOR UPDATE NOWAIT", """
            SELECT * FROM ch4_compat.users WHERE created_at > '2020-01-01' FOR UPDATE NOWAIT;"""),
        ("SELECT FOR KEY SHARE", """
            SELECT * FROM ch4_compat.users WHERE email = 'test@example.com' FOR KEY SHARE;"""),
        ("TABLE command", """
            TABLE ch4_compat.users;"""),
        ("VALUES as standalone", """
            VALUES (1, 'a'), (2, 'b');"""),
        ("EXPLAIN", """
            EXPLAIN SELECT * FROM ch4_compat.users;"""),
        ("EXPLAIN ANALYZE VERBOSE", """
            EXPLAIN ANALYZE VERBOSE SELECT * FROM ch4_compat.users;"""),
        ("ANALYZE table", """
            ANALYZE ch4_compat.users;"""),
        ("sys.jobs (async DDL tracking)", """
            SELECT job_id, status FROM sys.jobs LIMIT 5;"""),
        ("SET CONSTRAINTS ALL DEFERRED", """
            SET CONSTRAINTS ALL DEFERRED;"""),
    ]
    run(supported_dml, expected_pass=True)

    # COPY can't go through cursor.execute() in psycopg2 (the driver refuses it
    # before DSQL sees it), so test it with copy_expert().
    print()
    print("  COPY over the client connection (copy_expert):")
    for name, sql, buf in [
        ("COPY FROM STDIN", "COPY ch4_compat.orders (user_id, total) FROM STDIN WITH (FORMAT csv)",
         io.StringIO(",1.00\n,2.00\n")),
        ("COPY TO STDOUT", "COPY ch4_compat.orders TO STDOUT WITH (FORMAT csv)", io.StringIO()),
    ]:
        try:
            cur.copy_expert(sql, buf)
            ok, msg = True, "accepted"
        except Exception as e:
            conn.rollback()
            cur.execute(f"SET search_path TO {SCHEMA};")
            ok, msg = False, error_message(e)
        if report(name, ok, msg, expected_pass=True):
            total_pass += 1
        else:
            total_fail += 1

    # =========================================================================
    section("EXTENSIONS — UNSUPPORTED (expected to fail)")
    # =========================================================================

    cur.execute("SELECT count(*) AS n FROM pg_available_extensions;")
    print(f"  pg_available_extensions rows: {cur.fetchone()['n']}")
    cur.execute("SELECT string_agg(extname, ', ') AS names FROM pg_extension;")
    print(f"  pg_extension (installed):     {cur.fetchone()['names']}")
    extensions = ["pg_trgm", "btree_gist", "pgcrypto", "uuid-ossp", "vector",
                  "postgis", "pg_stat_statements", "hstore", "citext", "pg_partman", "pg_cron"]
    run([(f"CREATE EXTENSION {ext}", f'CREATE EXTENSION IF NOT EXISTS "{ext}";')
         for ext in extensions], expected_pass=False)

    # =========================================================================
    section("DDL — UNSUPPORTED (expected to fail)")
    # =========================================================================

    unsupported_ddl = [
        # --- Index ---
        ("CREATE INDEX (synchronous, no ASYNC)", """
            CREATE INDEX idx_sync ON ch4_compat.users (name);"""),
        ("CREATE INDEX ASYNC USING gin", """
            CREATE INDEX ASYNC idx_docs_gin ON ch4_compat.docs USING gin (doc);"""),
        ("CREATE INDEX ASYNC with DESC key", """
            CREATE INDEX ASYNC idx_users_created_desc ON ch4_compat.users (created_at DESC);"""),
        ("CREATE INDEX ASYNC on jsonb column", """
            CREATE INDEX ASYNC idx_docs_doc ON ch4_compat.docs (doc);"""),
        # --- Sequences / identity ---
        ("CREATE SEQUENCE without CACHE", """
            CREATE SEQUENCE ch4_compat.no_cache_seq;"""),
        ("CREATE SEQUENCE CACHE 100", """
            CREATE SEQUENCE ch4_compat.small_cache_seq CACHE 100;"""),
        ("IDENTITY on integer column", """
            CREATE TABLE ch4_compat.int_ident (
                id int GENERATED ALWAYS AS IDENTITY (CACHE 1) PRIMARY KEY);"""),
        ("SERIAL / BIGSERIAL column", """
            CREATE TABLE ch4_compat.serial_test (id bigserial PRIMARY KEY, val text);"""),
        # --- Constraints added without NOT VALID ---
        ("ALTER TABLE ADD CHECK (without NOT VALID)", """
            ALTER TABLE ch4_compat.products ADD CONSTRAINT chk_price2 CHECK (price < 100000);"""),
        ("ALTER TABLE ADD FOREIGN KEY (without NOT VALID)", """
            ALTER TABLE ch4_compat.orders ADD CONSTRAINT fk_orders_user2
            FOREIGN KEY (user_id) REFERENCES ch4_compat.users(id);"""),
        ("ALTER TABLE VALIDATE CONSTRAINT (without ASYNC)", """
            ALTER TABLE ch4_compat.orders VALIDATE CONSTRAINT fk_orders_user;"""),
        # --- ADD COLUMN with inline constraint ---
        ("ALTER TABLE ADD COLUMN ... DEFAULT", """
            ALTER TABLE ch4_compat.products ADD COLUMN color text DEFAULT 'red';"""),
        ("ALTER TABLE ADD COLUMN ... NOT NULL", """
            ALTER TABLE ch4_compat.products ADD COLUMN weight int NOT NULL;"""),
        # --- Functions/Procedures/Triggers ---
        # As in PostgreSQL, ALL includes the system triggers behind foreign keys
        ("ALTER TABLE ENABLE TRIGGER ALL (foreign key)", """
            ALTER TABLE ch4_compat.orders ENABLE TRIGGER ALL;"""),
        ("CREATE TRIGGER ... TRUNCATE", """
            CREATE TRIGGER orders_truncate AFTER TRUNCATE ON ch4_compat.orders
            FOR EACH STATEMENT EXECUTE FUNCTION ch4_compat.log_order();"""),
        ("CREATE AGGREGATE", """
            CREATE AGGREGATE ch4_compat.my_sum(integer) (
                SFUNC = int4pl, STYPE = integer, INITCOND = '0'
            );"""),
        # --- Types ---
        ("CREATE TYPE (enum)", """
            CREATE TYPE ch4_compat.status AS ENUM ('active', 'inactive');"""),
        ("CREATE TYPE (composite)", """
            CREATE TYPE ch4_compat.address AS (street text, city text, zip text);"""),
        # --- Table features ---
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
        ("ALTER TABLE SET NOT NULL", """
            ALTER TABLE ch4_compat.products ALTER COLUMN price SET NOT NULL;"""),
        ("ALTER TABLE ADD EXCLUDE constraint", """
            ALTER TABLE ch4_compat.products ADD EXCLUDE USING btree (name WITH =);"""),
        ("ALTER TABLE SET STATISTICS", """
            ALTER TABLE ch4_compat.products ALTER COLUMN name SET STATISTICS 100;"""),
        ("ALTER TABLE SET COMPRESSION", """
            ALTER TABLE ch4_compat.products ALTER COLUMN name SET COMPRESSION pglz;"""),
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
        # --- Replication ---
        ("CREATE PUBLICATION", """
            CREATE PUBLICATION ch4_compat_pub FOR ALL TABLES;"""),
        ("CREATE SUBSCRIPTION", """
            CREATE SUBSCRIPTION ch4_compat_sub
            CONNECTION 'host=localhost' PUBLICATION ch4_compat_pub;"""),
        # --- Event triggers ---
        ("CREATE EVENT TRIGGER", """
            CREATE EVENT TRIGGER ch4_compat_evt ON ddl_command_start
            EXECUTE FUNCTION ch4_compat.log_order();"""),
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
    run(unsupported_ddl, expected_pass=False)

    # =========================================================================
    section("DML/QUERY — UNSUPPORTED (expected to fail)")
    # =========================================================================

    unsupported_dml = [
        # --- MERGE (PG 15+) ---
        ("MERGE", """
            MERGE INTO ch4_compat.orders t USING ch4_compat.users s ON t.user_id = s.id
            WHEN MATCHED THEN UPDATE SET total = 0
            WHEN NOT MATCHED THEN INSERT (user_id) VALUES (s.id);"""),
        # --- Pub/Sub ---
        ("LISTEN", """
            LISTEN ch4_compat_events;"""),
        ("NOTIFY", """
            NOTIFY ch4_compat_events, 'hello';"""),
        # --- COPY to/from a server file ---
        ("COPY TO server file", """
            COPY ch4_compat.users TO '/tmp/users.csv';"""),
        ("COPY FROM server file", """
            COPY ch4_compat.users FROM '/tmp/users.csv';"""),
        # --- Table operations ---
        ("TRUNCATE", """
            TRUNCATE ch4_compat.products;"""),
        # --- Maintenance ---
        ("VACUUM", """
            VACUUM ch4_compat.users;"""),
        ("VACUUM FULL", """
            VACUUM FULL ch4_compat.users;"""),
        ("CLUSTER table", """
            CLUSTER ch4_compat.users;"""),
        ("REINDEX", """
            REINDEX TABLE ch4_compat.users;"""),
        # SAVEPOINT, DECLARE CURSOR, and LOCK TABLE only work inside a transaction
        # block, so dsql_compat_transactions.py tests them.
        # --- Prepared statements ---
        ("PREPARE statement", """
            PREPARE user_query AS SELECT * FROM ch4_compat.users WHERE email = $1;"""),
        # --- PL/pgSQL features DSQL doesn't support ---
        ("PL/pgSQL EXCEPTION block", """
            DO $$
            BEGIN
                RAISE EXCEPTION 'trapped';
            EXCEPTION WHEN raise_exception THEN NULL;
            END $$;"""),
        ("PL/pgSQL explicit cursor", """
            DO $$
            DECLARE c CURSOR FOR SELECT id FROM ch4_compat.users;
            BEGIN
                OPEN c;
                CLOSE c;
            END $$;"""),
        ("PL/pgSQL RAISE LOG", """
            DO $$ BEGIN RAISE LOG 'hello'; END $$;"""),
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
        # --- Locking clauses DSQL doesn't support ---
        ("SELECT FOR SHARE", """
            SELECT * FROM ch4_compat.users WHERE email = 'test@example.com' FOR SHARE;"""),
        ("SELECT FOR NO KEY UPDATE", """
            SELECT * FROM ch4_compat.users WHERE email = 'test@example.com' FOR NO KEY UPDATE;"""),
    ]
    run(unsupported_dml, expected_pass=False)

    # =========================================================================
    section("SUMMARY")
    # =========================================================================
    total = total_pass + total_fail
    print(f"  Total tests:  {total}")
    print(f"  As expected:  {total_pass}")
    print(f"  Unexpected:   {total_fail}")

    if total_fail > 0:
        print(f"\n  ⚠️  {total_fail} CHANGE(S) DETECTED — review results above")
    else:
        print("\n  ✓ All features behaving as expected")

    print()
    drop_schema(cur, conn, SCHEMA)
    try:
        cur.execute("DROP ROLE IF EXISTS ch4_compat_reader;")
    except Exception:
        conn.rollback()

    cur.close()
    conn.close()


if __name__ == "__main__":
    main()
