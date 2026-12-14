#!/usr/bin/env python3
"""Amazon Aurora DSQL: The Definitive Guide, by Wendy L. Wise

Chapter 9 examples: Querying and Performance.

Loads a small orders schema, then runs each experiment from the chapter
and saves the full EXPLAIN ANALYZE VERBOSE output to results/. Every
experiment prints one summary line: execution time, the statement DPU
estimate, and the top plan node.

    python ch09_examples.py --cluster-id <id> --region us-east-1
    python ch09_examples.py --cluster-id <id> --only joins,pagination
    python ch09_examples.py --cluster-id <id> --skip-load   # reuse data
"""
import argparse
import os
import statistics
import time

from dsql_helper import connect, create_index, dpu_total, exec_time, explain, run_ddl

SCHEMA = "ch9"
BATCH = 2500          # rows per INSERT, under the 3,000-row transaction limit
RESULTS = os.path.join(os.path.dirname(os.path.abspath(__file__)), "results")


# --------------------------------------------------------------------------
# Data
# --------------------------------------------------------------------------

def load_data(cur, customers, orders):
    run_ddl(cur, f"DROP SCHEMA IF EXISTS {SCHEMA} CASCADE;")
    run_ddl(cur, f"CREATE SCHEMA {SCHEMA};")
    run_ddl(cur, f"""
        CREATE TABLE {SCHEMA}.customers (
            id          integer PRIMARY KEY,
            name        text NOT NULL,
            region      text NOT NULL,
            order_count integer NOT NULL DEFAULT 0
        );""")
    run_ddl(cur, f"""
        CREATE TABLE {SCHEMA}.orders (
            id          uuid PRIMARY KEY DEFAULT gen_random_uuid(),
            customer_id integer NOT NULL,
            status      text NOT NULL,
            total       numeric(10,2) NOT NULL,
            created_at  timestamptz NOT NULL,
            description text NOT NULL
        );""")

    print(f"Loading {customers:,} customers...")
    for start in range(1, customers + 1, BATCH):
        end = min(start + BATCH - 1, customers)
        cur.execute(f"""
            INSERT INTO {SCHEMA}.customers (id, name, region)
            SELECT g, 'customer ' || g,
                   CASE WHEN g %% 20 = 0 THEN 'eu' ELSE 'us' END
            FROM generate_series(%s, %s) g;""", (start, end))

    # About 5% of orders are pending, so status is selective for 'pending'
    # and not selective for 'delivered'. Descriptions start with one of five
    # prefixes, so a LIKE prefix match returns about a fifth of the table.
    print(f"Loading {orders:,} orders in {BATCH:,}-row batches...")
    t0 = time.time()
    for start in range(0, orders, BATCH):
        n = min(BATCH, orders - start)
        cur.execute(f"""
            INSERT INTO {SCHEMA}.orders
                (customer_id, status, total, created_at, description)
            SELECT (floor(random() * %s) + 1)::integer,
                   CASE WHEN r < 0.05 THEN 'pending'
                        WHEN r < 0.25 THEN 'shipped'
                        WHEN r < 0.95 THEN 'delivered'
                        ELSE 'cancelled' END,
                   round((random() * 500)::numeric, 2),
                   now() - random() * interval '365 days',
                   (ARRAY['Wire transfer', 'Card payment', 'Gift card',
                          'Store credit', 'Wallet top-up'])[floor(random() * 5)::int + 1]
                       || ' ' || md5(random()::text)
            FROM (SELECT random() AS r FROM generate_series(1, %s)) s;""",
                    (customers, n))
        if (start // BATCH) % 20 == 0:
            print(f"  {start + n:,} rows ({time.time() - t0:.0f}s)")
    cur.execute(f"ANALYZE {SCHEMA}.customers;")
    cur.execute(f"ANALYZE {SCHEMA}.orders;")
    print("Load complete.\n")


def drop_secondary_indexes(cur):
    cur.execute("""
        SELECT indexname FROM pg_indexes
        WHERE schemaname = %s AND indexname NOT LIKE '%%_pkey';""", (SCHEMA,))
    for (name,) in cur.fetchall():
        run_ddl(cur, f"DROP INDEX {SCHEMA}.{name};")


# --------------------------------------------------------------------------
# Measurement
# --------------------------------------------------------------------------

def measure(cur, label, sql, params=None, runs=3):
    """EXPLAIN ANALYZE VERBOSE a query a few times and keep the median run.

    The first run often pays for cold caches, so we report the median.
    The full plan of the median run is saved to results/<label>.txt.
    """
    plans = [explain(cur, sql, params) for _ in range(runs)]
    plans.sort(key=lambda p: exec_time(p) or 0)
    plan = plans[len(plans) // 2]
    os.makedirs(RESULTS, exist_ok=True)
    with open(os.path.join(RESULTS, f"{label}.txt"), "w") as f:
        f.write(sql.strip() + "\n\n" + plan + "\n")
    top = plan.splitlines()[0].split("  (")[0].strip()
    print(f"  {label:<34} {exec_time(plan):>10.3f} ms  "
          f"{dpu_total(plan) or 0:>9.5f} DPU   {top}")
    return plan


def wall_clock(fn, runs=5):
    """Median wall-clock milliseconds for fn() as seen by the client."""
    samples = []
    for _ in range(runs):
        t0 = time.perf_counter()
        fn()
        samples.append((time.perf_counter() - t0) * 1000)
    return statistics.median(samples)


# --------------------------------------------------------------------------
# Experiments
# --------------------------------------------------------------------------

COVERING_INDEX = (f"CREATE INDEX ASYNC idx_orders_customer_created "
                  f"ON {SCHEMA}.orders (customer_id, created_at) "
                  f"INCLUDE (id, status, total);")

ORDER_HISTORY = f"""
    SELECT id, status, total, created_at
    FROM {SCHEMA}.orders
    WHERE customer_id = 42
    ORDER BY created_at DESC
    LIMIT 20"""


def indexes(cur):
    """The same query against four index designs."""
    print("== Index design: one query, four indexes")
    drop_secondary_indexes(cur)
    measure(cur, "01_no_index", ORDER_HISTORY)

    create_index(cur, f"CREATE INDEX ASYNC idx_orders_customer "
                      f"ON {SCHEMA}.orders (customer_id);")
    measure(cur, "02_index_on_customer", ORDER_HISTORY)

    run_ddl(cur, f"DROP INDEX {SCHEMA}.idx_orders_customer;")
    # Leaves out id, the primary key. DSQL still needs a Storage Lookup.
    create_index(cur, f"CREATE INDEX ASYNC idx_orders_customer_created "
                      f"ON {SCHEMA}.orders (customer_id, created_at) "
                      f"INCLUDE (status, total);")
    measure(cur, "03_covering_without_id", ORDER_HISTORY)

    run_ddl(cur, f"DROP INDEX {SCHEMA}.idx_orders_customer_created;")
    create_index(cur, COVERING_INDEX)
    measure(cur, "03_covering_index", ORDER_HISTORY)


def filters(cur):
    """Where each predicate runs: index, storage, or query processor."""
    print("== Filter levels (uses idx_orders_customer_created)")
    base = f"SELECT id, total FROM {SCHEMA}.orders WHERE customer_id = 42"
    measure(cur, "04_filter_index_cond",
            base + " AND created_at > now() - interval '30 days'")
    measure(cur, "05_filter_storage", base + " AND status = 'pending'")
    measure(cur, "06_filter_qp", base + " AND lower(status) = 'pending'")
    measure(cur, "07_select_star",
            f"SELECT * FROM {SCHEMA}.orders WHERE customer_id = 42")
    measure(cur, "08_select_columns",
            f"SELECT id, status, total, created_at FROM {SCHEMA}.orders "
            f"WHERE customer_id = 42")


def like(cur):
    """Prefix LIKE becomes an index range. A leading wildcard can't."""
    print("== LIKE patterns")
    create_index(cur, f"CREATE INDEX ASYNC idx_orders_description "
                      f"ON {SCHEMA}.orders (description);")
    measure(cur, "09_like_prefix",
            f"SELECT count(*) FROM {SCHEMA}.orders WHERE description LIKE 'Wire%'")
    measure(cur, "10_like_leading_wildcard",
            f"SELECT count(*) FROM {SCHEMA}.orders WHERE description LIKE '%transfer%'")
    run_ddl(cur, f"DROP INDEX {SCHEMA}.idx_orders_description;")


def pagination(cur):
    """OFFSET reads every skipped row. Keyset seeks straight to the page."""
    print("== Pagination: OFFSET vs keyset")
    create_index(cur, f"CREATE INDEX ASYNC idx_orders_created_id "
                      f"ON {SCHEMA}.orders (created_at, id) INCLUDE (total);")
    page = f"SELECT id, created_at, total FROM {SCHEMA}.orders "
    order = "ORDER BY created_at DESC, id DESC LIMIT 20"
    for depth in (0, 1000, 10000, 50000):
        measure(cur, f"11_offset_{depth}", f"{page}{order} OFFSET {depth}")
        # Find the row that ends the previous page, then seek past it.
        if depth:
            cur.execute(f"SELECT created_at, id FROM {SCHEMA}.orders "
                        f"{order.replace('LIMIT 20', '')} LIMIT 1 OFFSET {depth - 1}")
            ts, oid = cur.fetchone()
            # The form that gives the index a range to seek to.
            measure(cur, f"12_keyset_{depth}",
                    f"{page}WHERE created_at <= %s "
                    f"AND (created_at < %s OR id < %s) {order}", (ts, ts, oid))
            if depth == 10000:
                # Two equivalent forms that DSQL can't turn into an index range.
                measure(cur, "12_keyset_row_compare",
                        f"{page}WHERE (created_at, id) < (%s, %s) {order}", (ts, oid))
                measure(cur, "12_keyset_or_form",
                        f"{page}WHERE created_at < %s "
                        f"OR (created_at = %s AND id < %s) {order}", (ts, ts, oid))
    run_ddl(cur, f"DROP INDEX {SCHEMA}.idx_orders_created_id;")


def joins(cur):
    """Batched nested-loop join, on and off."""
    print("== Joins (uses idx_orders_customer_created)")
    sql = f"""
        SELECT c.id, c.name, o.created_at, o.total
        FROM {SCHEMA}.customers c
        JOIN {SCHEMA}.orders o ON o.customer_id = c.id
        WHERE c.region = 'eu' AND c.id <= 200"""
    measure(cur, "13_join_batched", sql)
    cur.execute("SET dsql.enable_batched_nestloop = off;")
    measure(cur, "14_join_not_batched", sql)
    cur.execute("RESET dsql.enable_batched_nestloop;")


def round_trips(cur):
    """N+1 queries vs one join, timed from the client."""
    print("== Round trips: N+1 vs one query (client wall clock)")
    cur.execute(f"SELECT id FROM {SCHEMA}.customers WHERE region = 'eu' "
                f"ORDER BY id LIMIT 50")
    ids = [r[0] for r in cur.fetchall()]

    def n_plus_one():
        for cid in ids:
            cur.execute(f"SELECT id, total FROM {SCHEMA}.orders "
                        f"WHERE customer_id = %s", (cid,))
            cur.fetchall()

    def one_query():
        cur.execute(f"SELECT customer_id, id, total FROM {SCHEMA}.orders "
                    f"WHERE customer_id = ANY(%s)", (ids,))
        cur.fetchall()

    a, b = wall_clock(n_plus_one), wall_clock(one_query)
    print(f"  {'15_n_plus_one (51 queries)':<34} {a:>10.1f} ms")
    print(f"  {'16_one_query':<34} {b:>10.1f} ms")
    with open(os.path.join(RESULTS, "15_round_trips.txt"), "w") as f:
        f.write(f"n_plus_one_ms={a:.1f}\none_query_ms={b:.1f}\ncustomers={len(ids)}\n")


def aggregates(cur):
    """A count of the whole table touches every row."""
    print("== Aggregates")
    measure(cur, "17_count_star", f"SELECT count(*) FROM {SCHEMA}.orders")
    measure(cur, "18_count_customer",
            f"SELECT count(*) FROM {SCHEMA}.orders WHERE customer_id = 42")


def estimates(cur):
    """Estimated vs actual rows for a skewed predicate."""
    print("== Row estimates")
    for status in ("pending", "delivered"):
        plan = explain(cur, f"SELECT id FROM {SCHEMA}.orders WHERE status = %s",
                       (status,))
        first = plan.splitlines()[0]
        print(f"  status = {status:<10} {first.strip()[:110]}")
        with open(os.path.join(RESULTS, f"19_estimate_{status}.txt"), "w") as f:
            f.write(plan + "\n")


def plpgsql(cur):
    """Three statements from the client vs one CALL to a procedure."""
    print("== PL/pgSQL: client round trips vs one CALL (client wall clock)")
    run_ddl(cur, f"""
        CREATE OR REPLACE PROCEDURE {SCHEMA}.place_order(
            p_customer integer, p_total numeric)
        LANGUAGE plpgsql AS $$
        DECLARE
            v_region text;
        BEGIN
            SELECT region INTO v_region FROM {SCHEMA}.customers
            WHERE id = p_customer;
            IF v_region IS NULL THEN
                RAISE EXCEPTION 'unknown customer %', p_customer;
            END IF;
            INSERT INTO {SCHEMA}.orders
                (customer_id, status, total, created_at, description)
            VALUES (p_customer, 'pending', p_total, now(), 'Card payment');
            UPDATE {SCHEMA}.customers SET order_count = order_count + 1
            WHERE id = p_customer;
        END;
        $$;""")

    conn = cur.connection

    def from_client():
        conn.autocommit = False
        cur.execute(f"SELECT region FROM {SCHEMA}.customers WHERE id = 7")
        cur.fetchone()
        cur.execute(f"INSERT INTO {SCHEMA}.orders (customer_id, status, total, "
                    f"created_at, description) VALUES (7, 'pending', 10, now(), "
                    f"'Card payment')")
        cur.execute(f"UPDATE {SCHEMA}.customers SET order_count = order_count + 1 "
                    f"WHERE id = 7")
        conn.commit()
        conn.autocommit = True

    def one_call():
        cur.execute(f"CALL {SCHEMA}.place_order(7, 10);")

    a, b = wall_clock(from_client, runs=9), wall_clock(one_call, runs=9)
    print(f"  {'20_client_statements':<34} {a:>10.1f} ms")
    print(f"  {'21_plpgsql_call':<34} {b:>10.1f} ms")
    with open(os.path.join(RESULTS, "20_plpgsql.txt"), "w") as f:
        f.write(f"client_statements_ms={a:.1f}\nplpgsql_call_ms={b:.1f}\n")


def types(cur):
    """A literal whose type doesn't match the column can't be pushed down."""
    print("== Literal types (bigint column, no secondary index)")
    run_ddl(cur, f"DROP TABLE IF EXISTS {SCHEMA}.events;")
    run_ddl(cur, f"""
        CREATE TABLE {SCHEMA}.events (
            id         uuid PRIMARY KEY DEFAULT gen_random_uuid(),
            account_id bigint NOT NULL,
            amount     numeric(10,2) NOT NULL
        );""")
    for _ in range(8):
        cur.execute(f"""
            INSERT INTO {SCHEMA}.events (account_id, amount)
            SELECT (random() * 1000)::bigint, round((random() * 100)::numeric, 2)
            FROM generate_series(1, {BATCH});""")
    cur.execute(f"ANALYZE {SCHEMA}.events;")
    q = f"SELECT id, amount FROM {SCHEMA}.events WHERE account_id = "
    measure(cur, "22_type_mismatch", q + "42")
    measure(cur, "23_type_match", q + "42::bigint")


EXPERIMENTS = {
    "indexes": indexes, "filters": filters, "like": like,
    "pagination": pagination, "joins": joins, "round_trips": round_trips,
    "aggregates": aggregates, "estimates": estimates, "plpgsql": plpgsql,
    "types": types,
}


def main():
    parser = argparse.ArgumentParser(description="Chapter 9 query experiments")
    parser.add_argument("--cluster-id", required=True)
    parser.add_argument("--region", default="us-east-1")
    parser.add_argument("--customers", type=int, default=2000)
    parser.add_argument("--orders", type=int, default=200000)
    parser.add_argument("--skip-load", action="store_true")
    parser.add_argument("--only", help="Comma-separated experiments: "
                        + ",".join(EXPERIMENTS))
    args = parser.parse_args()

    os.makedirs(RESULTS, exist_ok=True)
    conn = connect(args.cluster_id, args.region)
    cur = conn.cursor()
    if not args.skip_load:
        load_data(cur, args.customers, args.orders)

    chosen = args.only.split(",") if args.only else list(EXPERIMENTS)
    # The filter and join experiments use the covering index that the index
    # experiment leaves behind, so build it if we skipped that experiment.
    if "indexes" not in chosen and {"filters", "joins"} & set(chosen):
        drop_secondary_indexes(cur)
        create_index(cur, COVERING_INDEX)
    for name in chosen:
        EXPERIMENTS[name](cur)
        print()
    print(f"Plans saved in {RESULTS}/")
    print(f"Clean up the data with: DROP SCHEMA {SCHEMA} CASCADE;")


if __name__ == "__main__":
    main()
