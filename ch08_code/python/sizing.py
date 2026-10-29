#!/usr/bin/env python3
"""Amazon Aurora DSQL: The Definitive Guide, by Wendy L. Wise

Size a connection pool with Little's Law and check the fleet against DSQL's limits.

No AWS access needed. The defaults reproduce the worked example in Chapter 8:

    python sizing.py
    python sizing.py --tps 2000 --txn-ms 15 --instances 120
"""
import argparse
import math

CONNECTION_LIMIT = 10_000   # default per cluster, adjustable through AWS Support
BURST = 1_000               # connection burst capacity, not adjustable
RATE = 100                  # new connections per second, not adjustable


def main():
    parser = argparse.ArgumentParser(description="DSQL pool sizing calculator")
    parser.add_argument("--tps", type=float, default=500, help="Transactions/sec per instance")
    parser.add_argument("--txn-ms", type=float, default=20,
                        help="Average time a transaction holds a connection, in ms")
    parser.add_argument("--headroom", type=float, default=2.0, help="Burst multiplier")
    parser.add_argument("--instances", type=int, default=60, help="Instances at peak")
    parser.add_argument("--deploy-multiplier", type=float, default=2.0,
                        help="Instance multiplier during a rolling deploy (old + new)")
    parser.add_argument("--min-size", type=int, default=2, help="Pool min_size per instance")
    parser.add_argument("--limit", type=int, default=CONNECTION_LIMIT)
    args = parser.parse_args()

    busy = args.tps * args.txn_ms / 1000
    max_size = max(1, math.ceil(busy * args.headroom))
    steady = max_size * args.instances
    deploy = math.ceil(steady * args.deploy_multiplier)

    print("Per instance (Little's Law)")
    print(f"  {args.tps:g} tx/s x {args.txn_ms:g} ms = {busy:.1f} connections busy")
    print(f"  x {args.headroom:g} headroom       = max_size {max_size}")

    print("\nFleet")
    rows = [
        ("Per-instance max_size", f"{max_size:,}"),
        ("Instances at peak", f"{args.instances:,}"),
        ("Peak connections in steady state", f"{steady:,}"),
        ("Peak during a rolling deploy (old + new)", f"{deploy:,}"),
        ("Cluster limit", f"{args.limit:,}"),
    ]
    for label, value in rows:
        print(f"  {label:42} {value:>8}")
    print(f"\n  Worst case uses {deploy / args.limit:.0%} of the connection limit.")
    if deploy > args.limit * 0.8:
        print("  That's close. Request a quota increase before you need it.")

    # Cold start: every instance opens min_size connections at once.
    cold = args.min_size * args.instances
    wait = max(0.0, (cold - BURST) / RATE)
    print("\nCold start (every instance opens min_size at once)")
    print(f"  {args.instances} instances x min_size {args.min_size} = {cold:,} connections")
    if wait == 0:
        print(f"  Fits inside the {BURST:,} connection burst.")
    else:
        print(f"  Exceeds the {BURST:,} burst. The last instances wait about {wait:.0f}s "
              f"at {RATE} connections/sec.")


if __name__ == "__main__":
    main()
