#!/usr/bin/env python3
"""Amazon Aurora DSQL: The Definitive Guide, by Wendy L. Wise

Chapter 6: Isolation, Consistency, and Concurrency

Verifies how DSQL responds to an isolation-level request. Verified behavior
against a live cluster: the level is fixed at Repeatable Read (snapshot
isolation). SERIALIZABLE is rejected by every mechanism (SQLSTATE 0A000).
SET TRANSACTION ISOLATION LEVEL is unsupported even for REPEATABLE READ. The
only accepted isolation-level statement is
SET SESSION CHARACTERISTICS AS TRANSACTION ISOLATION LEVEL REPEATABLE READ,
which is a no-op.

This script is self-contained. By default it will:
    1. Create a single-region DSQL cluster and poll until ACTIVE.
    2. On a FRESH connection per probe, try every standard way to set the level:
         - default_transaction_isolation (session GUC)
         - SET SESSION CHARACTERISTICS AS TRANSACTION ISOLATION LEVEL ...
         - SET TRANSACTION ISOLATION LEVEL ...
       for both SERIALIZABLE and REPEATABLE READ, recording whether DSQL raises
       an error (and its SQLSTATE/message) or accepts it, plus what
       `SHOW transaction_isolation` reports.
    3. Demonstrate that write skew still occurs at Repeatable Read (the only
       level) -- the anomaly you cannot ask the database to prevent.
    4. Delete the cluster.

Usage:
    # Full lifecycle (create -> verify -> delete):
    python test_set_serializable.py --region us-east-1

    # Reuse an existing cluster and leave it running:
    python test_set_serializable.py --cluster-id <id> --keep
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
    """Connect to DSQL as admin and return a psycopg2 connection.

    Left in the default (non-autocommit) mode so psycopg2 manages transaction
    boundaries. That matters here: `SET TRANSACTION ISOLATION LEVEL` must be the
    first statement of a transaction, and on error psycopg2 correctly tracks the
    aborted state so `conn.rollback()` clears it.
    """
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
# Probe 1 — how does DSQL respond to an isolation-level request?
# ---------------------------------------------------------------------------

def show_isolation(cluster_id, region):
    """Return the value of SHOW transaction_isolation on a fresh connection."""
    conn = connect(cluster_id, region)
    try:
        with conn.cursor() as cur:
            cur.execute("SHOW transaction_isolation;")
            return cur.fetchone()[0]
    finally:
        conn.close()


def try_request(cluster_id, region, label, statement, expect_reject):
    """Run one way of setting an isolation level on its OWN fresh connection, so
    no earlier probe's state can influence the result. Returns a result dict.

    `statement` is executed as the first statement of the transaction, so
    `SET TRANSACTION ISOLATION LEVEL ...` is valid.
    """
    conn = connect(cluster_id, region)
    error = None
    observed = None
    try:
        with conn.cursor() as cur:
            try:
                cur.execute(statement)
                cur.execute("SHOW transaction_isolation;")
                observed = cur.fetchone()[0]
                conn.commit()
            except psycopg2.Error as e:
                error = {
                    "sqlstate": e.pgcode,
                    "message": (e.diag.message_primary if e.diag else str(e)).strip(),
                }
                conn.rollback()
    finally:
        conn.close()

    print(f"  {label}")
    if error:
        print(f"      -> REJECTED (SQLSTATE {error['sqlstate']}): {error['message']}")
    else:
        print(f"      -> accepted; SHOW transaction_isolation = '{observed}'")

    rejected = error is not None
    as_expected = rejected == expect_reject
    return {
        "label": label,
        "error": error,
        "observed": observed,
        "rejected": rejected,
        "as_expected": as_expected,
    }


def probe_isolation_requests(cluster_id, region):
    """Probe every standard way to set an isolation level. Each runs on a fresh
    connection. Verified expectations (SQLSTATE 0A000 on rejection):
      - Any SERIALIZABLE request      -> rejected
      - SET TRANSACTION ... anything   -> rejected (statement unsupported)
      - SET SESSION CHARACTERISTICS ... REPEATABLE READ -> accepted (no-op)
    """
    print("=" * 70)
    print("PROBE 1 — Can you set the isolation level on DSQL?")
    print("=" * 70)
    print(f"\n  Default isolation on a fresh session: '{show_isolation(cluster_id, region)}'\n")

    # (label, statement, expect_reject)
    requests = [
        ("SET default_transaction_isolation = 'serializable' (session GUC)",
         "SET default_transaction_isolation = 'serializable';", True),
        ("SET SESSION CHARACTERISTICS AS TRANSACTION ISOLATION LEVEL SERIALIZABLE",
         "SET SESSION CHARACTERISTICS AS TRANSACTION ISOLATION LEVEL SERIALIZABLE;", True),
        ("SET TRANSACTION ISOLATION LEVEL SERIALIZABLE",
         "SET TRANSACTION ISOLATION LEVEL SERIALIZABLE;", True),
        # SET TRANSACTION is unsupported even for the level you already have --
        # confirms the rejection is about the statement, not just the level.
        ("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ",
         "SET TRANSACTION ISOLATION LEVEL REPEATABLE READ;", True),
        # The one accepted form: SET SESSION CHARACTERISTICS to the only level.
        ("SET SESSION CHARACTERISTICS AS TRANSACTION ISOLATION LEVEL REPEATABLE READ",
         "SET SESSION CHARACTERISTICS AS TRANSACTION ISOLATION LEVEL REPEATABLE READ;", False),
    ]
    return [try_request(cluster_id, region, label, stmt, expect_reject=expect)
            for label, stmt, expect in requests]


# ---------------------------------------------------------------------------
# Probe 2 — write skew at Repeatable Read (the only level)
# ---------------------------------------------------------------------------

def probe_write_skew(cluster_id, region):
    """Because SERIALIZABLE cannot be requested, the only level is Repeatable
    Read. Demonstrate the write-skew anomaly the chapter warns about: two
    transactions read the same aggregate and write DIFFERENT rows, so DSQL's
    write-write conflict detection sees nothing and both commit.
    """
    print("\n" + "=" * 70)
    print("PROBE 2 — Write skew at Repeatable Read (the only level)")
    print("=" * 70)

    schema = "ch6_serializable"
    setup = connect(cluster_id, region)
    setup.autocommit = True
    with setup.cursor() as cur:
        cur.execute(f"DROP SCHEMA IF EXISTS {schema} CASCADE;")
        cur.execute(f"CREATE SCHEMA {schema};")
        cur.execute(f"""
            CREATE TABLE {schema}.inventory (
                sku TEXT PRIMARY KEY,
                quantity INT NOT NULL
            );""")
        cur.execute(f"INSERT INTO {schema}.inventory VALUES ('widget', 10);")
    setup.close()

    conn_a = connect(cluster_id, region)
    conn_b = connect(cluster_id, region)
    a_committed = b_committed = False
    a_err = b_err = None
    try:
        cur_a = conn_a.cursor()
        cur_b = conn_b.cursor()

        # Both transactions read the same aggregate...
        cur_a.execute(f"SELECT sum(quantity) FROM {schema}.inventory;")
        cur_b.execute(f"SELECT sum(quantity) FROM {schema}.inventory;")
        total_a = cur_a.fetchone()[0]
        total_b = cur_b.fetchone()[0]
        print(f"\n  Session A sees sum(quantity) = {total_a}")
        print(f"  Session B sees sum(quantity) = {total_b}")

        # ...then each writes a DIFFERENT row based on that shared read.
        cur_a.execute(f"INSERT INTO {schema}.inventory VALUES ('sprocket', 3);")
        cur_b.execute(f"INSERT INTO {schema}.inventory VALUES ('cog', 3);")

        try:
            conn_a.commit()
            a_committed = True
        except psycopg2.Error as e:
            a_err = (e.diag.message_primary if e.diag else str(e)).strip()
            conn_a.rollback()
        try:
            conn_b.commit()
            b_committed = True
        except psycopg2.Error as e:
            b_err = (e.diag.message_primary if e.diag else str(e)).strip()
            conn_b.rollback()

        print(f"\n  Session A COMMIT: {'succeeded' if a_committed else 'FAILED -> ' + str(a_err)}")
        print(f"  Session B COMMIT: {'succeeded' if b_committed else 'FAILED -> ' + str(b_err)}")
    finally:
        conn_a.close()
        conn_b.close()

    both_succeeded = a_committed and b_committed

    # Cleanup
    cleanup = connect(cluster_id, region)
    cleanup.autocommit = True
    with cleanup.cursor() as cur:
        cur.execute(f"DROP SCHEMA IF EXISTS {schema} CASCADE;")
    cleanup.close()

    print()
    if both_succeeded:
        print("  RESULT: Both commits succeeded -> write skew occurred. The two")
        print("          transactions wrote different keys, so DSQL's write-write")
        print("          detection found no conflict. Since SERIALIZABLE cannot be")
        print("          requested, there is no database-level guard against this;")
        print("          the application must prevent it (see the chapter's patterns).")
    else:
        print("  RESULT: A commit was rejected -> the anomaly was prevented. That")
        print("          would be surprising at Repeatable Read; re-run to confirm.")
    return both_succeeded


# ---------------------------------------------------------------------------
# Main
# ---------------------------------------------------------------------------

def main():
    parser = argparse.ArgumentParser(
        description="Verify DSQL's SET ... SERIALIZABLE behavior (Chapter 6)"
    )
    parser.add_argument("--region", default="us-east-1")
    parser.add_argument("--cluster-id", default=None,
                        help="Use an existing cluster instead of creating one")
    parser.add_argument("--name", default="dsql-book-ch6",
                        help="Name tag for a newly created cluster")
    parser.add_argument("--keep", action="store_true",
                        help="Do not delete the cluster when finished")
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

        request_results = probe_isolation_requests(cluster_id, args.region)

        skew_occurred = probe_write_skew(cluster_id, args.region)

        # Summary
        print("\n" + "=" * 70)
        print("SUMMARY")
        print("=" * 70)
        serializable_rejected = all(
            r["rejected"] for r in request_results if "SERIALIZABLE" in r["label"]
        )
        set_transaction_unsupported = all(
            r["rejected"] for r in request_results
            if r["label"].startswith("SET TRANSACTION")
        )
        session_char_rr_accepted = any(
            (not r["rejected"]) for r in request_results
            if r["label"].startswith("SET SESSION CHARACTERISTICS")
            and "REPEATABLE READ" in r["label"]
        )
        all_as_expected = all(r["as_expected"] for r in request_results)

        print(f"  Every SERIALIZABLE request was rejected:        {serializable_rejected}")
        print(f"  SET TRANSACTION unsupported (even REPEATABLE READ): {set_transaction_unsupported}")
        print(f"  SET SESSION CHARACTERISTICS RR accepted (no-op):    {session_char_rr_accepted}")
        print(f"  Write skew occurs at Repeatable Read:           {skew_occurred}")
        print()
        if all_as_expected and skew_occurred:
            print("  ✓ VERIFIED: DSQL fixes isolation at Repeatable Read. SERIALIZABLE")
            print("    is rejected by every mechanism (SQLSTATE 0A000); SET TRANSACTION")
            print("    is unsupported even for REPEATABLE READ; only")
            print("    SET SESSION CHARACTERISTICS ... REPEATABLE READ is accepted (no-op).")
            print("    Write skew must be handled in application logic.")
        else:
            print("  ⚠️  Observed behavior differs from expectations — review the")
            print("     probe output above before updating ch06.asciidoc.")
    finally:
        if created_here and not args.keep:
            delete_cluster(client, cluster_id, args.region)
        elif args.keep:
            print(f"\n--keep set: leaving cluster {cluster_id} running.")
            print(f"Delete later with: aws dsql delete-cluster "
                  f"--identifier {cluster_id} --region {args.region}")


if __name__ == "__main__":
    main()
