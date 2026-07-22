#!/usr/bin/env python3
"""Amazon Aurora DSQL: The Definitive Guide, by Wendy L. Wise

Chapter 5: Schema Design for DSQL — Code Examples Test Suite

Tests all SQL and Python code examples from Chapter 5 against a live DSQL cluster.
Verifies that DDL, index creation, application-level referential integrity patterns,
schema migration patterns, and the complete e-commerce schema all work as documented.

Usage:
    1. python create_cluster.py --region us-east-1
    2. python ch05_schema_design.py --cluster-id <id-from-step-1>
    3. python delete_cluster.py --cluster-id <id-from-step-1>
"""
import argparse
import time
import uuid
import psycopg2
from dsql_helper import connect

MAX_OCC_RETRIES = 5
OCC_BACKOFF_BASE = 0.1  # seconds


def execute_with_retry(cur, conn, sql, params=None, max_retries=MAX_OCC_RETRIES):
    """Execute SQL with OCC retry logic for serialization failures (OC000/OC001)."""
    for attempt in range(max_retries):
        try:
            if params:
                cur.execute(sql, params)
            else:
                cur.execute(sql)
            return
        except psycopg2.errors.SerializationFailure:
            conn.rollback()
            if attempt < max_retries - 1:
                time.sleep(OCC_BACKOFF_BASE * (2 ** attempt))
            else:
                raise


def test_sql(cur, conn, sql, schema="ch5_test"):
    """Execute SQL and return (success, message). Retries on OCC conflicts."""
    for attempt in range(MAX_OCC_RETRIES):
        try:
            cur.execute(sql)
            return True, "accepted"
        except psycopg2.errors.SerializationFailure:
            conn.rollback()
            if attempt < MAX_OCC_RETRIES - 1:
                time.sleep(OCC_BACKOFF_BASE * (2 ** attempt))
                cur.execute(f"SET search_path TO {schema};")
                continue
            else:
                return False, "OCC conflict (max retries exceeded)"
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


