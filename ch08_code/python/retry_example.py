#!/usr/bin/env python3
"""Amazon Aurora DSQL: The Definitive Guide, by Wendy L. Wise

The Chapter 8 retry wrapper: retries OCC conflicts and dropped connections.

The demo points many threads at one hot counter row and has each one do a
read-modify-write. That's the worst case from Chapter 7, on purpose. Every
conflict is retried, and at the end the counter must equal the number of
increments, which proves no update was lost.
"""
import random
import threading
import time
from concurrent.futures import ThreadPoolExecutor

import psycopg
from psycopg_pool import PoolTimeout

from dsql_helper import base_parser
from pool_example import make_pool

MAX_ATTEMPTS = 8
BASE_DELAY = 0.02
MAX_DELAY = 2.0


def run_with_retries(pool, work, max_attempts=MAX_ATTEMPTS):
    """Run work(conn) in a transaction, retrying OCC conflicts and dropped connections.

    work must be safe to repeat: read-only, or protected by an idempotency key.
    """
    for attempt in range(max_attempts):
        try:
            with pool.connection() as conn:
                with conn.transaction():
                    return work(conn)
        except psycopg.errors.SerializationFailure:
            pass                          # OCC conflict (40001): retry
        except PoolTimeout:
            raise                         # can't connect: don't retry
        except psycopg.OperationalError:
            pass                          # dropped: the pool replaces it
        except psycopg.errors.InternalError_ as e:
            if e.sqlstate != "XX000":     # server unavailable: retry
                raise
        if attempt == max_attempts - 1:
            raise RuntimeError(
                "transaction did not succeed within retry budget")
        ceiling = min(MAX_DELAY, BASE_DELAY * (2 ** attempt))
        time.sleep(random.uniform(0, ceiling))


class AttemptCounter:
    def __init__(self):
        self._lock = threading.Lock()
        self.attempts = 0

    def bump(self):
        with self._lock:
            self.attempts += 1


def main():
    parser = base_parser("Retry OCC conflicts on a hot row")
    parser.add_argument("--workers", type=int, default=8)
    parser.add_argument("--increments", type=int, default=25, help="Increments per worker")
    args = parser.parse_args()

    pool = make_pool(args.cluster_id, args.region, args.user, max_size=max(args.workers, 2))
    pool.wait(timeout=30)
    counter = AttemptCounter()

    def reset(conn):
        conn.execute("UPDATE myapp.counters SET n = 0 WHERE name = 'retry_demo'")

    run_with_retries(pool, reset)

    def increment(conn):
        # Deliberate read-modify-write on one hot row. Chapter 7 explains why a
        # relative UPDATE (SET n = n + 1) is the better choice in real code.
        counter.bump()
        n = conn.execute(
            "SELECT n FROM myapp.counters WHERE name = 'retry_demo'"
        ).fetchone()[0]
        conn.execute(
            "UPDATE myapp.counters SET n = %s WHERE name = 'retry_demo'", (n + 1,)
        )

    gave_up = AttemptCounter()

    def worker(_):
        for _ in range(args.increments):
            # A bigger budget than usual, because this demo manufactures contention.
            # Even so, a hot row can exhaust it. Count those instead of crashing:
            # a transaction that gives up is exactly what a hot row costs you.
            try:
                run_with_retries(pool, increment, max_attempts=20)
            except RuntimeError:
                gave_up.bump()

    expected = args.workers * args.increments
    print(f"{args.workers} workers x {args.increments} increments = {expected} commits on one row...")
    start = time.monotonic()
    with ThreadPoolExecutor(max_workers=args.workers) as executor:
        list(executor.map(worker, range(args.workers)))
    elapsed = time.monotonic() - start

    final = run_with_retries(
        pool,
        lambda conn: conn.execute(
            "SELECT n FROM myapp.counters WHERE name = 'retry_demo'"
        ).fetchone()[0],
    )
    pool.close()

    committed = expected - gave_up.attempts
    retries = counter.attempts - committed
    print(f"\nFinished in {elapsed:.2f}s")
    print(f"  Attempts:        {counter.attempts}")
    print(f"  Retries:         {retries} ({retries / max(committed, 1):.1f} per commit)")
    print(f"  Gave up:         {gave_up.attempts} (retry budget exhausted)")
    print(f"  Final counter:   {final} (expected {committed} committed increments)")
    print("  Result:          " + ("no lost updates" if final == committed else "MISMATCH"))
    print("\nTry --workers 1 to see zero retries, then raise it and watch retries climb.")
    print("That's the hot-row anti-pattern from Chapter 7, and every retry holds a")
    print("pooled connection for another round.")


if __name__ == "__main__":
    main()
