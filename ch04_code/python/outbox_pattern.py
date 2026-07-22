#!/usr/bin/env python3
"""Workaround: Transactional outbox pattern as a trigger replacement."""
import argparse
import json
import uuid
from datetime import datetime
from dsql_helper import connect


def create_order_with_event(conn, customer_id: str, total: float) -> str:
    """Create an order and write an event to the outbox in the same transaction."""
    cur = conn.cursor()
    conn.autocommit = False
    try:
        order_id = str(uuid.uuid4())
        cur.execute(
            "INSERT INTO ch4_outbox.orders (id, customer_id, total) VALUES (%s, %s, %s);",
            (order_id, customer_id, total),
        )
        # Instead of a trigger, write to the outbox table in the same transaction
        cur.execute(
            """INSERT INTO ch4_outbox.outbox (id, event_type, payload, created_at)
               VALUES (%s, %s, %s, now());""",
            (str(uuid.uuid4()), 'order_created',
             json.dumps({'order_id': order_id, 'customer_id': customer_id, 'total': total})),
        )
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.autocommit = True
    return order_id


def process_outbox(conn, batch_size: int = 10) -> int:
    """Process pending outbox events (simulates a Lambda or worker)."""
    cur = conn.cursor()
    conn.autocommit = False
    try:
        # Fetch unprocessed events
        cur.execute("""
            SELECT id, event_type, payload, created_at
            FROM ch4_outbox.outbox
            WHERE processed_at IS NULL
            ORDER BY created_at
            LIMIT %s;
        """, (batch_size,))
        events = cur.fetchall()

        for event in events:
            # Simulate processing (send email, publish to EventBridge, etc.)
            print(f"  Processing: {event['event_type']} - {event['payload']}")

            # Mark as processed
            cur.execute(
                "UPDATE ch4_outbox.outbox SET processed_at = now() WHERE id = %s;",
                (str(event['id']),),
            )
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.autocommit = True
    return len(events)


def main():
    parser = argparse.ArgumentParser(description="Demo: transactional outbox pattern")
    parser.add_argument("--cluster-id", required=True)
    parser.add_argument("--region", default="us-east-1")
    args = parser.parse_args()

    conn = connect(args.cluster_id, args.region)
    conn.autocommit = True
    cur = conn.cursor()

    # Setup
    print("=== Setup ===")
    cur.execute("DROP SCHEMA IF EXISTS ch4_outbox CASCADE;")
    cur.execute("CREATE SCHEMA ch4_outbox;")
    cur.execute("""
        CREATE TABLE ch4_outbox.orders (
            id uuid PRIMARY KEY,
            customer_id uuid NOT NULL,
            total numeric(10,2) NOT NULL,
            created_at timestamptz DEFAULT now()
        );
    """)
    cur.execute("""
        CREATE TABLE ch4_outbox.outbox (
            id uuid PRIMARY KEY,
            event_type varchar(100) NOT NULL,
            payload text NOT NULL,
            created_at timestamptz NOT NULL,
            processed_at timestamptz
        );
    """)
    print("  Created orders and outbox tables")

    # Create some orders (each writes to outbox atomically)
    print("\n=== Creating orders with outbox events ===")
    customer_id = str(uuid.uuid4())
    order1 = create_order_with_event(conn, customer_id, 49.99)
    print(f"  Order 1: {order1}")
    order2 = create_order_with_event(conn, customer_id, 129.50)
    print(f"  Order 2: {order2}")

    # Show pending events
    cur.execute("SELECT count(*) AS cnt FROM ch4_outbox.outbox WHERE processed_at IS NULL;")
    print(f"\n  Pending outbox events: {cur.fetchone()['cnt']}")

    # Process the outbox (simulates a Lambda worker)
    print("\n=== Processing outbox (simulates Lambda worker) ===")
    processed = process_outbox(conn)
    print(f"  Processed {processed} events")

    # Verify all processed
    cur.execute("SELECT count(*) AS cnt FROM ch4_outbox.outbox WHERE processed_at IS NULL;")
    print(f"  Remaining pending: {cur.fetchone()['cnt']}")

    # Cleanup
    print("\n=== Cleanup ===")
    cur.execute("DROP SCHEMA ch4_outbox CASCADE;")
    print("  Dropped ch4_outbox schema")

    cur.close()
    conn.close()
    print("\nDone!")


if __name__ == "__main__":
    main()
