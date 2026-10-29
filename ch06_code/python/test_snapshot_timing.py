#!/usr/bin/env python3
"""Amazon Aurora DSQL: The Definitive Guide, by Wendy L. Wise

Chapter 6: Isolation, Consistency, and Concurrency

Verifies WHEN DSQL establishes a transaction's snapshot (tau_start): at BEGIN,
or at the first statement that actually reads or writes?

Verified behavior against a live cluster: DSQL establishes the snapshot at
BEGIN -- the OPPOSITE of PostgreSQL Repeatable Read, which defers the snapshot
to the first statement. A row committed by another session after your BEGIN is
invisible to your transaction even if your first SELECT runs later. This script
proves it with a discriminating experiment:

    Session A: BEGIN                     (open a transaction, read nothing yet)
    Session B: INSERT 'after_begin'; COMMIT   (commits AFTER A's BEGIN)
    Session A: <first> SELECT            (does A see 'after_begin'?)
        - misses it   -> snapshot was taken at BEGIN (verified DSQL behavior)
        - sees it     -> snapshot was taken at the first statement (PostgreSQL-style)
    Session B: INSERT 'after_read'; COMMIT     (commits AFTER A's first read)
    Session A: SELECT again              (must NOT see 'after_read' -> frozen)

This script is self-contained. By default it will create a cluster, run the
probe, and delete the cluster.

Usage:
    python test_snapshot_timing.py --region us-east-1
    python test_snapshot_timing.py --cluster-id <id> --keep
"""
import argparse
import time
import boto3
import psycopg2


# ---------------------------------------------------------------------------
# Cluster lifecycle
# ---------------------------------------------------------------------------

def create_cluster(client, region, name):
    """Create a single-region cluster and poll until ACTIVE. Returns cluster id."""
    print(f"Creating cluster in {region}...")
    resp = client.create_cluster(
        deletionProtectionEnabled=False,
        tags={"Name": name, "Environment": "dev"},
    )
    cluster_id = resp["identifier"]
    print(f"  Identifier: {cluster_id}")
    print(f"  Status:     {resp['status']}")

    print("Waiting for cluster to become ACTIVE...")
    while True:
        status = client.get_cluster(identifier=cluster_id)["status"]
        if status == "ACTIVE":
            break
        if status == "FAILED":
            raise RuntimeError("Cluster creation failed.")
        time.sleep(5)
    print(f"  Cluster {cluster_id} is ACTIVE.\n")
    return cluster_id


def delete_cluster(client, cluster_id, region):
    """Delete the cluster (best effort)."""
    print(f"\nDeleting cluster {cluster_id} in {region}...")
    try:
        cluster = client.get_cluster(identifier=cluster_id)
    except client.exceptions.ResourceNotFoundException:
        print("  Cluster not found, nothing to delete.")
        return
    if cluster["status"] in ("DELETED", "DELETING"):
        print(f"  Cluster is already {cluster['status']}.")
        return
    if cluster.get("deletionProtectionEnabled"):
        client.update_cluster(identifier=cluster_id, deletionProtectionEnabled=False)
        while client.get_cluster(identifier=cluster_id)["status"] != "ACTIVE":
            time.sleep(3)
    client.delete_cluster(identifier=cluster_id)
    print("  Delete initiated.")


def connect(cluster_id, region):
    """Connect to DSQL as admin and return a psycopg2 connection."""
    endpoint = f"{cluster_id}.dsql.{region}.on.aws"
    client = boto3.client("dsql", region_name=region)
    token = client.generate_db_connect_admin_auth_token(endpoint, region)
    return psycopg2.connect(
        host=endpoint,
        port=5432,
        dbname="postgres",
        user="admin",
        password=token,
        sslmode="require",
    )


# ---------------------------------------------------------------------------
# Snapshot-timing probe
# ---------------------------------------------------------------------------

SCHEMA = "ch6_snapshot"


def commit_row(cluster_id, region, key):
    """Session B: insert one row and commit it on its own connection."""
    b = connect(cluster_id, region)
    b.autocommit = True
    try:
        with b.cursor() as cur:
            cur.execute(
                f"INSERT INTO {SCHEMA}.marker (key) VALUES (%s);", (key,)
            )
    finally:
        b.close()


def a_sees(cur, key):
    """Return True if Session A's current snapshot sees a row with this key."""
    cur.execute(f"SELECT count(*) FROM {SCHEMA}.marker WHERE key = %s;", (key,))
    return cur.fetchone()[0] > 0


