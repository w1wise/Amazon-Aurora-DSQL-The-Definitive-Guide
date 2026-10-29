#!/usr/bin/env python3
"""Amazon Aurora DSQL: The Definitive Guide, by Wendy L. Wise

Create the myapp schema and tables the Chapter 8 examples use.

Optionally creates app_role and maps it to an IAM role, so you can run the
other examples with --user app_role instead of admin.
"""
import re

from dsql_helper import base_parser, connect

SEED_ROWS = 100
IAM_ROLE_ARN = re.compile(r"arn:aws[a-z-]*:iam::\d{12}:role/[\w+=,.@/-]+")


def main():
    parser = base_parser("Set up the Chapter 8 schema")
    parser.add_argument(
        "--app-role-arn",
        help="IAM role ARN to map to app_role with AWS IAM GRANT (optional)",
    )
    args = parser.parse_args()

    conn = connect(args.cluster_id, args.region, user="admin")

    # DSQL allows one DDL statement per transaction. With autocommit on,
    # each execute() below is its own transaction.
    ddl = [
        "CREATE SCHEMA IF NOT EXISTS myapp",
        """CREATE TABLE IF NOT EXISTS myapp.items (
               id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
               name TEXT NOT NULL,
               created_at TIMESTAMPTZ DEFAULT now()
           )""",
        """CREATE TABLE IF NOT EXISTS myapp.counters (
               name TEXT PRIMARY KEY,
               n BIGINT NOT NULL
           )""",
    ]
    for statement in ddl:
        conn.execute(statement)
    print("Created schema myapp with tables items and counters")

    count = conn.execute("SELECT count(*) FROM myapp.items").fetchone()[0]
    if count < SEED_ROWS:
        with conn.transaction():
            for i in range(count, SEED_ROWS):
                conn.execute("INSERT INTO myapp.items (name) VALUES (%s)", (f"item-{i}",))
        print(f"Seeded myapp.items up to {SEED_ROWS} rows")

    conn.execute(
        "INSERT INTO myapp.counters (name, n) VALUES ('retry_demo', 0) "
        "ON CONFLICT (name) DO NOTHING"
    )
    print("Created counter row 'retry_demo'")

    if args.app_role_arn:
        # AWS IAM GRANT takes a string literal, not a bind parameter, so
        # validate the ARN before putting it into the statement.
        if not IAM_ROLE_ARN.fullmatch(args.app_role_arn):
            raise SystemExit(f"Not an IAM role ARN: {args.app_role_arn}")
        exists = conn.execute("SELECT 1 FROM pg_roles WHERE rolname = 'app_role'").fetchone()
        if not exists:
            conn.execute("CREATE ROLE app_role WITH LOGIN")
        conn.execute("GRANT USAGE ON SCHEMA myapp TO app_role")
        # GRANT ON ALL TABLES only covers tables that exist now (Chapter 2).
        conn.execute(
            "GRANT SELECT, INSERT, UPDATE, DELETE ON ALL TABLES IN SCHEMA myapp TO app_role"
        )
        conn.execute(f"AWS IAM GRANT app_role TO '{args.app_role_arn}'")
        print(f"Mapped app_role to {args.app_role_arn}")

    conn.close()
    print("\nSetup complete.")


if __name__ == "__main__":
    main()
