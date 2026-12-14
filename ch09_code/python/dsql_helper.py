"""Shared connection helpers for the Chapter 9 examples."""
import re
import time

import boto3
import psycopg2

# Waking an idle cluster can take a few seconds. Retry while DSQL returns
# "waking up cluster, please retry later".
CONNECT_ATTEMPTS = 30
CONNECT_DELAY = 5


def connect(cluster_id: str, region: str = "us-east-1", app_name: str = "ch09"):
    """Connect as admin. application_name shows up in statement statistics."""
    endpoint = f"{cluster_id}.dsql.{region}.on.aws"
    client = boto3.client("dsql", region_name=region)
    for attempt in range(CONNECT_ATTEMPTS):
        token = client.generate_db_connect_admin_auth_token(endpoint, region)
        try:
            conn = psycopg2.connect(
                host=endpoint, port=5432, dbname="postgres", user="admin",
                password=token, sslmode="require", application_name=app_name,
            )
            conn.autocommit = True
            return conn
        except psycopg2.OperationalError as e:
            if "waking up cluster" not in str(e) or attempt == CONNECT_ATTEMPTS - 1:
                raise
            time.sleep(CONNECT_DELAY)


def explain(cur, sql, params=None, analyze=True):
    """Return EXPLAIN output as one string. analyze=True adds ANALYZE VERBOSE."""
    prefix = "EXPLAIN ANALYZE VERBOSE " if analyze else "EXPLAIN "
    cur.execute(prefix + sql, params)
    return "\n".join(row[0] for row in cur.fetchall())


def dpu_total(plan: str):
    """Pull the Total DPU estimate out of EXPLAIN ANALYZE VERBOSE output."""
    m = re.search(r"Total:\s+([\d.]+) DPU", plan)
    return float(m.group(1)) if m else None


def exec_time(plan: str):
    """Pull Execution Time (ms) out of EXPLAIN ANALYZE output."""
    m = re.search(r"Execution Time:\s+([\d.]+) ms", plan)
    return float(m.group(1)) if m else None


def create_index(cur, ddl):
    """Run CREATE INDEX ASYNC and wait for the build job to finish."""
    cur.execute(ddl)
    job_id = cur.fetchone()[0]
    cur.execute("CALL sys.wait_for_job(%s);", (job_id,))
    return job_id


def run_ddl(cur, sql, attempts=5):
    """Run one DDL statement, retrying schema-change conflicts (OC001)."""
    for attempt in range(attempts):
        try:
            cur.execute(sql)
            return
        except psycopg2.Error as e:
            if "OC001" in str(e) and attempt < attempts - 1:
                time.sleep(1)
                continue
            raise
