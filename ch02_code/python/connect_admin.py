#!/usr/bin/env python3
"""Generate an admin auth token, connect with psycopg2, and run test SQL."""
import argparse
import boto3
import psycopg2
from psycopg2.extras import RealDictCursor


def main():
    parser = argparse.ArgumentParser(description="Connect to DSQL as admin and run test SQL")
    parser.add_argument("--cluster-id", required=True)
    parser.add_argument("--region", default="us-east-1")
    args = parser.parse_args()

    endpoint = f"{args.cluster_id}.dsql.{args.region}.on.aws"

    # Generate admin auth token
    client = boto3.client("dsql", region_name=args.region)
    token = client.generate_db_connect_admin_auth_token(endpoint, args.region)
    print(f"Generated admin auth token (first 20 chars): {token[:20]}...")

    # Connect with psycopg2
    print(f"\nConnecting to {endpoint} as admin...")
    conn = psycopg2.connect(
        host=endpoint,
        port=5432,
        dbname="postgres",
        user="admin",
        password=token,
        sslmode="require",
        cursor_factory=RealDictCursor,
    )
    conn.autocommit = True
    print("Connected!")

    cur = conn.cursor()

    # Create test schema and table
    print("\nCreating test schema and table...")
    cur.execute("CREATE SCHEMA IF NOT EXISTS test;")
    cur.execute("""
        CREATE TABLE IF NOT EXISTS test.hello (
            id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
            message TEXT NOT NULL,
            created_at TIMESTAMPTZ DEFAULT now()
        );
    """)

    # Insert a row
    print("Inserting test row...")
    cur.execute("INSERT INTO test.hello (message) VALUES ('Hello from DSQL!') RETURNING *;")
    row = cur.fetchone()
    print(f"  Inserted: {dict(row)}")

    # Read it back
    print("\nReading all rows...")
    cur.execute("SELECT * FROM test.hello;")
    for row in cur.fetchall():
        print(f"  {dict(row)}")

    # Show server version
    cur.execute("SELECT version();")
    print(f"\nServer version: {cur.fetchone()['version']}")

    cur.close()
    conn.close()
    print("\nDone!")


if __name__ == "__main__":
    main()
