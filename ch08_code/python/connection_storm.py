#!/usr/bin/env python3
"""Amazon Aurora DSQL: The Definitive Guide, by Wendy L. Wise

Simulate a connection storm and watch the rate limit at work.

Opens many connections as fast as it can, the way a cold fleet or a burst of
Lambda cold starts would. The cluster's burst bucket (1,000) absorbs the start
of the storm; after that, new connections are admitted at 100 per second and
the rest are rejected with 53400 "rate exceeded".

Run it twice to compare:

    --mode naive     each client tries once and gives up if rejected
    --mode backoff   each client retries with exponential backoff and jitter

Run this only against a test cluster. It deliberately spends the cluster's
connection rate budget, so anything else connecting to the cluster at the same
time will be rejected too. Wait a minute between runs so the burst bucket refills.
"""
import random
import statistics
import threading
import time
from concurrent.futures import ThreadPoolExecutor

import psycopg
import aurora_dsql_psycopg as dsql

from dsql_helper import base_parser, endpoint_for

MAX_ATTEMPTS = 10


def raise_open_file_limit(needed: int):
    """Let this process hold `needed` files open.

    Every connection uses a file descriptor, and many shells allow only 256
    per process (the macOS default). This changes the limit for this process
    only, not for your shell or your system.
    """
    try:
        import resource
    except ImportError:          # Windows has no per-process limit to raise
        return
    soft, hard = resource.getrlimit(resource.RLIMIT_NOFILE)
    if soft == resource.RLIM_INFINITY or soft >= needed:
        return
    try:
        resource.setrlimit(resource.RLIMIT_NOFILE, (needed, hard))
    except (ValueError, OSError):
        raise SystemExit(
            f"This run needs about {needed} open files, but the limit is {soft}.\n"
            f"Run 'ulimit -n {needed}' first, or use a smaller --connections value.")


def is_rate_exceeded(err: Exception) -> bool:
    # Errors raised during connection startup don't always carry a SQLSTATE,
    # so check the message too.
    return getattr(err, "sqlstate", None) == "53400" or "rate exceeded" in str(err)


def main():
    parser = base_parser("Simulate a connection storm against a test cluster")
    parser.add_argument("--connections", type=int, default=2000,
                        help="Connections to open (default is well past the 1,000 burst)")
    parser.add_argument("--workers", type=int, default=200,
                        help="Clients connecting at the same time")
    parser.add_argument("--mode", choices=["naive", "backoff"], default="naive")
    args = parser.parse_args()

    # One descriptor per connection, plus room for the AWS SDK and DNS lookups
    # that each concurrent client needs while it connects.
    raise_open_file_limit(args.connections + args.workers * 4 + 100)

    endpoint = endpoint_for(args.cluster_id, args.region)
    opened, lock = [], threading.Lock()
    rejections = 0

    def open_one(_):
        nonlocal rejections
        start = time.monotonic()
        for attempt in range(MAX_ATTEMPTS):
            try:
                conn = dsql.connect(host=endpoint, region=args.region, user=args.user,
                                    connect_timeout=10)
                with lock:
                    opened.append(conn)   # hold it open, like a real pool would
                return time.monotonic() - start
            except psycopg.OperationalError as err:
                if is_rate_exceeded(err):
                    with lock:
                        rejections += 1
                if args.mode == "naive" or attempt == MAX_ATTEMPTS - 1:
                    return None
                ceiling = min(10.0, 0.5 * (2 ** attempt))
                time.sleep(random.uniform(0, ceiling))
        return None

    print(f"Opening {args.connections} connections with {args.workers} concurrent "
          f"clients, mode={args.mode}...")
    start = time.monotonic()
    with ThreadPoolExecutor(max_workers=args.workers) as executor:
        results = list(executor.map(open_one, range(args.connections)))
    elapsed = time.monotonic() - start

    times = sorted(t for t in results if t is not None)
    failed = len(results) - len(times)

    print(f"\nStorm finished in {elapsed:.1f}s")
    print(f"  Opened:               {len(times)}")
    print(f"  Gave up:              {failed}")
    print(f"  53400 rejections:     {rejections}")
    if times:
        p99 = times[min(len(times) - 1, int(len(times) * 0.99))]
        print(f"  Time to connect p50:  {statistics.median(times):.2f}s")
        print(f"  Time to connect p99:  {p99:.2f}s")
        print(f"  Time to connect max:  {times[-1]:.2f}s")

    print(f"\nClosing {len(opened)} connections...")
    for conn in opened:
        conn.close()

    if args.mode == "naive":
        print("\nIn naive mode, every rejected client simply failed. In a real fleet those")
        print("are instances that can't serve traffic. Wait a minute, then try --mode backoff.")
    else:
        print("\nWith backoff, rejected clients waited and got in once the rate limit")
        print("allowed. Nobody failed, but the last clients waited. Compare the max time")
        print("to connect with (connections - 1,000) / 100 seconds, the chapter's estimate.")


if __name__ == "__main__":
    main()
