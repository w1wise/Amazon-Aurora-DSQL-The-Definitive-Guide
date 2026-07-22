#!/usr/bin/env python3
"""Connect using the official aurora-dsql-python-connector with psycopg2."""
import argparse
import aurora_dsql_psycopg2 as dsql


def main():
    parser = argparse.ArgumentParser(description="Connect to DSQL using the official connector")
    parser.add_argument("--cluster-id", required=True)
    parser.add_argument("--region", default="us-east-1")
    args = parser.parse_args()

    endpoint = f"{args.cluster_id}.dsql.{args.region}.on.aws"

    print(f"Connecting to {endpoint} using aurora-dsql-python-connector...")
    conn = dsql.connect(host=endpoint, region=args.region, user="admin")
    conn.autocommit = True
    print("Connected! (token generation and SSL handled automatically)")

    cur = conn.cursor()

    # Run a simple query
    cur.execute("SELECT version();")
    version = cur.fetchone()[0]
    print(f"\nServer version: {version}")

    # Read from test table if it exists
    cur.execute("""
        SELECT EXISTS (
            SELECT 1 FROM information_schema.tables
            WHERE table_schema = 'test' AND table_name = 'hello'
        );
    """)
    if cur.fetchone()[0]:
        cur.execute("SELECT * FROM test.hello;")
        rows = cur.fetchall()
        print(f"\nRows in test.hello ({len(rows)} total):")
        for row in rows:
            print(f"  {row}")
    else:
        print("\ntest.hello table not found. Run connect_admin.py first to create it.")

    cur.close()
    conn.close()
    print("\nDone!")


if __name__ == "__main__":
    main()
