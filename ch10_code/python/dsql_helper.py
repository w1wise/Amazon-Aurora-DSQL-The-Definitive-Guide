"""Shared helpers for the Chapter 10 examples."""
import argparse
import random
import time

import boto3
import psycopg2

# Waking an idle cluster can take a few seconds. Retry while DSQL returns
# "waking up cluster, please retry later".
CONNECT_ATTEMPTS = 30
CONNECT_DELAY = 5


def cluster_arg(value):
    """Parse a --cluster argument of the form region=cluster-id."""
    region, sep, cluster_id = value.partition("=")
    if not (region and sep and cluster_id):
        raise argparse.ArgumentTypeError("use region=cluster-id")
    return region, cluster_id


def open_connection(region, cluster_id, timeout=10):
    """Open one admin connection, with no retries."""
    endpoint = f"{cluster_id}.dsql.{region}.on.aws"
    client = boto3.client("dsql", region_name=region)
    token = client.generate_db_connect_admin_auth_token(endpoint, region)
    conn = psycopg2.connect(
        host=endpoint, port=5432, dbname="postgres", user="admin",
        password=token, sslmode="require", connect_timeout=timeout,
        application_name="ch10",
    )
    conn.autocommit = True
    return conn


def connect(region, cluster_id):
    """Open an admin connection, waiting for an idle cluster to wake up."""
    for attempt in range(CONNECT_ATTEMPTS):
        try:
            return open_connection(region, cluster_id)
        except psycopg2.OperationalError as e:
            last = attempt == CONNECT_ATTEMPTS - 1
            if "waking up cluster" not in str(e) or last:
                raise
            time.sleep(CONNECT_DELAY)


def execute_with_retry(conn, sql, params=None, attempts=8):
    """Run one autocommit statement, retrying OCC conflicts (40001)."""
    for attempt in range(attempts):
        try:
            with conn.cursor() as cur:
                cur.execute(sql, params)
            return
        except psycopg2.Error as e:
            if e.pgcode != "40001" or attempt == attempts - 1:
                raise
            time.sleep(random.uniform(0, min(2.0, 0.05 * 2 ** attempt)))
