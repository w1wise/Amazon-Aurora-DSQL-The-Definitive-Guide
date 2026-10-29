#!/usr/bin/env python3
"""Amazon Aurora DSQL: The Definitive Guide, by Wendy L. Wise

Chapter 7: Optimistic Concurrency Control in Practice. Runs the chapter's
examples against a live cluster:

  1. A deterministic write-write conflict (simulate_conflict)
  2. Disjoint write sets that both commit
  3. Hot-row contention from several threads, with and without the retry wrapper
  4. SELECT ... FOR UPDATE seat reservation (exactly one winner)
  5. Idempotency keys (a retried charge applies once)
  6. A sharded counter that removes the hot row

Usage:
    python ch07_examples.py --cluster-id <cluster-id> [--region us-east-1]
"""
import argparse
import random
import threading

import psycopg2

from dsql_helper import connect
from retry import run_in_transaction

SCHEMA = "ch7_demo"


class SeatTaken(Exception):
    pass


def setup(cluster_id, region):
    conn = connect(cluster_id, region)
    conn.autocommit = True
    cur = conn.cursor()
    cur.execute(f"DROP SCHEMA IF EXISTS {SCHEMA} CASCADE")
    cur.execute(f"CREATE SCHEMA {SCHEMA}")
    for ddl in [
        f"CREATE TABLE {SCHEMA}.inventory (sku TEXT PRIMARY KEY, quantity INT NOT NULL)",
        f"CREATE TABLE {SCHEMA}.seats (seat_id TEXT PRIMARY KEY, holder TEXT)",
        f"""CREATE TABLE {SCHEMA}.processed_payments (
                idempotency_key TEXT PRIMARY KEY,
                charged_cents   INT NOT NULL,
                created_at      TIMESTAMPTZ DEFAULT now())""",
        f"CREATE TABLE {SCHEMA}.accounts (id INT PRIMARY KEY, balance INT NOT NULL)",
        f"""CREATE TABLE {SCHEMA}.counter_shards (
                name TEXT, shard INT, n BIGINT NOT NULL,
                PRIMARY KEY (name, shard))""",
    ]:
        cur.execute(ddl)
    cur.execute(f"INSERT INTO {SCHEMA}.inventory VALUES ('widget', 1000)")
    cur.execute(f"INSERT INTO {SCHEMA}.seats VALUES ('12A', NULL)")
    cur.execute(f"INSERT INTO {SCHEMA}.accounts VALUES (1, 100000)")
    cur.execute(f"INSERT INTO {SCHEMA}.counter_shards "
                f"SELECT 'page_views', s, 0 FROM generate_series(0, 15) s")
    return conn


def simulate_conflict(cluster_id, region):
    """Two connections write the same row; the second commit must fail."""
    a = connect(cluster_id, region)
    b = connect(cluster_id, region)
    try:
        ca, cb = a.cursor(), b.cursor()
        ca.execute(f"UPDATE {SCHEMA}.inventory SET quantity = 8 WHERE sku = 'widget'")
        cb.execute(f"UPDATE {SCHEMA}.inventory SET quantity = 7 WHERE sku = 'widget'")
        a.commit()
        try:
            b.commit()
            return False, "B committed without conflict"
        except psycopg2.errors.SerializationFailure as e:
            b.rollback()
            return True, f"{e.pgcode}: {e.diag.message_primary}"
    finally:
        a.close()
        b.close()


def disjoint_writes(cluster_id, region):
    """Two transactions insert different keys; both commit."""
    a = connect(cluster_id, region)
    b = connect(cluster_id, region)
    try:
        a.cursor().execute(f"INSERT INTO {SCHEMA}.inventory VALUES ('sprocket', 3)")
        b.cursor().execute(f"INSERT INTO {SCHEMA}.inventory VALUES ('cog', 3)")
        a.commit()
        b.commit()
        return True, "both committed"
    except psycopg2.Error as e:
        return False, str(e).splitlines()[0]
    finally:
        a.close()
        b.close()


def hot_row(cluster_id, region, threads=8, per_thread=10, use_retry=True):
    """Decrement one row from many threads. Returns (successes, failures, retries)."""
    stats = {"ok": 0, "failed": 0, "retries": 0}
    lock = threading.Lock()

    def worker():
        conn = connect(cluster_id, region)
        try:
            for _ in range(per_thread):
                def work(cur):
                    cur.execute(f"UPDATE {SCHEMA}.inventory SET quantity = quantity - 1 "
                                f"WHERE sku = 'widget'")

                def count_retry(attempt, err):
                    with lock:
                        stats["retries"] += 1
                try:
                    if use_retry:
                        run_in_transaction(conn, work, max_attempts=20, on_retry=count_retry)
                    else:
                        with conn.cursor() as cur:
                            work(cur)
                        conn.commit()
                    with lock:
                        stats["ok"] += 1
                except psycopg2.Error:
                    conn.rollback()
                    with lock:
                        stats["failed"] += 1
        finally:
            conn.close()

    ts = [threading.Thread(target=worker) for _ in range(threads)]
    for t in ts:
        t.start()
    for t in ts:
        t.join()
    return stats


