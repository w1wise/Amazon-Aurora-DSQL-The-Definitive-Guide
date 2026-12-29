#!/usr/bin/env python3
"""Amazon Aurora DSQL: The Definitive Guide, by Wendy L. Wise

Transactional outbox pattern: hand events to other systems reliably.

Triggers run inside your transaction, so use one when the side effect stays
in the database. Use an outbox when the event has to leave it.

The order and its event commit atomically. A worker then claims pending
events with SELECT ... FOR UPDATE, so two workers that grab the same events
collide on those rows: one commits, the other gets an OCC conflict (40001)
and retries with a fresh snapshot. In production you can also stream the
outbox table with DSQL change data capture (CDC) instead of polling it.
"""
import argparse
import json
import random
import time
import uuid

import psycopg2

from dsql_helper import connect

MAX_ATTEMPTS = 5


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
        # Write the event to the outbox table in the same transaction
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


def claim_batch(conn, batch_size: int = 10) -> list:
    """Claim pending events and mark them processed in one transaction.

    FOR UPDATE puts the claimed rows in the commit-time conflict check, so
    only one worker can claim a given event. Retries OCC conflicts.
    """
    for attempt in range(MAX_ATTEMPTS):
        cur = conn.cursor()
        conn.autocommit = False
        try:
            cur.execute("""
                SELECT id, event_type, payload
                FROM ch4_outbox.outbox
                WHERE processed_at IS NULL
                ORDER BY created_at
                LIMIT %s
                FOR UPDATE;
            """, (batch_size,))
            events = cur.fetchall()
            for event in events:
                cur.execute(
                    "UPDATE ch4_outbox.outbox SET processed_at = now() WHERE id = %s;",
                    (str(event['id']),),
                )
            conn.commit()
            return events
        except psycopg2.errors.SerializationFailure:
            conn.rollback()
            print(f"  OCC conflict claiming events, retry {attempt + 1}")
            time.sleep(random.uniform(0, 0.02 * 2 ** attempt))
        except Exception:
            conn.rollback()
            raise
        finally:
            conn.autocommit = True
    raise RuntimeError("could not claim outbox events")


def process_outbox(conn, batch_size: int = 10) -> int:
    """Process pending outbox events (simulates a Lambda or worker)."""
    events = claim_batch(conn, batch_size)
    # Side effects run AFTER the claim commits, outside the transaction, so a
    # retry can never send the same email twice.
    for event in events:
        print(f"  Processing: {event['event_type']} - {event['payload']}")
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
