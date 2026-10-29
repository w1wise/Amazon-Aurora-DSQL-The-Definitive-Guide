#!/usr/bin/env python3
"""Amazon Aurora DSQL: The Definitive Guide, by Wendy L. Wise

Chapter 5: Schema Design for DSQL — Code Examples Test Suite

Tests the SQL and Python patterns from Chapter 5 against a live DSQL cluster:
primary keys and identity columns, async/partial/expression/covering indexes
(including EXPLAIN checks that the planner uses them), native foreign keys
and application-level integrity patterns, migration rules, and the complete
e-commerce schema from "Putting It All Together".

Usage:
    1. python create_cluster.py --region us-east-1
    2. python ch05_schema_design.py --cluster-id <id-from-step-1>
    3. python delete_cluster.py --cluster-id <id-from-step-1>
"""
import argparse
import time
import uuid

import psycopg2

from dsql_helper import connect, drop_schema, error_message, report, run_sql, run_tests

SCHEMA = "ch5_test"


class Suite:
    """Tracks results across sections."""

    def __init__(self, cur, conn):
        self.cur, self.conn = cur, conn
        self.passed = self.failed = 0

    def section(self, title):
        print("\n" + "=" * 60)
        print(title)
        print("=" * 60)

    def sub(self, title):
        print(f"\n  --- {title} ---")

    def tests(self, tests, expected_pass):
        p, f = run_tests(self.cur, self.conn, tests, expected_pass, schema=SCHEMA)
        self.passed += p
        self.failed += f

    def check(self, name, ok, msg="", expected_pass=True):
        if report(name, ok, msg, expected_pass):
            self.passed += 1
        else:
            self.failed += 1

    def fetch(self, sql, params=None):
        """Run a query (retrying schema conflicts) and return its rows."""
        for attempt in range(5):
            try:
                self.cur.execute(sql, params)
                return self.cur.fetchall() if self.cur.description else []
            except psycopg2.Error as e:
                self.conn.rollback()
                if "OC001" in error_message(e) and attempt < 4:
                    time.sleep(0.5)
                    continue
                raise

    def wait_for(self, job_rows):
        """CALL sys.wait_for_job for a CREATE INDEX ASYNC / VALIDATE result."""
        job_id = job_rows[0]["job_id"]
        rows = self.fetch("CALL sys.wait_for_job(%s);", (job_id,))
        return job_id, rows[0]["succeeded"]

    def plan(self, sql):
        return "\n".join(r["QUERY PLAN"] for r in self.fetch("EXPLAIN " + sql))

    def expect_plan(self, name, sql, must_contain):
        text = self.plan(sql)
        first = text.splitlines()[0]
        self.check(name, must_contain in text, f"plan was: {first}")
        print(f"               plan: {first.strip()[:80]}")


