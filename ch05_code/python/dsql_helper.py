"""Shared connection and probe helpers for Chapter 5 labs."""
import time

import boto3
import psycopg2
from psycopg2.extras import RealDictCursor

# Waking an INACTIVE cluster can take a few seconds. Retry the connection
# while DSQL returns "waking up cluster, please retry later".
CONNECT_ATTEMPTS = 30
CONNECT_DELAY = 5


def connect(cluster_id: str, region: str = "us-east-1"):
    """Connect to DSQL as admin and return a psycopg2 connection."""
    endpoint = f"{cluster_id}.dsql.{region}.on.aws"
    client = boto3.client("dsql", region_name=region)
    for attempt in range(CONNECT_ATTEMPTS):
        token = client.generate_db_connect_admin_auth_token(endpoint, region)
        try:
            return psycopg2.connect(
                host=endpoint,
                port=5432,
                dbname="postgres",
                user="admin",
                password=token,
                sslmode="require",
                cursor_factory=RealDictCursor,
            )
        except psycopg2.OperationalError as e:
            if "waking up cluster" not in str(e) or attempt == CONNECT_ATTEMPTS - 1:
                raise
            if attempt == 0:
                print("Cluster is waking up, retrying...")
            time.sleep(CONNECT_DELAY)


def error_message(e):
    """Return the primary error message from a psycopg2 exception."""
    if hasattr(e, "diag") and e.diag and e.diag.message_primary:
        return e.diag.message_primary
    return str(e).splitlines()[0]


def run_sql(cur, conn, sql, schema=None, attempts=5):
    """Execute SQL and return (success, message).

    Retries schema conflicts (OC001). These happen when an earlier DDL
    statement in the same script changed the catalog, and they say nothing
    about whether the feature under test is supported.
    """
    for attempt in range(attempts):
        try:
            cur.execute(sql)
            return True, "accepted"
        except Exception as e:
            conn.rollback()
            if schema:
                cur.execute(f"SET search_path TO {schema};")
            msg = error_message(e)
            if "OC001" in msg and attempt < attempts - 1:
                time.sleep(0.5)
                continue
            return False, msg


def report(name, success, msg, expected_pass):
    """Print one result line and return True if the result matched expectations.

    Rejections always print the error, so you can see *why* DSQL rejected
    the statement. A test rejected for the wrong reason is a bad test.
    """
    if expected_pass:
        if success:
            print(f"  ✓ PASS       {name}")
            return True
        print(f"  ✗ FAIL       {name}")
        print(f"               -> {msg[:100]}")
        return False
    if not success:
        print(f"  ✓ REJECTED   {name:<45} -> {msg[:70]}")
        return True
    print(f"  ! ACCEPTED   {name}")
    print("               -> Feature may have been added!")
    return False


def run_tests(cur, conn, tests, expected_pass, schema=None):
    """Run a list of (name, sql) tests and return (as_expected, unexpected)."""
    passed = failed = 0
    for name, sql in tests:
        success, msg = run_sql(cur, conn, sql, schema)
        if report(name, success, msg, expected_pass):
            passed += 1
        else:
            failed += 1
    return passed, failed


def drop_schema(cur, conn, schema, attempts=5):
    """Drop a schema, retrying OCC conflicts from lingering async jobs."""
    for _ in range(attempts):
        try:
            cur.execute(f"DROP SCHEMA IF EXISTS {schema} CASCADE;")
            print("Cleanup complete.")
            return
        except Exception:
            conn.rollback()
            time.sleep(2)
    print(f"Cleanup failed: drop schema {schema} manually.")
