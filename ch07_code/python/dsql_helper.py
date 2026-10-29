"""Shared connection helper for the Chapter 7 examples."""
import time

import boto3
import psycopg2

CONNECT_ATTEMPTS = 30


def connect(cluster_id: str, region: str = "us-east-1"):
    """Connect as admin. Retries while an idle cluster wakes up."""
    endpoint = f"{cluster_id}.dsql.{region}.on.aws"
    client = boto3.client("dsql", region_name=region)
    for attempt in range(CONNECT_ATTEMPTS):
        token = client.generate_db_connect_admin_auth_token(endpoint, region)
        try:
            return psycopg2.connect(host=endpoint, port=5432, dbname="postgres",
                                    user="admin", password=token, sslmode="require")
        except psycopg2.OperationalError as e:
            if "waking up cluster" not in str(e) or attempt == CONNECT_ATTEMPTS - 1:
                raise
            time.sleep(5)