def test_primary_keys(s):
    s.section("PRIMARY KEY STRATEGY")

    s.sub("Sequential IDs work, but need bigint and an explicit CACHE")
    s.tests([
        ("IDENTITY with CACHE 65536", """
            CREATE TABLE ch5_test.orders_seq (
                id BIGINT GENERATED ALWAYS AS IDENTITY (CACHE 65536) PRIMARY KEY,
                customer_id BIGINT NOT NULL,
                total NUMERIC(10,2),
                created_at TIMESTAMPTZ DEFAULT now()
            );"""),
        ("INSERT into IDENTITY table", """
            INSERT INTO ch5_test.orders_seq (customer_id, total) VALUES (1, 9.99);"""),
    ], expected_pass=True)
    s.tests([
        ("IDENTITY without CACHE", """
            CREATE TABLE ch5_test.no_cache (id BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY);"""),
        ("IDENTITY on integer column", """
            CREATE TABLE ch5_test.int_ident (id INT GENERATED ALWAYS AS IDENTITY (CACHE 1) PRIMARY KEY);"""),
        ("SERIAL column", """
            CREATE TABLE ch5_test.serial_test (id SERIAL PRIMARY KEY);"""),
        ("CREATE SEQUENCE CACHE 100", """
            CREATE SEQUENCE ch5_test.small_cache CACHE 100;"""),
        ("uuidv7() (PostgreSQL 18 function)", """
            SELECT uuidv7();"""),
    ], expected_pass=False)

    s.sub("UUID primary keys (recommended)")
    s.tests([
        ("CREATE TABLE with UUID PK and gen_random_uuid()", """
            CREATE TABLE ch5_test.orders (
                id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
                customer_id UUID NOT NULL,
                status TEXT NOT NULL DEFAULT 'pending',
                total NUMERIC(10,2),
                created_at TIMESTAMPTZ DEFAULT now(),
                updated_at TIMESTAMPTZ DEFAULT now()
            );"""),
        ("INSERT with gen_random_uuid() default", """
            INSERT INTO ch5_test.orders (customer_id, total)
            VALUES (gen_random_uuid(), 49.99) RETURNING id;"""),
        ("UPDATE a primary key value", """
            UPDATE ch5_test.orders SET id = gen_random_uuid() WHERE total = 49.99;"""),
    ], expected_pass=True)

    s.sub("Composite and natural keys")
    s.tests([
        ("Composite PK (UUID + INT)", """
            CREATE TABLE ch5_test.order_items_composite (
                order_id UUID,
                item_number INT,
                product_id UUID NOT NULL,
                quantity INT NOT NULL,
                PRIMARY KEY (order_id, item_number)
            );"""),
        ("TEXT natural key (email)", """
            CREATE TABLE ch5_test.users (
                email TEXT PRIMARY KEY,
                name TEXT NOT NULL,
                created_at TIMESTAMPTZ DEFAULT now()
            );"""),
        ("INSERT with natural key", """
            INSERT INTO ch5_test.users (email, name) VALUES ('Lauren@Example.com', 'Lauren');"""),
    ], expected_pass=True)
    s.tests([
        ("Primary key with 9 columns (max is 8)", """
            CREATE TABLE ch5_test.wide_pk (a int, b int, c int, d int, e int, f int, g int, h int, i int,
                PRIMARY KEY (a, b, c, d, e, f, g, h, i));"""),
    ], expected_pass=False)


