#!/usr/bin/env python3
"""Connect as a custom database role (not admin) using generate_db_connect_auth_token."""
import argparse
import boto3
import psycopg2
from psycopg2.extras import RealDictCursor


def main():
    parser = argparse.ArgumentParser(description="Connect to DSQL as a custom role")
    parser.add_argument("--cluster-id", required=True)
    parser.add_argument("--region", default="us-east-1")
    parser.add_argument("--role-name", default="app_role")
    parser.add_argument("--schema-name", default="myapp")
    args = parser.parse_args()

    endpoint = f"{args.cluster_id}.dsql.{args.region}.on.aws"

    # Generate a CONNECT token (not admin)
    client = boto3.client("dsql", region_name=args.region)
    token = client.generate_db_connect_auth_token(endpoint, args.region)
    print(f"Generated connect token for role '{args.role_name}'")

    # Connect as the custom role
    print(f"Connecting to {endpoint} as {args.role_name}...")
    conn = psycopg2.connect(
        host=endpoint, port=5432, dbname="postgres",
        user=args.role_name, password=token, sslmode="require",
        cursor_factory=RealDictCursor,
    )
    conn.autocommit = True
    print("Connected!")

    cur = conn.cursor()

    # Insert a row into the schema we have access to
    print(f"\nInserting a row into {args.schema_name}.items...")
    cur.execute(
        f"INSERT INTO {args.schema_name}.items (name) VALUES (%s) RETURNING *;",
        ("Test item from custom role",),
    )
    row = cur.fetchone()
    print(f"  Inserted: {dict(row)}")

    # Read it back
    print(f"\nReading from {args.schema_name}.items...")
    cur.execute(f"SELECT * FROM {args.schema_name}.items;")
    for row in cur.fetchall():
        print(f"  {dict(row)}")

    # Verify we CAN'T do DDL (should fail)
    print("\nVerifying that DDL is denied for this role...")
    try:
        cur.execute("CREATE TABLE should_fail (id UUID PRIMARY KEY);")
        print("  WARNING: DDL succeeded — role has more permissions than expected!")
    except psycopg2.errors.InsufficientPrivilege:
        conn.rollback()
        print("  Confirmed: DDL denied (InsufficientPrivilege). Least-privilege is working.")

    cur.close()
    conn.close()
    print("\nDone!")


if __name__ == "__main__":
    main()