def test_primary_key_strategy(cur, conn):
    """Test code examples from 'Primary Key Strategy' section."""
    print("=" * 60)
    print("PRIMARY KEY STRATEGY")
    print("=" * 60)

    # Sequential ID anti-pattern (expected to fail — GENERATED ALWAYS AS IDENTITY not supported)
    print("\n  --- Sequential IDs (anti-pattern, expected to fail) ---")
    unsupported = [
        ("GENERATED ALWAYS AS IDENTITY", """
            CREATE TABLE ch5_test.orders_serial (
                id BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
                customer_id BIGINT NOT NULL,
                total NUMERIC(10,2),
                created_at TIMESTAMPTZ DEFAULT now()
            );"""),
    ]
    p1, f1 = run_tests(cur, conn, unsupported, expected_pass=False)

    # UUID primary key (the correct pattern)
    print("\n  --- UUID primary keys (recommended) ---")
    supported = [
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
            VALUES (gen_random_uuid(), 49.99)
            RETURNING id;"""),
    ]
    p2, f2 = run_tests(cur, conn, supported, expected_pass=True)

    # Composite primary keys
    print("\n  --- Composite primary keys ---")
    composite = [
        ("CREATE TABLE order_items (UUID PK)", """
            CREATE TABLE ch5_test.order_items (
                id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
                order_id UUID NOT NULL,
                product_id UUID NOT NULL,
                quantity INT NOT NULL,
                unit_price NUMERIC(10,2) NOT NULL
            );"""),
        ("CREATE TABLE with composite PK (UUID + INT)", """
            CREATE TABLE ch5_test.order_items_composite (
                order_id UUID,
                item_number INT,
                product_id UUID NOT NULL,
                quantity INT NOT NULL,
                PRIMARY KEY (order_id, item_number)
            );"""),
    ]
    p3, f3 = run_tests(cur, conn, composite, expected_pass=True)

    # Natural keys
    print("\n  --- Natural keys ---")
    natural = [
        ("TEXT primary key (email)", """
            CREATE TABLE ch5_test.users (
                email TEXT PRIMARY KEY,
                name TEXT NOT NULL,
                created_at TIMESTAMPTZ DEFAULT now()
            );"""),
        ("INSERT with natural key", """
            INSERT INTO ch5_test.users (email, name)
            VALUES ('lauren@example.com', 'Lauren');"""),
    ]
    p4, f4 = run_tests(cur, conn, natural, expected_pass=True)

    total_pass = p1 + p2 + p3 + p4
    total_fail = f1 + f2 + f3 + f4
    return total_pass, total_fail


def test_index_design(cur, conn):
    """Test code examples from 'Index Design' section."""
    print("\n" + "=" * 60)
    print("INDEX DESIGN")
    print("=" * 60)

    # Need a products table for some index tests
    execute_with_retry(cur, conn, """
        CREATE TABLE ch5_test.products (
            id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
            sku TEXT NOT NULL,
            name TEXT NOT NULL,
            price NUMERIC(10,2) NOT NULL,
            active BOOLEAN DEFAULT true
        );""")

    print("\n  --- CREATE INDEX ASYNC ---")
    supported = [
        ("CREATE INDEX ASYNC (single column)", """
            CREATE INDEX ASYNC idx_orders_customer
                ON ch5_test.orders (customer_id);"""),
        ("CREATE INDEX ASYNC (covering with INCLUDE)", """
            CREATE INDEX ASYNC idx_orders_status_covering
                ON ch5_test.orders (status) INCLUDE (id, total);"""),
        ("CREATE INDEX ASYNC (multi-column)", """
            CREATE INDEX ASYNC idx_orders_cust_created
                ON ch5_test.orders (customer_id, created_at);"""),
        ("CREATE INDEX ASYNC (status)", """
            CREATE INDEX ASYNC idx_orders_status
                ON ch5_test.orders (status);"""),
        ("CREATE INDEX ASYNC (products sku)", """
            CREATE INDEX ASYNC idx_products_sku
                ON ch5_test.products (sku);"""),
    ]
    p1, f1 = run_tests(cur, conn, supported, expected_pass=True)

    # Check index build status (from monitoring example)
    print("\n  --- Index monitoring queries ---")
    monitoring = [
        ("Query pg_index for validity", """
            SELECT indexrelid, indisvalid
            FROM pg_index
            WHERE indrelid = 'ch5_test.orders'::regclass;"""),
        ("Query sys.jobs for CREATE_INDEX", """
            SELECT * FROM sys.jobs WHERE job_type = 'CREATE_INDEX';"""),
    ]
    p2, f2 = run_tests(cur, conn, monitoring, expected_pass=True)

    # Unsupported index types
    print("\n  --- Unsupported index features (expected to fail) ---")
    unsupported = [
        ("Partial index (WHERE clause)", """
            CREATE INDEX ASYNC idx_orders_pending
                ON ch5_test.orders (id) WHERE status = 'pending';"""),
        ("Expression index (lower())", """
            CREATE INDEX ASYNC idx_users_email_lower
                ON ch5_test.users (lower(email));"""),
    ]
    p3, f3 = run_tests(cur, conn, unsupported, expected_pass=False)

    # Workarounds for missing index types
    print("\n  --- Index workarounds ---")
    workarounds = [
        ("Queue table workaround for partial index", """
            CREATE TABLE ch5_test.pending_orders (
                order_id UUID PRIMARY KEY,
                queued_at TIMESTAMPTZ DEFAULT now()
            );"""),
        ("ALTER TABLE ADD COLUMN for expression index workaround", """
            ALTER TABLE ch5_test.users ADD COLUMN email_lower TEXT;"""),
        ("CREATE INDEX ASYNC on app-maintained column", """
            CREATE INDEX ASYNC idx_users_email_lower
                ON ch5_test.users (email_lower);"""),
    ]
    p4, f4 = run_tests(cur, conn, workarounds, expected_pass=True)

    total_pass = p1 + p2 + p3 + p4
    total_fail = f1 + f2 + f3 + f4
    return total_pass, total_fail


def test_referential_integrity_patterns(cur, conn):
    """Test code examples from 'Designing Without Foreign Keys' section."""
    print("\n" + "=" * 60)
    print("REFERENTIAL INTEGRITY PATTERNS")
    print("=" * 60)

    # Pattern 1: Application-level validation
    print("\n  --- Pattern 1: Application-level validation ---")

    # Seed data for validation tests
    execute_with_retry(cur, conn, """
        INSERT INTO ch5_test.orders (id, customer_id, total, status)
        VALUES (%s, %s, 25.00, 'pending')
        RETURNING id;
    """, (str(uuid.uuid4()), str(uuid.uuid4())))
    order_row = cur.fetchone()
    order_id = str(order_row['id'])

    execute_with_retry(cur, conn, """
        INSERT INTO ch5_test.products (id, sku, name, price)
        VALUES (%s, 'TEST-001', 'Test Product', 19.99)
        RETURNING id;
    """, (str(uuid.uuid4()),))
    product_row = cur.fetchone()
    product_id = str(product_row['id'])

    # Simulate the application-level validation pattern
    passed = 0
    failed = 0

    # Valid parent check + insert (with OCC retry on the whole transaction)
    conn.autocommit = False
    occ_success = False
    for attempt in range(MAX_OCC_RETRIES):
        try:
            cur.execute("SELECT id FROM ch5_test.orders WHERE id = %s;", (order_id,))
            order = cur.fetchone()
            assert order is not None, "Order should exist"

            cur.execute("SELECT id FROM ch5_test.products WHERE id = %s;", (product_id,))
            product = cur.fetchone()
            assert product is not None, "Product should exist"

            cur.execute("""
                INSERT INTO ch5_test.order_items (id, order_id, product_id, quantity, unit_price)
                VALUES (%s, %s, %s, 2, 19.99);
            """, (str(uuid.uuid4()), order_id, product_id))
            conn.commit()
            occ_success = True
            break
        except psycopg2.errors.SerializationFailure:
            conn.rollback()
            if attempt < MAX_OCC_RETRIES - 1:
                time.sleep(OCC_BACKOFF_BASE * (2 ** attempt))
            continue
        except Exception as e:
            conn.rollback()
            failed += 1
            print(f"  ✗ FAIL       App-level validation: valid parent insert")
            print(f"               -> {str(e)[:80]}")
            break
    if occ_success:
        passed += 1
        print(f"  ✓ PASS       App-level validation: valid parent insert")
    elif failed == 0:
        failed += 1
        print(f"  ✗ FAIL       App-level validation: valid parent insert")
        print(f"               -> OCC conflict (max retries exceeded)")
    conn.autocommit = True

    # Invalid parent check (should raise ValueError in app logic)
    fake_order_id = str(uuid.uuid4())
    cur.execute("SELECT id FROM ch5_test.orders WHERE id = %s;", (fake_order_id,))
    result = cur.fetchone()
    if result is None:
        passed += 1
        print(f"  ✓ PASS       App-level validation: non-existent parent detected")
    else:
        failed += 1
        print(f"  ✗ FAIL       App-level validation: non-existent parent detected")

    # Pattern 2: Soft deletes
    print("\n  --- Pattern 2: Soft deletes ---")
    soft_delete = [
        ("ALTER TABLE ADD COLUMN deleted_at", """
            ALTER TABLE ch5_test.orders ADD COLUMN deleted_at TIMESTAMPTZ;"""),
        ("Soft delete (UPDATE SET deleted_at)", f"""
            UPDATE ch5_test.orders SET deleted_at = now() WHERE id = '{order_id}';"""),
        ("Query filtering soft-deleted rows", """
            SELECT * FROM ch5_test.orders WHERE deleted_at IS NULL;"""),
    ]
    p2, f2 = run_tests(cur, conn, soft_delete, expected_pass=True)
    passed += p2
    failed += f2

    # Pattern 3: Eventual consistency cleanup (LEFT JOIN orphan detection)
    print("\n  --- Pattern 3: Eventual consistency cleanup ---")
    orphan_detection = [
        ("LEFT JOIN orphan detection query", """
            SELECT oi.order_id, oi.id
            FROM ch5_test.order_items oi
            LEFT JOIN ch5_test.orders o ON o.id = oi.order_id
            WHERE o.id IS NULL;"""),
    ]
    p3, f3 = run_tests(cur, conn, orphan_detection, expected_pass=True)
    passed += p3
    failed += f3

    # Pattern 4: ON CONFLICT
    print("\n  --- Pattern 4: Idempotent writes with ON CONFLICT ---")
    item_id = str(uuid.uuid4())
    on_conflict = [
        ("INSERT ... ON CONFLICT DO NOTHING", f"""
            INSERT INTO ch5_test.order_items (id, order_id, product_id, quantity, unit_price)
            VALUES ('{item_id}', '{order_id}', '{product_id}', 1, 19.99)
            ON CONFLICT (id) DO NOTHING;"""),
        ("INSERT ... ON CONFLICT DO NOTHING (duplicate)", f"""
            INSERT INTO ch5_test.order_items (id, order_id, product_id, quantity, unit_price)
            VALUES ('{item_id}', '{order_id}', '{product_id}', 1, 19.99)
            ON CONFLICT (id) DO NOTHING;"""),
    ]
    p4, f4 = run_tests(cur, conn, on_conflict, expected_pass=True)
    passed += p4
    failed += f4

    # Pattern 5: Cascade delete in application
    print("\n  --- Pattern 5: Domain events / cascade delete ---")
    cascade_order_id = str(uuid.uuid4())
    execute_with_retry(cur, conn, """
        INSERT INTO ch5_test.orders (id, customer_id, total, status)
        VALUES (%s, %s, 100.00, 'pending');
    """, (cascade_order_id, str(uuid.uuid4())))
    execute_with_retry(cur, conn, """
        INSERT INTO ch5_test.order_items (id, order_id, product_id, quantity, unit_price)
        VALUES (%s, %s, %s, 5, 19.99);
    """, (str(uuid.uuid4()), cascade_order_id, product_id))

    conn.autocommit = False
    occ_success = False
    for attempt in range(MAX_OCC_RETRIES):
        try:
            cur.execute("DELETE FROM ch5_test.order_items WHERE order_id = %s;", (cascade_order_id,))
            cur.execute("DELETE FROM ch5_test.orders WHERE id = %s;", (cascade_order_id,))
            conn.commit()
            occ_success = True
            break
        except psycopg2.errors.SerializationFailure:
            conn.rollback()
            if attempt < MAX_OCC_RETRIES - 1:
                time.sleep(OCC_BACKOFF_BASE * (2 ** attempt))
            continue
        except Exception as e:
            conn.rollback()
            failed += 1
            print(f"  ✗ FAIL       App-level cascade delete")
            print(f"               -> {str(e)[:80]}")
            break
    if occ_success:
        passed += 1
        print(f"  ✓ PASS       App-level cascade delete (children then parent)")
    elif failed == 0:
        failed += 1
        print(f"  ✗ FAIL       App-level cascade delete")
        print(f"               -> OCC conflict (max retries exceeded)")
    conn.autocommit = True

    return passed, failed


def test_schema_migrations(cur, conn):
    """Test code examples from 'Schema Migrations' section."""
    print("\n" + "=" * 60)
    print("SCHEMA MIGRATIONS")
    print("=" * 60)

    # Idempotent migration pattern
    print("\n  --- Idempotent migrations ---")
    migrations = [
        ("CREATE TABLE IF NOT EXISTS", """
            CREATE TABLE IF NOT EXISTS ch5_test.orders (
                id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
                customer_id UUID NOT NULL,
                total NUMERIC(10,2)
            );"""),
        ("CREATE TABLE IF NOT EXISTS (re-run)", """
            CREATE TABLE IF NOT EXISTS ch5_test.orders (
                id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
                customer_id UUID NOT NULL,
                total NUMERIC(10,2)
            );"""),
    ]
    p1, f1 = run_tests(cur, conn, migrations, expected_pass=True)

    # Batch backfill pattern
    print("\n  --- Batch backfill pattern ---")
    # Insert some users for the backfill test
    for i in range(5):
        execute_with_retry(cur, conn, """
            INSERT INTO ch5_test.users (email, name)
            VALUES (%s, %s)
            ON CONFLICT (email) DO NOTHING;
        """, (f"user{i}@example.com", f"User {i}"))

    # Simulate the backfill_email_lower pattern (uses subquery since DSQL
    # doesn't support LIMIT on UPDATE directly)
    passed = 0
    failed = 0
    try:
        batch_size = 2
        total_updated = 0
        while True:
            execute_with_retry(cur, conn, """
                UPDATE ch5_test.users
                SET email_lower = lower(email)
                WHERE email IN (
                    SELECT email FROM ch5_test.users
                    WHERE email_lower IS NULL
                    LIMIT %s
                );
            """, (batch_size,))
            rows_updated = cur.rowcount
            if rows_updated == 0:
                break
            total_updated += rows_updated

        passed += 1
        print(f"  ✓ PASS       Batch backfill pattern ({total_updated} rows updated)")
    except Exception as e:
        conn.rollback()
        failed += 1
        print(f"  ✗ FAIL       Batch backfill pattern")
        print(f"               -> {str(e)[:80]}")

    # Verify pg_index invalid check (wait_for_indexes pattern)
    print("\n  --- Index validity check ---")
    validity = [
        ("Query pg_index for indisvalid count", """
            SELECT count(*) AS invalid_count
            FROM pg_index WHERE NOT indisvalid;"""),
    ]
    p3, f3 = run_tests(cur, conn, validity, expected_pass=True)
    passed += p3
    failed += f3

    # DDL transaction limitation (each DDL is independent)
    print("\n  --- DDL transaction constraints ---")
    ddl_constraints = [
        ("No TRUNCATE (expected to fail)", """
            TRUNCATE ch5_test.users;"""),
    ]
    p4, f4 = run_tests(cur, conn, ddl_constraints, expected_pass=False)
    passed += p4
    failed += f4

    return p1 + passed, f1 + failed


def test_complete_schema(cur, conn):
    """Test the complete e-commerce schema from 'Putting It All Together' section."""
    print("\n" + "=" * 60)
    print("COMPLETE E-COMMERCE SCHEMA")
    print("=" * 60)

    # Drop and recreate in a clean schema to test the full example as-is
    execute_with_retry(cur, conn, "DROP SCHEMA IF EXISTS ch5_ecom CASCADE;")
    execute_with_retry(cur, conn, "CREATE SCHEMA ch5_ecom;")
    execute_with_retry(cur, conn, "SET search_path TO ch5_ecom;")

    print("\n  --- Table creation ---")
    tables = [
        ("CREATE TABLE customers", """
            CREATE TABLE ch5_ecom.customers (
                id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
                email TEXT NOT NULL,
                email_lower TEXT NOT NULL,
                name TEXT NOT NULL,
                created_at TIMESTAMPTZ DEFAULT now()
            );"""),
        ("CREATE TABLE products", """
            CREATE TABLE ch5_ecom.products (
                id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
                sku TEXT NOT NULL,
                name TEXT NOT NULL,
                price NUMERIC(10,2) NOT NULL,
                active BOOLEAN DEFAULT true
            );"""),
        ("CREATE TABLE orders", """
            CREATE TABLE ch5_ecom.orders (
                id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
                customer_id UUID NOT NULL,
                status TEXT NOT NULL DEFAULT 'pending',
                total NUMERIC(10,2),
                created_at TIMESTAMPTZ DEFAULT now(),
                updated_at TIMESTAMPTZ DEFAULT now()
            );"""),
        ("CREATE TABLE order_items", """
            CREATE TABLE ch5_ecom.order_items (
                id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
                order_id UUID NOT NULL,
                product_id UUID NOT NULL,
                quantity INT NOT NULL,
                unit_price NUMERIC(10,2) NOT NULL
            );"""),
        ("CREATE TABLE order_events", """
            CREATE TABLE ch5_ecom.order_events (
                id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
                order_id UUID NOT NULL,
                event_type TEXT NOT NULL,
                payload JSON,
                created_at TIMESTAMPTZ DEFAULT now()
            );"""),
    ]
    p1, f1 = run_tests(cur, conn, tables, expected_pass=True)

    print("\n  --- Index creation ---")
    indexes = [
        ("idx_customers_email", """
            CREATE INDEX ASYNC idx_customers_email
                ON ch5_ecom.customers (email_lower);"""),
        ("idx_products_sku", """
            CREATE INDEX ASYNC idx_products_sku
                ON ch5_ecom.products (sku);"""),
        ("idx_orders_customer", """
            CREATE INDEX ASYNC idx_orders_customer
                ON ch5_ecom.orders (customer_id);"""),
        ("idx_orders_status_created", """
            CREATE INDEX ASYNC idx_orders_status_created
                ON ch5_ecom.orders (status, created_at);"""),
        ("idx_order_items_order", """
            CREATE INDEX ASYNC idx_order_items_order
                ON ch5_ecom.order_items (order_id);"""),
        ("idx_order_events_order", """
            CREATE INDEX ASYNC idx_order_events_order
                ON ch5_ecom.order_events (order_id);"""),
        ("idx_order_events_type_time", """
            CREATE INDEX ASYNC idx_order_events_type_time
                ON ch5_ecom.order_events (event_type, created_at);"""),
    ]
    p2, f2 = run_tests(cur, conn, indexes, expected_pass=True)

    # Insert test data and run queries
    print("\n  --- End-to-end DML on complete schema ---")
    passed = 0
    failed = 0

    try:
        # Insert a customer
        cur.execute("""
            INSERT INTO ch5_ecom.customers (email, email_lower, name)
            VALUES ('Leslie@Example.com', 'leslie@example.com', 'Leslie')
            RETURNING id;
        """)
        customer_id = str(cur.fetchone()['id'])

        # Insert a product
        cur.execute("""
            INSERT INTO ch5_ecom.products (sku, name, price)
            VALUES ('WDG-001', 'Widget', 9.99)
            RETURNING id;
        """)
        product_id = str(cur.fetchone()['id'])

        # Create an order
        cur.execute("""
            INSERT INTO ch5_ecom.orders (customer_id, total, status)
            VALUES (%s, 19.98, 'pending')
            RETURNING id;
        """, (customer_id,))
        ecom_order_id = str(cur.fetchone()['id'])

        # Add order items
        cur.execute("""
            INSERT INTO ch5_ecom.order_items (order_id, product_id, quantity, unit_price)
            VALUES (%s, %s, 2, 9.99);
        """, (ecom_order_id, product_id))

        # Add order event
        cur.execute("""
            INSERT INTO ch5_ecom.order_events (order_id, event_type, payload)
            VALUES (%s, 'created', '{"source": "web"}');
        """, (ecom_order_id,))

        passed += 1
        print(f"  ✓ PASS       Insert customer → product → order → items → events")
    except Exception as e:
        conn.rollback()
        failed += 1
        print(f"  ✗ FAIL       End-to-end insert chain")
        print(f"               -> {str(e)[:80]}")

    # Query patterns from the chapter
    queries = [
        ("SELECT with customer_id filter", f"""
            SELECT id, status, total FROM ch5_ecom.orders
            WHERE customer_id = '{customer_id}';"""),
        ("SELECT with status filter (covering index candidate)", """
            SELECT id, status, total FROM ch5_ecom.orders
            WHERE status = 'pending';"""),
        ("SELECT order_items by order_id", f"""
            SELECT * FROM ch5_ecom.order_items
            WHERE order_id = '{ecom_order_id}';"""),
        ("SELECT order_events by type and time range", """
            SELECT * FROM ch5_ecom.order_events
            WHERE event_type = 'created'
            AND created_at > now() - interval '1 hour';"""),
        ("Case-insensitive email lookup via email_lower", """
            SELECT id, email, name FROM ch5_ecom.customers
            WHERE email_lower = 'leslie@example.com';"""),
    ]
    p3, f3 = run_tests(cur, conn, queries, expected_pass=True)
    passed += p3
    failed += f3

    return p1 + p2 + passed, f1 + f2 + failed


def test_flyway_alembic_patterns(cur, conn):
    """Test the Flyway/Alembic migration SQL patterns."""
    print("\n" + "=" * 60)
    print("MIGRATION TOOLING PATTERNS (Flyway/Alembic SQL)")
    print("=" * 60)

    execute_with_retry(cur, conn, "SET search_path TO ch5_test;")

    # Flyway-style single-statement migrations
    print("\n  --- Flyway-style single-statement migrations ---")
    flyway = [
        ("V001: CREATE TABLE (idempotent)", """
            CREATE TABLE IF NOT EXISTS ch5_test.flyway_orders (
                id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
                customer_id UUID NOT NULL,
                total NUMERIC(10,2),
                created_at TIMESTAMPTZ DEFAULT now()
            );"""),
        ("V002: CREATE INDEX ASYNC", """
            CREATE INDEX ASYNC idx_flyway_orders_customer
                ON ch5_test.flyway_orders (customer_id);"""),
    ]
    p1, f1 = run_tests(cur, conn, flyway, expected_pass=True)

    return p1, f1


def main():
    parser = argparse.ArgumentParser(
        description="Test all Chapter 5 code examples against a live DSQL cluster"
    )
    parser.add_argument("--cluster-id", required=True,
                        help="DSQL cluster ID (create with create_cluster.py)")
    parser.add_argument("--region", default="us-east-1")
    args = parser.parse_args()

    conn = connect(args.cluster_id, args.region)
    conn.autocommit = True
    cur = conn.cursor()

    # Print version info
    cur.execute("SELECT version();")
    print(f"DSQL Version: {cur.fetchone()['version']}")
    print(f"Chapter: 5 — Schema Design for DSQL")
    print()

    # Setup: clean schema (with OCC retry — fresh clusters can conflict on catalog)
    execute_with_retry(cur, conn, "DROP SCHEMA IF EXISTS ch5_test CASCADE;")
    execute_with_retry(cur, conn, "CREATE SCHEMA ch5_test;")
    execute_with_retry(cur, conn, "SET search_path TO ch5_test;")

    total_pass = 0
    total_fail = 0

    # Run all test sections
    p, f = test_primary_key_strategy(cur, conn)
    total_pass += p
    total_fail += f

    p, f = test_index_design(cur, conn)
    total_pass += p
    total_fail += f

    p, f = test_referential_integrity_patterns(cur, conn)
    total_pass += p
    total_fail += f

    p, f = test_schema_migrations(cur, conn)
    total_pass += p
    total_fail += f

    p, f = test_flyway_alembic_patterns(cur, conn)
    total_pass += p
    total_fail += f

    p, f = test_complete_schema(cur, conn)
    total_pass += p
    total_fail += f

    # Cleanup
    print("\n" + "=" * 60)
    print("CLEANUP")
    print("=" * 60)
    execute_with_retry(cur, conn, "DROP SCHEMA IF EXISTS ch5_test CASCADE;")
    print("  Dropped ch5_test schema")
    execute_with_retry(cur, conn, "DROP SCHEMA IF EXISTS ch5_ecom CASCADE;")
    print("  Dropped ch5_ecom schema")

    # Summary
    print("\n" + "=" * 60)
    print("SUMMARY")
    print("=" * 60)
    print(f"  Total tests: {total_pass + total_fail}")
    print(f"  Passed:      {total_pass}")
    print(f"  Failed:      {total_fail}")
    if total_fail == 0:
        print("\n  ✓ All Chapter 5 code examples behaving as expected")
    else:
        print(f"\n  ⚠️  {total_fail} UNEXPECTED RESULTS — review above")

    cur.close()
    conn.close()


if __name__ == "__main__":
    main()
