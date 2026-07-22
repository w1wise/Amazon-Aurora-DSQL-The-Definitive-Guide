"""Shared connection helper for Chapter 4 labs."""
import boto3
import psycopg2
from psycopg2.extras import RealDictCursor


def connect(cluster_id: str, region: str = "us-east-1"):
    """Connect to DSQL as admin and return a psycopg2 connection."""
    endpoint = f"{cluster_id}.dsql.{region}.on.aws"
    client = boto3.client("dsql", region_name=region)
    token = client.generate_db_connect_admin_auth_token(endpoint, region)
    conn = psycopg2.connect(
        host=endpoint,
        port=5432,
        dbname="postgres",
        user="admin",
        password=token,
        sslmode="require",
        cursor_factory=RealDictCursor,
    )
    return conn