def test_indexes(s):
    s.section("INDEX DESIGN")

    # Enough rows, with a selective 'pending' subset, for the planner to prefer indexes
    s.fetch("""CREATE TABLE ch5_test.idx_orders (
        id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
        customer_id UUID NOT NULL,
        status TEXT NOT NULL,
        email TEXT NOT NULL,
        total NUMERIC(10,2),
        payload JSONB,
        note TEXT,
        created_at TIMESTAMPTZ DEFAULT now()
    );""")
    for batch in range(4):
        lo, hi = batch * 2500 + 1, (batch + 1) * 2500
        s.fetch(f"""INSERT INTO ch5_test.idx_orders (customer_id, status, email, total, payload, note)
            SELECT gen_random_uuid(),
                   CASE WHEN g % 200 = 0 THEN 'pending' ELSE 'shipped' END,
                   'User' || g || '@Example.com', g,
                   jsonb_build_object('source', CASE WHEN g % 200 = 1 THEN 'kiosk' ELSE 'web' END),
                   repeat('n', 200)
            FROM generate_series({lo}, {hi}) g;""")

    s.sub("CREATE INDEX ASYNC, sys.jobs, and CALL sys.wait_for_job")
    rows = s.fetch("CREATE INDEX ASYNC idx_io_customer ON ch5_test.idx_orders (customer_id, created_at);")
    s.check("CREATE INDEX ASYNC returns a job_id", bool(rows and rows[0].get("job_id")))
    job = s.fetch("SELECT job_type, status FROM sys.jobs WHERE job_id = %s;", (rows[0]["job_id"],))
    s.check("sys.jobs reports job_type INDEX_BUILD", job and job[0]["job_type"] == "INDEX_BUILD",
            f"got {job}")
    _, ok = s.wait_for(rows)
    s.check("CALL sys.wait_for_job succeeds", ok)
    s.tests([("SELECT sys.wait_for_job (it's a procedure)",
              f"SELECT sys.wait_for_job('{rows[0]['job_id']}');")], expected_pass=False)
    s.tests([
        ("CREATE INDEX ASYNC IF NOT EXISTS (re-run is a no-op)", """
            CREATE INDEX ASYNC IF NOT EXISTS idx_io_customer ON ch5_test.idx_orders (customer_id, created_at);"""),
        ("pg_index validity query", """
            SELECT relname AS index_name, indisvalid AS is_valid
            FROM pg_index, pg_class
            WHERE pg_class.oid = indexrelid AND indrelid = 'ch5_test.idx_orders'::regclass;"""),
    ], expected_pass=True)

    s.sub("Covering, partial, and expression indexes (checked with EXPLAIN)")
    s.wait_for(s.fetch("CREATE INDEX ASYNC idx_io_status_cov ON ch5_test.idx_orders (status) INCLUDE (id, total);"))
    s.wait_for(s.fetch("""CREATE INDEX ASYNC idx_io_pending ON ch5_test.idx_orders (created_at)
                          INCLUDE (total) WHERE status = 'pending';"""))
    s.wait_for(s.fetch("CREATE INDEX ASYNC idx_io_email_lower ON ch5_test.idx_orders ((lower(email)));"))
    s.wait_for(s.fetch("CREATE INDEX ASYNC idx_io_source ON ch5_test.idx_orders ((payload->>'source'));"))
    s.fetch("ANALYZE ch5_test.idx_orders;")

    s.expect_plan("Covering index gives an Index Only Scan",
                  "SELECT id, status, total FROM ch5_test.idx_orders WHERE status = 'pending'",
                  "Index Only Scan using idx_io_status_cov")
    s.expect_plan("Partial index used when the query implies its predicate",
                  "SELECT created_at, total FROM ch5_test.idx_orders "
                  "WHERE status = 'pending' AND created_at > now() - interval '1 day'",
                  "idx_io_pending")
    s.expect_plan("Expression index used for lower(email)",
                  "SELECT id FROM ch5_test.idx_orders WHERE lower(email) = 'user5@example.com'",
                  "idx_io_email_lower")
    s.expect_plan("Expression index used for a jsonb field",
                  "SELECT id FROM ch5_test.idx_orders WHERE payload->>'source' = 'kiosk'",
                  "idx_io_source")

    s.sub("Unsupported index features (expected to fail)")
    s.tests([
        ("CREATE INDEX without ASYNC", "CREATE INDEX idx_sync ON ch5_test.idx_orders (status);"),
        ("CREATE INDEX ASYNC USING gin", "CREATE INDEX ASYNC idx_gin ON ch5_test.idx_orders USING gin (payload);"),
        ("Index directly on a jsonb column", "CREATE INDEX ASYNC idx_jsonb ON ch5_test.idx_orders (payload);"),
        ("DESC on an index key column", "CREATE INDEX ASYNC idx_desc ON ch5_test.idx_orders (created_at DESC);"),
        ("Expression as an INCLUDE column", """
            CREATE INDEX ASYNC idx_incl_expr ON ch5_test.idx_orders (status) INCLUDE ((lower(email)));"""),
        ("Expression index with a non-immutable function", """
            CREATE INDEX ASYNC idx_now ON ch5_test.idx_orders ((created_at > now()));"""),
    ], expected_pass=False)


