#!/usr/bin/env python3
"""Amazon Aurora DSQL: The Definitive Guide, by Wendy L. Wise

A production-shaped connection pool: psycopg_pool plus the DSQL connector.

Runs a burst of concurrent reads through the pool and prints the pool's
statistics, so you can see how many connections it actually opened and how
long requests waited for one.
"""
import random
import time
from concurrent.futures import ThreadPoolExecutor

import aurora_dsql_psycopg as dsql
from psycopg_pool import ConnectionPool

from dsql_helper import base_parser, endpoint_for


def make_pool(cluster_id, region, user, min_size=2, max_size=20):
    # psycopg_pool already shortens each connection's lifetime by a random
    # amount of up to 5% (see psycopg_pool base.py). The per-instance jitter below spreads recycling
    # across instances that all started at the same moment.
    lifetime = 55 * 60 - random.randint(0, 5 * 60)

    return ConnectionPool(
        "",
        connection_class=dsql.DSQLConnection,       # fresh IAM token per connection
        kwargs={
            "host": endpoint_for(cluster_id, region),
            "region": region,
            "user": user,
            "autocommit": True,                     # no accidental SAVEPOINTs (dsql_helper.py)
        },
        min_size=min_size,                          # small, to protect the burst bucket
        max_size=max_size,                          # sized with Little's Law (sizing.py)
        max_lifetime=lifetime,                      # recycle before the 60-minute limit
        max_idle=10 * 60,                           # give idle connections back
        check=ConnectionPool.check_connection,      # replace dead connections on checkout
        open=True,
    )


def read_item(pool):
    with pool.connection() as conn:
        with conn.transaction():
            return conn.execute(
                "SELECT id, name FROM myapp.items ORDER BY random() LIMIT 1"
            ).fetchone()


def main():
    parser = base_parser("Run concurrent reads through a DSQL connection pool")
    parser.add_argument("--min-size", type=int, default=2)
    parser.add_argument("--max-size", type=int, default=20)
    parser.add_argument("--workers", type=int, default=50, help="Concurrent callers")
    parser.add_argument("--requests", type=int, default=1000, help="Total requests")
    args = parser.parse_args()

    print(f"Opening pool (min_size={args.min_size}, max_size={args.max_size})...")
    pool = make_pool(args.cluster_id, args.region, args.user, args.min_size, args.max_size)
    pool.wait(timeout=30)

    print(f"Running {args.requests} requests from {args.workers} concurrent callers...")
    start = time.monotonic()
    with ThreadPoolExecutor(max_workers=args.workers) as executor:
        results = list(executor.map(lambda _: read_item(pool), range(args.requests)))
    elapsed = time.monotonic() - start

    stats = pool.get_stats()
    pool.close()

    print(f"\nCompleted {len(results)} requests in {elapsed:.2f}s "
          f"({len(results) / elapsed:.0f} requests/sec)")
    print("\nPool statistics:")
    for key in ("connections_num", "pool_max", "requests_num", "requests_waiting",
                "requests_wait_ms", "usage_ms", "connections_errors"):
        print(f"  {key:20} {stats.get(key, 0)}")

    print("\nNote how connections_num stays at or under max_size even though "
          f"{args.workers} callers ran at once. The pool opened those connections "
          "once and lent them out, instead of spending the rate limit on every request.")


if __name__ == "__main__":
    main()
