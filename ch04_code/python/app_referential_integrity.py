#!/usr/bin/env python3
"""Amazon Aurora DSQL: The Definitive Guide, by Wendy L. Wise

Application-level referential integrity.

DSQL supports native foreign keys (see dsql_compat_foreign_keys.py). This
pattern is still useful when the extra reads foreign keys add hurt a hot
write path, or when you want a custom error instead of a constraint
violation. The checks and the inserts run in the same transaction, so they
all read from the same snapshot.
"""
import argparse
import uuid
from dsql_helper import connect


def create_order(conn, customer_id: str, items: list[dict]) -> str:
    """Create an order with application-level referential integrity checks."""
    cur = conn.cursor()
    conn.autocommit = False   # checks and writes share one transaction and snapshot
    try:
        # Verify customer exists
        cur.execute("SELECT id FROM ch4_ref.customers WHERE id = %s;", (customer_id,))
        if not cur.fetchone():
            raise ValueError(f"Customer {customer_id} not found")

        # Verify all products exist
        product_ids = [item['product_id'] for item in items]
        cur.execute("SELECT id FROM ch4_ref.products WHERE id = ANY(%s::uuid[]);", (product_ids,))
        found = {str(r['id']) for r in cur.fetchall()}
        missing = set(product_ids) - found
        if missing:
            raise ValueError(f"Products not found: {missing}")

        # Create order and line items
        order_id = str(uuid.uuid4())
        cur.execute(
            "INSERT INTO ch4_ref.orders (id, customer_id) VALUES (%s, %s);",
            (order_id, customer_id),
        )
        for item in items:
            cur.execute(
                "INSERT INTO ch4_ref.order_items (id, order_id, product_id, qty) VALUES (%s, %s, %s, %s);",
                (str(uuid.uuid4()), order_id, item['product_id'], item['quantity']),
            )
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.autocommit = True

    return order_id


def main():
    parser = argparse.ArgumentParser(description="Demo: app-level referential integrity")
    parser.add_argument("--cluster-id", required=True)
    parser.add_argument("--region", default="us-east-1")
    args = parser.parse_args()

    conn = connect(args.cluster_id, args.region)
    conn.autocommit = True
    cur = conn.cursor()

    # Setup schema
    print("=== Setup ===")
    cur.execute("DROP SCHEMA IF EXISTS ch4_ref CASCADE;")
    cur.execute("CREATE SCHEMA ch4_ref;")
    cur.execute("""
        CREATE TABLE ch4_ref.customers (
            id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
            name varchar(255) NOT NULL
        );
    """)
    cur.execute("""
        CREATE TABLE ch4_ref.products (
            id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
            name varchar(255) NOT NULL,
            price numeric(10,2) NOT NULL
        );
    """)
    cur.execute("""
        CREATE TABLE ch4_ref.orders (
            id uuid PRIMARY KEY,
            customer_id uuid NOT NULL,
            created_at timestamptz DEFAULT now()
        );
    """)
    cur.execute("""
        CREATE TABLE ch4_ref.order_items (
            id uuid PRIMARY KEY,
            order_id uuid NOT NULL,
            product_id uuid NOT NULL,
            qty integer NOT NULL
        );
    """)

    # Seed data
    cur.execute("INSERT INTO ch4_ref.customers (id, name) VALUES (%s, 'Alice') RETURNING id;",
                (str(uuid.uuid4()),))
    customer_id = str(cur.fetchone()['id'])

    cur.execute("INSERT INTO ch4_ref.products (id, name, price) VALUES (%s, 'Widget', 9.99) RETURNING id;",
                (str(uuid.uuid4()),))
    product_id = str(cur.fetchone()['id'])
    print(f"  Customer: {customer_id}")
    print(f"  Product: {product_id}")

    # Test 1: Valid order
    print("\n=== Test: Valid order ===")
    order_id = create_order(conn, customer_id, [
        {'product_id': product_id, 'quantity': 3}
    ])
    print(f"  Created order: {order_id}")

    # Test 2: Invalid customer
    print("\n=== Test: Invalid customer ===")
    try:
        create_order(conn, str(uuid.uuid4()), [
            {'product_id': product_id, 'quantity': 1}
        ])
    except ValueError as e:
        print(f"  Caught: {e}")

    # Test 3: Invalid product
    print("\n=== Test: Invalid product ===")
    try:
        create_order(conn, customer_id, [
            {'product_id': str(uuid.uuid4()), 'quantity': 1}
        ])
    except ValueError as e:
        print(f"  Caught: {e}")

    # Cleanup
    print("\n=== Cleanup ===")
    cur.execute("DROP SCHEMA ch4_ref CASCADE;")
    print("  Dropped ch4_ref schema")

    cur.close()
    conn.close()
    print("\nDone!")


if __name__ == "__main__":
    main()