def test_referential_integrity(s):
    s.section("REFERENTIAL INTEGRITY")

    s.fetch("""CREATE TABLE ch5_test.products (
        id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
        sku TEXT NOT NULL, name TEXT NOT NULL, price NUMERIC(10,2) NOT NULL);""")
    s.fetch("""CREATE TABLE ch5_test.order_items (
        id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
        order_id UUID NOT NULL, product_id UUID NOT NULL,
        quantity INT NOT NULL, unit_price NUMERIC(10,2) NOT NULL);""")
    order_id = str(s.fetch("""INSERT INTO ch5_test.orders (customer_id, total)
                              VALUES (gen_random_uuid(), 25.00) RETURNING id;""")[0]["id"])
    product_id = str(s.fetch("""INSERT INTO ch5_test.products (sku, name, price)
                                VALUES ('TEST-001', 'Test Product', 19.99) RETURNING id;""")[0]["id"])

    s.sub("Native foreign keys on an existing table: NOT VALID, then ASYNC VALIDATE")
    s.tests([("ADD FOREIGN KEY ... NOT VALID", """
        ALTER TABLE ch5_test.order_items ADD CONSTRAINT fk_items_product
        FOREIGN KEY (product_id) REFERENCES ch5_test.products NOT VALID;""")], expected_pass=True)
    rows = s.fetch("ALTER TABLE ASYNC ch5_test.order_items VALIDATE CONSTRAINT fk_items_product;")
    _, ok = s.wait_for(rows)
    s.check("ALTER TABLE ASYNC VALIDATE CONSTRAINT completes", ok)
    s.tests([("INSERT referencing a missing product", f"""
        INSERT INTO ch5_test.order_items (order_id, product_id, quantity, unit_price)
        VALUES ('{order_id}', '{uuid.uuid4()}', 1, 1.00);""")], expected_pass=False)

    s.sub("Pattern 1: Application-level validation in one transaction")
    conn, cur = s.conn, s.cur
    for attempt in range(5):
        try:
            cur.execute("BEGIN;")
            cur.execute("SELECT id FROM ch5_test.orders WHERE id = %s;", (order_id,))
            order_ok = cur.fetchone() is not None
            cur.execute("SELECT id FROM ch5_test.products WHERE id = %s;", (product_id,))
            product_ok = cur.fetchone() is not None
            if order_ok and product_ok:
                cur.execute("""INSERT INTO ch5_test.order_items (order_id, product_id, quantity, unit_price)
                               VALUES (%s, %s, 2, 19.99);""", (order_id, product_id))
            cur.execute("COMMIT;")
            s.check("Checks and insert committed together", order_ok and product_ok)
            break
        except psycopg2.errors.SerializationFailure:
            cur.execute("ROLLBACK;")
            time.sleep(0.1 * 2 ** attempt)
    missing = s.fetch("SELECT id FROM ch5_test.orders WHERE id = %s;", (str(uuid.uuid4()),))
    s.check("Non-existent parent detected", not missing)

    s.sub("Pattern 2: Soft deletes")
    s.tests([
        ("ALTER TABLE ADD COLUMN deleted_at", "ALTER TABLE ch5_test.orders ADD COLUMN deleted_at TIMESTAMPTZ;"),
        ("Soft delete (UPDATE SET deleted_at)",
         f"UPDATE ch5_test.orders SET deleted_at = now() WHERE id = '{order_id}';"),
        ("Query filtering soft-deleted rows",
         "SELECT * FROM ch5_test.orders WHERE deleted_at IS NULL;"),
        ("Partial index on live rows", """
            CREATE INDEX ASYNC idx_orders_live ON ch5_test.orders (customer_id) WHERE deleted_at IS NULL;"""),
    ], expected_pass=True)

    s.sub("Pattern 3: Orphan detection")
    s.tests([("LEFT JOIN orphan detection query", """
        SELECT oi.order_id, oi.id
        FROM ch5_test.order_items oi
        LEFT JOIN ch5_test.orders o ON o.id = oi.order_id
        WHERE o.id IS NULL;""")], expected_pass=True)

    s.sub("Pattern 4: Bounded cascade delete in one transaction")
    cascade_id = str(s.fetch("""INSERT INTO ch5_test.orders (customer_id, total)
                                VALUES (gen_random_uuid(), 100.00) RETURNING id;""")[0]["id"])
    s.fetch("""INSERT INTO ch5_test.order_items (order_id, product_id, quantity, unit_price)
               VALUES (%s, %s, 5, 19.99);""", (cascade_id, product_id))
    ok, msg = True, ""
    try:
        cur.execute("BEGIN;")
        cur.execute("DELETE FROM ch5_test.order_items WHERE order_id = %s;", (cascade_id,))
        cur.execute("DELETE FROM ch5_test.orders WHERE id = %s;", (cascade_id,))
        cur.execute("COMMIT;")
    except psycopg2.Error as e:
        cur.execute("ROLLBACK;")
        ok, msg = False, error_message(e)
    s.check("Delete children then parent", ok, msg)


