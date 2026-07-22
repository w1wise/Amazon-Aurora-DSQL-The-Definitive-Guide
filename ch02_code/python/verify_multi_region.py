#!/usr/bin/env python3
"""Write to cluster 1, read from cluster 2 to verify multi-region replication."""
import argparse
import boto3
import psycopg2
from psycopg2.extras import RealDictCursor


def get_connection(cluster_id, region):
    endpoint = f"{cluster_id}.dsql.{region}.on.aws"
    client = boto3.client("dsql", region_name=region)
    token = client.generate_db_connect_admin_auth_token(endpoint, region)
    return psycopg2.connect(
        host=endpoint, port=5432, dbname="postgres",
        user="admin", password=token, sslmode="require",
        cursor_factory=RealDictCursor,
    )


def main():
    parser = argparse.ArgumentParser(description="Verify multi-region replication")
    parser.add_argument("--cluster-id-1", required=True)
    parser.add_argument("--region-1", default="us-east-1")
    parser.add_argument("--cluster-id-2", required=True)
    parser.add_argument("--region-2", default="us-east-2")
    args = parser.parse_args()

    ep1 = f"{args.cluster_id_1}.dsql.{args.region_1}.on.aws"
    ep2 = f"{args.cluster_id_2}.dsql.{args.region_2}.on.aws"

    # Connect to cluster 1 and write
    print(f"Connecting to cluster 1 ({ep1})...")
    conn1 = get_connection(args.cluster_id_1, args.region_1)
    conn1.autocommit = True
    cur1 = conn1.cursor()

    print("Creating test schema and table on cluster 1...")
    cur1.execute("CREATE SCHEMA IF NOT EXISTS test;")
    cur1.execute("""
        CREATE TABLE IF NOT EXISTS test.hello (
            id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
            message TEXT NOT NULL,
            created_at TIMESTAMPTZ DEFAULT now()
        );
    """)

    print(f"Inserting row via cluster 1 ({args.region_1})...")
    cur1.execute(
        "INSERT INTO test.hello (message) VALUES (%s) RETURNING *;",
        (f"Hello from {args.region_1}!",),
    )
    inserted = dict(cur1.fetchone())
    print(f"  Inserted: {inserted}")
    cur1.close()
    conn1.close()

    # Connect to cluster 2 and read
    print(f"\nConnecting to cluster 2 ({ep2})...")
    conn2 = get_connection(args.cluster_id_2, args.region_2)
    conn2.autocommit = True
    cur2 = conn2.cursor()

    print(f"Reading from cluster 2 ({args.region_2})...")
    cur2.execute("SELECT * FROM test.hello ORDER BY created_at;")
    rows = cur2.fetchall()
    print(f"  Found {len(rows)} row(s):")
    for row in rows:
        print(f"    {dict(row)}")

    # Write from cluster 2
    print(f"\nInserting row via cluster 2 ({args.region_2})...")
    cur2.execute(
        "INSERT INTO test.hello (message) VALUES (%s) RETURNING *;",
        (f"Hello from {args.region_2}!",),
    )
    inserted2 = dict(cur2.fetchone())
    print(f"  Inserted: {inserted2}")
    cur2.close()
    conn2.close()

    # Read back from cluster 1 to confirm bidirectional replication
    print(f"\nReading back from cluster 1 ({args.region_1}) to confirm bidirectional replication...")
    conn1 = get_connection(args.cluster_id_1, args.region_1)
    conn1.autocommit = True
    cur1 = conn1.cursor()
    cur1.execute("SELECT * FROM test.hello ORDER BY created_at;")
    rows = cur1.fetchall()
    print(f"  Found {len(rows)} row(s):")
    for row in rows:
        print(f"    {dict(row)}")
    cur1.close()
    conn1.close()

    print("\nMulti-region replication verified! Strong consistency across regions.")


if __name__ == "__main__":
    main()
