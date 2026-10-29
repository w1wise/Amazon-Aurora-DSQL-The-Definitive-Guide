#!/usr/bin/env python3
"""Connect as admin, create a schema, role, grant permissions, and map to IAM."""
import argparse
import boto3
import psycopg2


def main():
    parser = argparse.ArgumentParser(description="Set up a custom database role with IAM mapping")
    parser.add_argument("--cluster-id", required=True)
    parser.add_argument("--region", default="us-east-1")
    parser.add_argument("--role-name", default="app_role")
    parser.add_argument("--schema-name", default="myapp")
    parser.add_argument("--iam-role-arn", help="IAM role ARN to map. If omitted, uses your current caller identity role.")
    args = parser.parse_args()

    endpoint = f"{args.cluster_id}.dsql.{args.region}.on.aws"

    # If no IAM role ARN provided, detect the current caller's role
    iam_role_arn = args.iam_role_arn
    if not iam_role_arn:
        sts = boto3.client("sts", region_name=args.region)
        identity = sts.get_caller_identity()
        caller_arn = identity["Arn"]
        if ":assumed-role/" in caller_arn:
            parts = caller_arn.split(":")
            account = parts[4]
            role_name = caller_arn.split("/")[1]
            iam_role_arn = f"arn:aws:iam::{account}:role/{role_name}"
        else:
            iam_role_arn = caller_arn
        print(f"Detected IAM role: {iam_role_arn}")

    # Connect as admin
    client = boto3.client("dsql", region_name=args.region)
    token = client.generate_db_connect_admin_auth_token(endpoint, args.region)

    print(f"Connecting to {endpoint} as admin...")
    conn = psycopg2.connect(
        host=endpoint, port=5432, dbname="postgres",
        user="admin", password=token, sslmode="require",
    )
    conn.autocommit = True
    cur = conn.cursor()

    # Create schema (DSQL doesn't allow GRANT on public schema)
    print(f"\nCreating schema '{args.schema_name}'...")
    cur.execute(f"CREATE SCHEMA IF NOT EXISTS {args.schema_name};")

    # Create role
    print(f"Creating role '{args.role_name}'...")
    try:
        cur.execute(f"CREATE ROLE {args.role_name} WITH LOGIN;")
    except psycopg2.errors.DuplicateObject:
        conn.rollback()
        print(f"  Role '{args.role_name}' already exists, skipping.")

    # Grant schema usage
    print(f"Granting permissions on schema '{args.schema_name}' to '{args.role_name}'...")
    cur.execute(f"GRANT USAGE ON SCHEMA {args.schema_name} TO {args.role_name};")

    # Grant on future tables automatically. Run this before creating tables.
    cur.execute(
        f"ALTER DEFAULT PRIVILEGES IN SCHEMA {args.schema_name} "
        f"GRANT SELECT, INSERT, UPDATE, DELETE ON TABLES TO {args.role_name};"
    )

    print(f"Creating test table '{args.schema_name}.items'...")
    cur.execute(f"""
        CREATE TABLE IF NOT EXISTS {args.schema_name}.items (
            id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
            name TEXT NOT NULL,
            created_at TIMESTAMPTZ DEFAULT now()
        );
    """)

    # Cover tables that already existed before the default privileges were set
    cur.execute(f"GRANT SELECT, INSERT, UPDATE, DELETE ON ALL TABLES IN SCHEMA {args.schema_name} TO {args.role_name};")

    # Map IAM role
    print(f"Mapping IAM role to database role...")
    print(f"  {iam_role_arn} -> {args.role_name}")
    cur.execute(f"AWS IAM GRANT {args.role_name} TO '{iam_role_arn}';")

    cur.close()
    conn.close()

    print(f"\nSetup complete!")
    print(f"  Schema: {args.schema_name}")
    print(f"  Role:   {args.role_name}")
    print(f"  IAM:    {iam_role_arn}")
    print(f"\nTo connect as the custom role, run:")
    print(f"  python connect_custom_role.py --cluster-id {args.cluster_id} --region {args.region} --role-name {args.role_name} --schema-name {args.schema_name}")


if __name__ == "__main__":
    main()
