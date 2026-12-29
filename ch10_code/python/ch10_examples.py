#!/usr/bin/env python3
"""Amazon Aurora DSQL: The Definitive Guide, by Wendy L. Wise

Chapter 10 experiments: latency, cross-Region consistency, a cross-Region
write conflict, and the DPU estimate for a multi-Region write.
"""
import argparse
import statistics
import time
from itertools import permutations

import psycopg2

from dsql_helper import cluster_arg, connect, execute_with_retry

SETUP = [
    "CREATE SCHEMA IF NOT EXISTS ch10",
    """CREATE TABLE IF NOT EXISTS ch10.counters (
           id text PRIMARY KEY,
           n  bigint NOT NULL
       )""",
    """CREATE TABLE IF NOT EXISTS ch10.accounts (
           id      bigint PRIMARY KEY,
           balance numeric(12,2) NOT NULL
       )""",
    """CREATE TABLE IF NOT EXISTS ch10.events (
           id      uuid PRIMARY KEY DEFAULT gen_random_uuid(),
           payload text NOT NULL
       )""",
    """INSERT INTO ch10.counters VALUES ('ryw', 0), ('latency', 0)
       ON CONFLICT (id) DO NOTHING""",
    """INSERT INTO ch10.accounts VALUES (1, 100.00)
       ON CONFLICT (id) DO NOTHING""",
]


def setup(conn):
    """Create the tables once. Every Region sees them."""
    for sql in SETUP:
        execute_with_retry(conn, sql)


def timed(fn):
    start = time.perf_counter()
    fn()
    return (time.perf_counter() - start) * 1000


def summarize(label, samples):
    p50 = statistics.median(samples)
    p99 = statistics.quantiles(samples, n=100)[98]
    print(f"  {label:<22} p50 {p50:7.1f} ms   p99 {p99:7.1f} ms")


def latency(conns, rounds):
    """Time a baseline query, a read, an update, and a commit per endpoint."""
    print("\n== Latency (trust only the Region you're running in)")
    for region, conn in conns.items():
        base, read, update, commit = [], [], [], []
        with conn.cursor() as cur:
            for _ in range(rounds):
                base.append(timed(lambda: cur.execute("SELECT 1")))
                read.append(timed(lambda: cur.execute(
                    "SELECT n FROM ch10.counters WHERE id = 'latency'")))
                # Send BEGIN ourselves so COMMIT can be timed on its own
                cur.execute("BEGIN")
                update.append(timed(lambda: cur.execute(
                    "UPDATE ch10.counters SET n = n + 1 "
                    "WHERE id = 'latency'")))
                commit.append(timed(lambda: cur.execute("COMMIT")))
        print(f" {region}")
        summarize("SELECT 1 (baseline)", base)
        summarize("SELECT by key", read)
        summarize("UPDATE before commit", update)
        summarize("COMMIT", commit)


def read_your_writes(writer, reader, rounds=100):
    """Commit in one Region, then read at once from the other."""
    stale = 0
    with writer.cursor() as w, reader.cursor() as r:
        for n in range(rounds):
            w.execute(
                "UPDATE ch10.counters SET n = %s WHERE id = 'ryw'", (n,))
            r.execute("SELECT n FROM ch10.counters WHERE id = 'ryw'")
            if r.fetchone()[0] != n:
                stale += 1
    return stale


def consistency(conns, rounds):
    print("\n== Consistency: commit in one Region, read from another")
    for (w_region, w), (r_region, r) in permutations(conns.items(), 2):
        stale = read_your_writes(w, r, rounds)
        print(f"  {w_region} -> {r_region}: {stale} stale reads "
              f"in {rounds} rounds")


def conflict(conns, _rounds):
    print("\n== Conflict: update the same row from two Regions")
    (r1, c1), (r2, c2) = list(conns.items())[:2]
    debit = "UPDATE ch10.accounts SET balance = balance - 10 WHERE id = 1"
    with c1.cursor() as first, c2.cursor() as second:
        first.execute("BEGIN")
        second.execute("BEGIN")
        first.execute(debit)
        print(f"  {r1}: UPDATE returned")
        second.execute(debit)
        print(f"  {r2}: UPDATE returned, with no blocking")
        first.execute("COMMIT")
        print(f"  {r1}: COMMIT succeeded")
        try:
            second.execute("COMMIT")
            print(f"  {r2}: COMMIT succeeded, which wasn't expected")
        except psycopg2.errors.SerializationFailure as e:
            message = str(e).splitlines()[0]
            print(f"  {r2}: COMMIT failed with {e.pgcode}: {message}")
            second.execute("ROLLBACK")
    execute_with_retry(c2, debit)
    print(f"  {r2}: retry committed")


def insert_dpus(conn):
    """Return the DPU lines from EXPLAIN ANALYZE VERBOSE for one INSERT."""
    with conn.cursor() as cur:
        cur.execute("EXPLAIN ANALYZE VERBOSE "
                    "INSERT INTO ch10.events (payload) "
                    "VALUES (repeat('x', 4096))")
        return [line for (line,) in cur.fetchall() if "DPU" in line]


def cost(conns, compare):
    print("\n== Cost: DPU estimate for one 4 KB INSERT")
    region, conn = next(iter(conns.items()))
    print(f" multi-Region ({region})")
    print("\n".join(insert_dpus(conn)))
    if compare:
        single = connect(*compare)
        try:
            setup(single)
            print(f" single-Region ({compare[0]})")
            print("\n".join(insert_dpus(single)))
        finally:
            single.close()


def main():
    parser = argparse.ArgumentParser(description="Chapter 10 experiments")
    parser.add_argument("--cluster", type=cluster_arg, action="append",
                        required=True, metavar="REGION=ID",
                        help="One per peer Region")
    parser.add_argument("--compare", type=cluster_arg, metavar="REGION=ID",
                        help="A single-Region cluster for the cost experiment")
    parser.add_argument("--rounds", type=int, default=100)
    parser.add_argument("--only", choices=[
        "latency", "consistency", "conflict", "cost"])
    args = parser.parse_args()
    if len(dict(args.cluster)) < 2:
        parser.error("pass --cluster once for each of at least two Regions")
    if args.rounds < 2:
        parser.error("--rounds must be at least 2")

    conns = {}
    try:
        # Create the tables before opening the other connections, so their
        # sessions don't start with an out-of-date catalog (OC001)
        for region, cluster_id in args.cluster:
            conns[region] = connect(region, cluster_id)
            if len(conns) == 1:
                setup(conns[region])
        for name, run in (("latency", latency), ("consistency", consistency),
                          ("conflict", conflict)):
            if args.only in (None, name):
                run(conns, args.rounds)
        if args.only in (None, "cost"):
            cost(conns, args.compare)
    finally:
        for conn in conns.values():
            conn.close()


if __name__ == "__main__":
    main()