def test_migrations(s):
    s.section("SCHEMA MIGRATIONS")

    s.sub("Idempotent DDL")
    s.tests([
        ("CREATE TABLE IF NOT EXISTS (existing table)", """
            CREATE TABLE IF NOT EXISTS ch5_test.orders (
                id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
                customer_id UUID NOT NULL, total NUMERIC(10,2));"""),
        ("CREATE INDEX ASYNC IF NOT EXISTS", """
            CREATE INDEX ASYNC IF NOT EXISTS idx_orders_customer ON ch5_test.orders (customer_id);"""),
    ], expected_pass=True)

    s.sub("Adding columns and defaults")
    s.tests([
        ("ADD COLUMN (type only)", "ALTER TABLE ch5_test.orders ADD COLUMN channel TEXT;"),
        ("ALTER COLUMN SET DEFAULT (separate statement)",
         "ALTER TABLE ch5_test.orders ALTER COLUMN channel SET DEFAULT 'web';"),
        ("CHECK (col IS NOT NULL) NOT VALID", """
            ALTER TABLE ch5_test.orders ADD CONSTRAINT chk_channel CHECK (channel IS NOT NULL) NOT VALID;"""),
        ("DROP COLUMN", "ALTER TABLE ch5_test.orders DROP COLUMN updated_at;"),
    ], expected_pass=True)
    s.tests([
        ("ADD COLUMN ... DEFAULT inline", "ALTER TABLE ch5_test.orders ADD COLUMN region TEXT DEFAULT 'us';"),
        ("ADD COLUMN ... NOT NULL inline", "ALTER TABLE ch5_test.orders ADD COLUMN region TEXT NOT NULL;"),
        ("ALTER COLUMN SET NOT NULL", "ALTER TABLE ch5_test.orders ALTER COLUMN channel SET NOT NULL;"),
        ("ALTER COLUMN TYPE", "ALTER TABLE ch5_test.orders ALTER COLUMN channel TYPE varchar(20);"),
        ("ADD CHECK without NOT VALID", """
            ALTER TABLE ch5_test.orders ADD CONSTRAINT chk_total CHECK (total >= 0);"""),
        ("TRUNCATE", "TRUNCATE ch5_test.users;"),
    ], expected_pass=False)

    s.sub("Batched backfill (stays under the 3,000-row limit)")
    s.fetch("""CREATE TABLE ch5_test.backfill (
        id UUID PRIMARY KEY DEFAULT gen_random_uuid(), total NUMERIC(10,2));""")
    for _ in range(2):   # 3,500 rows, inserted in two transactions
        s.fetch("INSERT INTO ch5_test.backfill (total) SELECT g FROM generate_series(1, 1750) g;")
    s.fetch("ALTER TABLE ch5_test.backfill ADD COLUMN region TEXT;")
    s.tests([("Backfill all 3,500 rows in one statement",
              "UPDATE ch5_test.backfill SET region = 'us';")], expected_pass=False)
    total = 0
    try:
        while True:
            rows = s.fetch("""
                UPDATE ch5_test.backfill SET region = 'us'
                WHERE id IN (SELECT id FROM ch5_test.backfill WHERE region IS NULL LIMIT 1000)
                RETURNING id;""")
            if not rows:
                break
            total += len(rows)
        s.check(f"Backfill in batches of 1,000 ({total} rows)", total == 3500, f"updated {total}")
    except psycopg2.Error as e:
        s.check("Backfill in batches of 1,000", False, error_message(e))

    s.sub("Waiting for async jobs")
    pending = s.fetch("SELECT count(*) AS n FROM sys.jobs WHERE status IN ('submitted', 'processing');")
    s.check("sys.jobs pending-job query", pending is not None)