def probe_snapshot_timing(cluster_id, region, gap_seconds):
    print("=" * 70)
    print("PROBE — When is the snapshot (tau_start) established?")
    print("=" * 70)

    # Setup: a marker table with a baseline row committed BEFORE A begins.
    setup = connect(cluster_id, region)
    setup.autocommit = True
    with setup.cursor() as cur:
        cur.execute(f"DROP SCHEMA IF EXISTS {SCHEMA} CASCADE;")
        cur.execute(f"CREATE SCHEMA {SCHEMA};")
        cur.execute(f"""
            CREATE TABLE {SCHEMA}.marker (
                key TEXT PRIMARY KEY
            );""")
        cur.execute(f"INSERT INTO {SCHEMA}.marker (key) VALUES ('seed');")
    setup.close()

    # Session A drives an explicit transaction. autocommit=True so our explicit
    # BEGIN opens a real server-side transaction that the driver won't wrap or
    # close behind our back -- essential for testing BEGIN-vs-first-statement.
    conn_a = connect(cluster_id, region)
    conn_a.autocommit = True
    sees_after_begin = None
    sees_after_read = None
    sees_seed = None
    try:
        cur_a = conn_a.cursor()

        # 1. Open the transaction. Read NOTHING yet.
        cur_a.execute("BEGIN;")
        print(f"\n  [A] BEGIN issued (no read yet). Waiting {gap_seconds}s...")
        if gap_seconds:
            time.sleep(gap_seconds)

        # 2. Session B commits a row AFTER A's BEGIN, BEFORE A's first read.
        commit_row(cluster_id, region, "after_begin")
        print("  [B] committed row 'after_begin' (while A is open, pre-read)")

        # 3. A's FIRST statement that reads -- this is where tau_start lands
        #    IF the chapter's claim is correct.
        sees_after_begin = a_sees(cur_a, "after_begin")
        sees_seed = a_sees(cur_a, "seed")
        print(f"  [A] first SELECT -> sees 'seed': {sees_seed}, "
              f"sees 'after_begin': {sees_after_begin}")

        # 4. Session B commits another row AFTER A's first read.
        commit_row(cluster_id, region, "after_read")
        print("  [B] committed row 'after_read' (after A's first read)")

        # 5. A reads again -- its snapshot should now be frozen.
        sees_after_read = a_sees(cur_a, "after_read")
        print(f"  [A] second SELECT -> sees 'after_read': {sees_after_read}")

        cur_a.execute("COMMIT;")

        # Sanity: a brand-new transaction sees everything committed so far.
        fresh_sees_all = a_sees(cur_a, "after_begin") and a_sees(cur_a, "after_read")
        print(f"  [A] after COMMIT, a fresh read sees both later rows: {fresh_sees_all}")
    finally:
        conn_a.close()
        cleanup = connect(cluster_id, region)
        cleanup.autocommit = True
        with cleanup.cursor() as cur:
            cur.execute(f"DROP SCHEMA IF EXISTS {SCHEMA} CASCADE;")
        cleanup.close()

    # Interpretation
    print()
    snapshot_at_first_statement = (
        sees_seed and sees_after_begin and not sees_after_read
    )
    snapshot_at_begin = (
        sees_seed and not sees_after_begin and not sees_after_read
    )
    if snapshot_at_begin:
        print("  RESULT: A did NOT see 'after_begin' (committed after BEGIN) and")
        print("          did not see 'after_read'. The snapshot was taken at")
        print("          BEGIN -- the verified DSQL behavior (unlike PostgreSQL,")
        print("          which would defer the snapshot to the first statement).")
    elif snapshot_at_first_statement:
        print("  RESULT: A saw 'after_begin' but NOT 'after_read'. The snapshot")
        print("          was taken at A's FIRST STATEMENT (PostgreSQL-style), NOT")
        print("          at BEGIN -- this would contradict the verified behavior.")
    else:
        print("  RESULT: Unexpected visibility pattern (see above). Snapshot")
        print("          isolation may not be behaving as documented; re-run.")
    return snapshot_at_begin


# ---------------------------------------------------------------------------
# Main
# ---------------------------------------------------------------------------

def main():
    parser = argparse.ArgumentParser(
        description="Verify when DSQL establishes a transaction snapshot (Chapter 6)"
    )
    parser.add_argument("--region", default="us-east-1")
    parser.add_argument("--cluster-id", default=None,
                        help="Use an existing cluster instead of creating one")
    parser.add_argument("--name", default="dsql-book-ch6",
                        help="Name tag for a newly created cluster")
    parser.add_argument("--keep", action="store_true",
                        help="Do not delete the cluster when finished")
    parser.add_argument("--gap-seconds", type=int, default=2,
                        help="Seconds to wait between A's BEGIN and its first read")
    args = parser.parse_args()

    client = boto3.client("dsql", region_name=args.region)

    created_here = args.cluster_id is None
    cluster_id = args.cluster_id or create_cluster(client, args.region, args.name)

    try:
        conn = connect(cluster_id, args.region)
        with conn.cursor() as cur:
            cur.execute("SELECT version();")
            print(f"Connected. DSQL version: {cur.fetchone()[0]}")
        conn.close()
        print("Chapter: 6 — Isolation, Consistency, and Concurrency\n")

        snapshot_at_begin = probe_snapshot_timing(cluster_id, args.region, args.gap_seconds)

        print("\n" + "=" * 70)
        print("SUMMARY")
        print("=" * 70)
        print(f"  Snapshot established at BEGIN (not first statement): {snapshot_at_begin}")
        print()
        if snapshot_at_begin:
            print("  ✓ VERIFIED: DSQL takes the snapshot at BEGIN, not at the first")
            print("    reading/writing statement. This is the OPPOSITE of PostgreSQL")
            print("    Repeatable Read. Don't let a transaction sit idle after BEGIN —")
            print("    the gap only ages the snapshot and widens the conflict window.")
        else:
            print("  ⚠️  Observed behavior differs from the verified result — review")
            print("     the probe output above before updating ch06.asciidoc.")
    finally:
        if created_here and not args.keep:
            delete_cluster(client, cluster_id, args.region)
        elif args.keep:
            print(f"\n--keep set: leaving cluster {cluster_id} running.")
            print(f"Delete later with: aws dsql delete-cluster "
                  f"--identifier {cluster_id} --region {args.region}")


if __name__ == "__main__":
    main()
