"""Amazon Aurora DSQL: The Definitive Guide, by Wendy L. Wise

Shared helpers for the Chapter 8 examples.
"""
import argparse

import aurora_dsql_psycopg as dsql


def endpoint_for(cluster_id: str, region: str) -> str:
    return f"{cluster_id}.dsql.{region}.on.aws"


def base_parser(description: str) -> argparse.ArgumentParser:
    """Arguments every Chapter 8 script shares."""
    parser = argparse.ArgumentParser(description=description)
    parser.add_argument("--cluster-id", required=True)
    parser.add_argument("--region", default="us-east-1")
    parser.add_argument(
        "--user",
        default="admin",
        help="Database role. Use app_role once you've mapped it with AWS IAM GRANT (Chapter 2).",
    )
    return parser


def connect(cluster_id: str, region: str, user: str = "admin"):
    """Open one autocommit connection through the DSQL connector.

    Autocommit matters on DSQL: in psycopg's default mode, a conn.transaction()
    block opened while a transaction is already in progress becomes a SAVEPOINT,
    which doesn't commit anything when the block ends. With autocommit on, the
    outermost conn.transaction() block is a real BEGIN and COMMIT.
    """
    return dsql.connect(
        host=endpoint_for(cluster_id, region), region=region, user=user, autocommit=True
    )