SHOP_SCHEMA = [
    "CREATE SCHEMA ch5_shop",
    """CREATE TABLE ch5_shop.customers (
        id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
        email TEXT NOT NULL,
        name TEXT NOT NULL,
        created_at TIMESTAMPTZ DEFAULT now())""",
    "CREATE UNIQUE INDEX ASYNC idx_customers_email ON ch5_shop.customers ((lower(email)))",
    """CREATE TABLE ch5_shop.products (
        id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
        sku TEXT NOT NULL,
        name TEXT NOT NULL,
        price NUMERIC(10,2) NOT NULL,
        active BOOLEAN DEFAULT true)""",
    "CREATE UNIQUE INDEX ASYNC idx_products_sku ON ch5_shop.products (sku)",
    """CREATE TABLE ch5_shop.orders (
        id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
        customer_id UUID NOT NULL REFERENCES ch5_shop.customers ON DELETE RESTRICT,
        status TEXT NOT NULL DEFAULT 'pending',
        total NUMERIC(10,2),
        created_at TIMESTAMPTZ DEFAULT now(),
        updated_at TIMESTAMPTZ DEFAULT now())""",
    "CREATE INDEX ASYNC idx_orders_customer ON ch5_shop.orders (customer_id, created_at)",
    """CREATE INDEX ASYNC idx_orders_open
        ON ch5_shop.orders (created_at) INCLUDE (id, customer_id, total)
        WHERE status IN ('pending', 'processing')""",
    """CREATE TABLE ch5_shop.order_items (
        order_id UUID NOT NULL REFERENCES ch5_shop.orders ON DELETE CASCADE,
        item_number INT NOT NULL,
        product_id UUID NOT NULL REFERENCES ch5_shop.products ON DELETE RESTRICT,
        quantity INT NOT NULL CHECK (quantity > 0),
        unit_price NUMERIC(10,2) NOT NULL,
        PRIMARY KEY (order_id, item_number))""",
    """CREATE TABLE ch5_shop.order_events (
        id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
        order_id UUID NOT NULL,
        event_type TEXT NOT NULL,
        payload JSONB,
        created_at TIMESTAMPTZ DEFAULT now())""",
    "CREATE INDEX ASYNC idx_order_events_order ON ch5_shop.order_events (order_id, created_at)",
    "CREATE INDEX ASYNC idx_order_events_source ON ch5_shop.order_events ((payload->>'source'))",
]