def reserve_seats(cluster_id, region, contenders=6):
    """Several users race for seat 12A with SELECT ... FOR UPDATE."""
    results = {}

    def contender(user_id):
        conn = connect(cluster_id, region)
        seat_id = "12A"

        def reserve_seat(cur):
            cur.execute(
                f"SELECT holder FROM {SCHEMA}.seats WHERE seat_id = %s FOR UPDATE",
                (seat_id,))
            if cur.fetchone()[0] is not None:
                raise SeatTaken(seat_id)
            cur.execute(
                f"UPDATE {SCHEMA}.seats SET holder = %s WHERE seat_id = %s",
                (user_id, seat_id))
        try:
            run_in_transaction(conn, reserve_seat, max_attempts=20)
            results[user_id] = "won"
        except SeatTaken:
            conn.rollback()
            results[user_id] = "seat taken"
        finally:
            conn.close()

    ts = [threading.Thread(target=contender, args=(f"user{i}",)) for i in range(contenders)]
    for t in ts:
        t.start()
    for t in ts:
        t.join()
    return results


def idempotent_charge(conn, idempotency_key, amount_cents, account_id=1):
    def charge_once(cur):
        cur.execute(
            f"INSERT INTO {SCHEMA}.processed_payments (idempotency_key, charged_cents) "
            "VALUES (%s, %s) ON CONFLICT (idempotency_key) DO NOTHING",
            (idempotency_key, amount_cents))
        if cur.rowcount == 0:
            return "already_charged"
        cur.execute(f"UPDATE {SCHEMA}.accounts SET balance = balance - %s WHERE id = %s",
                    (amount_cents, account_id))
        return "charged"
    return run_in_transaction(conn, charge_once)


def sharded_counter(cluster_id, region, threads=8, per_thread=10):
    retries = {"n": 0}
    lock = threading.Lock()

    def worker():
        conn = connect(cluster_id, region)
        try:
            for _ in range(per_thread):
                shard = random.randrange(16)

                def bump(cur):
                    cur.execute(f"UPDATE {SCHEMA}.counter_shards SET n = n + 1 "
                                f"WHERE name = 'page_views' AND shard = %s", (shard,))

                def count_retry(attempt, err):
                    with lock:
                        retries["n"] += 1
                run_in_transaction(conn, bump, max_attempts=20, on_retry=count_retry)
        finally:
            conn.close()

    ts = [threading.Thread(target=worker) for _ in range(threads)]
    for t in ts:
        t.start()
    for t in ts:
        t.join()
    return retries["n"]


def main():
    parser = argparse.ArgumentParser(description="Run the Chapter 7 OCC examples")
    parser.add_argument("--cluster-id", required=True)
    parser.add_argument("--region", default="us-east-1")
    args = parser.parse_args()
    cid, region = args.cluster_id, args.region

    admin = setup(cid, region)
    cur = admin.cursor()
    failures = 0

    def check(name, ok, detail):
        nonlocal failures
        print(f"  {'✓ PASS' if ok else '✗ FAIL'}  {name:<48} {detail}")
        failures += 0 if ok else 1

    print("1. Write-write conflict")
    ok, detail = simulate_conflict(cid, region)
    check("second committer gets 40001 / OC000", ok and "OC000" in detail, detail)

    print("2. Disjoint write sets")
    ok, detail = disjoint_writes(cid, region)
    check("different keys both commit", ok, detail)

    print("3. Hot row: 8 threads x 10 decrements of one row")
    no_retry = hot_row(cid, region, use_retry=False)
    check("without retries, some commits fail", no_retry["failed"] > 0,
          f"{no_retry['ok']} ok, {no_retry['failed']} failed")
    cur.execute(f"UPDATE {SCHEMA}.inventory SET quantity = 1000 WHERE sku = 'widget'")
    with_retry = hot_row(cid, region, use_retry=True)
    cur.execute(f"SELECT quantity FROM {SCHEMA}.inventory WHERE sku = 'widget'")
    final = cur.fetchone()[0]
    check("with run_in_transaction, all 80 commit", with_retry["ok"] == 80 and final == 920,
          f"{with_retry['ok']} ok, {with_retry['retries']} retries, quantity={final}")

    print("4. SELECT ... FOR UPDATE seat reservation")
    results = reserve_seats(cid, region)
    winners = [u for u, r in results.items() if r == "won"]
    cur.execute(f"SELECT holder FROM {SCHEMA}.seats WHERE seat_id = '12A'")
    holder = cur.fetchone()[0]
    check("exactly one contender wins the seat", len(winners) == 1 and holder == winners[0],
          f"winner={winners}, holder={holder}")

    print("5. Idempotency keys")
    conn = connect(cid, region)
    first = idempotent_charge(conn, "order-123", 2500)
    second = idempotent_charge(conn, "order-123", 2500)
    cur.execute(f"SELECT balance FROM {SCHEMA}.accounts WHERE id = 1")
    balance = cur.fetchone()[0]
    check("second call with the same key is a no-op",
          first == "charged" and second == "already_charged" and balance == 97500,
          f"{first}, {second}, balance={balance}")
    conn.close()

    print("6. Sharded counter (16 shards)")
    retries = sharded_counter(cid, region)
    cur.execute(f"SELECT sum(n) FROM {SCHEMA}.counter_shards WHERE name = 'page_views'")
    total = cur.fetchone()[0]
    check("80 increments counted", total == 80,
          f"total={total}, retries={retries} (hot row needed {with_retry['retries']})")

    cur.execute(f"DROP SCHEMA {SCHEMA} CASCADE")
    admin.close()
    print(f"\n{'✓ All Chapter 7 examples behaved as expected' if failures == 0 else f'⚠️  {failures} unexpected result(s)'}")


if __name__ == "__main__":
    main()
