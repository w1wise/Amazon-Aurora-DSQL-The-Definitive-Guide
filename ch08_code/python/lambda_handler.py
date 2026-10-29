"""Amazon Aurora DSQL: The Definitive Guide, by Wendy L. Wise

A Lambda handler that follows the Chapter 8 rules:

1. Keep the connection at module scope and reuse it across invocations.
2. Hold one connection per execution environment.
3. Track the connection's age and replace it before DSQL's 60-minute limit.

Deploy it with DSQL_ENDPOINT (and optionally DSQL_USER) set in the function's
environment. Package it with the dependencies in requirements.txt.

You can also run it locally to try it out:

    DSQL_ENDPOINT=<cluster-id>.dsql.us-east-1.on.aws python lambda_handler.py
"""
import os
import random
import time

import psycopg
import aurora_dsql_psycopg as dsql

ENDPOINT = os.environ["DSQL_ENDPOINT"]
USER = os.environ.get("DSQL_USER", "app_role")
MAX_AGE_SECONDS = 50 * 60      # well under DSQL's 60-minute limit
MAX_CONNECT_ATTEMPTS = 5

_conn = None
_opened_at = 0.0


def _connect_with_backoff():
    for attempt in range(MAX_CONNECT_ATTEMPTS):
        try:
            # autocommit: conn.transaction() issues BEGIN, never SAVEPOINT
            return dsql.connect(host=ENDPOINT, user=USER, autocommit=True)
        except psycopg.OperationalError:
            if attempt == MAX_CONNECT_ATTEMPTS - 1:
                raise
            # exponential backoff with full jitter, same shape as Chapter 7
            time.sleep(random.uniform(0, min(2.0, 0.1 * (2 ** attempt))))


def _get_connection():
    global _conn, _opened_at
    too_old = time.monotonic() - _opened_at > MAX_AGE_SECONDS
    if _conn is None or _conn.closed or too_old:
        if _conn is not None and not _conn.closed:
            _conn.close()
        _conn = _connect_with_backoff()
        _opened_at = time.monotonic()
    return _conn


# With provisioned concurrency, uncomment this so the connection opens during
# initialization, before a traffic spike, instead of on the first invocation.
# _get_connection()


def handler(event, context):
    conn = _get_connection()
    with conn.transaction():
        row = conn.execute(
            "SELECT id, name FROM myapp.items WHERE id = %s",
            (event["item_id"],),
        ).fetchone()
    return {"id": str(row[0]), "name": row[1]} if row else None


if __name__ == "__main__":
    # Local test: invoke the handler a few times and show the connection is reused.
    item_id = _get_connection().execute("SELECT id FROM myapp.items LIMIT 1").fetchone()[0]
    first = _conn
    for i in range(3):
        start = time.monotonic()
        result = handler({"item_id": str(item_id)}, None)
        elapsed_ms = (time.monotonic() - start) * 1000
        print(f"Invocation {i + 1}: {result} in {elapsed_ms:.1f} ms")
    print("Connection reused across invocations:", _conn is first)