def test_complete_schema(s):
    s.section("COMPLETE E-COMMERCE SCHEMA")
    s.fetch("DROP SCHEMA IF EXISTS ch5_shop CASCADE;")

    s.sub("Create every table and index (one DDL statement per transaction)")
    jobs = []
    for stmt in SHOP_SCHEMA:
        ok, msg = run_sql(s.cur, s.conn, stmt)
        s.check(" ".join(stmt.split())[:55], ok, msg)
        if ok and s.cur.description:
            jobs.append(s.cur.fetchall())
    s.check("All index builds succeed", all(s.wait_for(j)[1] for j in jobs))

    s.sub("End-to-end DML and constraint behavior")
    cid = s.fetch("""INSERT INTO ch5_shop.customers (email, name)
                     VALUES ('Leslie@Example.com', 'Leslie') RETURNING id;""")[0]["id"]
    pid = s.fetch("""INSERT INTO ch5_shop.products (sku, name, price)
                     VALUES ('WDG-001', 'Widget', 9.99) RETURNING id;""")[0]["id"]
    oid = s.fetch("""INSERT INTO ch5_shop.orders (customer_id, total)
                     VALUES (%s, 19.98) RETURNING id;""", (cid,))[0]["id"]
    s.tests([
        ("Insert order item", f"""
            INSERT INTO ch5_shop.order_items VALUES ('{oid}', 1, '{pid}', 2, 9.99);"""),
        ("Insert order event with jsonb payload", f"""
            INSERT INTO ch5_shop.order_events (order_id, event_type, payload)
            VALUES ('{oid}', 'created', '{{"source": "web"}}');"""),
    ], expected_pass=True)
    s.tests([
        ("Duplicate email, different case", """
            INSERT INTO ch5_shop.customers (email, name) VALUES ('leslie@example.com', 'Dup');"""),
        ("Order item with quantity 0", f"""
            INSERT INTO ch5_shop.order_items VALUES ('{oid}', 2, '{pid}', 0, 9.99);"""),
        ("Order for a missing customer", f"""
            INSERT INTO ch5_shop.orders (customer_id) VALUES ('{uuid.uuid4()}');"""),
        ("Delete a product that is still referenced", f"""
            DELETE FROM ch5_shop.products WHERE id = '{pid}';"""),
    ], expected_pass=False)

    s.fetch("ANALYZE ch5_shop.orders;")
    s.expect_plan("Open-orders dashboard uses the partial covering index",
                  "SELECT id, customer_id, total FROM ch5_shop.orders "
                  "WHERE status IN ('pending', 'processing') AND created_at > now() - interval '1 day'",
                  "idx_orders_open")
    s.tests([("Delete order cascades to its items", f"""
        DELETE FROM ch5_shop.orders WHERE id = '{oid}';""")], expected_pass=True)
    left = s.fetch("SELECT count(*) AS n FROM ch5_shop.order_items;")[0]["n"]
    s.check("Cascade removed the order items", left == 0, f"{left} items remain")


def main():
    parser = argparse.ArgumentParser(description="Test all Chapter 5 code examples against a live DSQL cluster")
    parser.add_argument("--cluster-id", required=True, help="DSQL cluster ID (create with create_cluster.py)")
    parser.add_argument("--region", default="us-east-1")
    args = parser.parse_args()

    conn = connect(args.cluster_id, args.region)
    conn.autocommit = True
    cur = conn.cursor()

    cur.execute("SELECT version();")
    print(f"DSQL Version: {cur.fetchone()['version']}")
    print("Chapter: 5 — Schema Design for DSQL")

    s = Suite(cur, conn)
    s.fetch(f"DROP SCHEMA IF EXISTS {SCHEMA} CASCADE;")
    s.fetch(f"CREATE SCHEMA {SCHEMA};")
    s.fetch(f"SET search_path TO {SCHEMA};")

    test_primary_keys(s)
    test_indexes(s)
    test_referential_integrity(s)
    test_migrations(s)
    test_complete_schema(s)

    s.section("CLEANUP")
    drop_schema(cur, conn, SCHEMA)
    drop_schema(cur, conn, "ch5_shop")

    s.section("SUMMARY")
    print(f"  Total tests: {s.passed + s.failed}")
    print(f"  As expected: {s.passed}")
    print(f"  Unexpected:  {s.failed}")
    if s.failed == 0:
        print("\n  ✓ All Chapter 5 code examples behaving as expected")
    else:
        print(f"\n  ⚠️  {s.failed} UNEXPECTED RESULTS — review above")

    cur.close()
    conn.close()


if __name__ == "__main__":
    main()
