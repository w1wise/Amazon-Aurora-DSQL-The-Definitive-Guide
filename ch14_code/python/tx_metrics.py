"""A retry wrapper that reports what each transaction did.

It prints one JSON line per transaction in the CloudWatch embedded metric
format (EMF). Send your application's output to CloudWatch Logs, and
CloudWatch turns these lines into metrics.
"""
import json
import random
import time

import psycopg2

NAMESPACE = "Payments"
MAX_ATTEMPTS = 8
BASE_DELAY = 0.02
MAX_DELAY = 2.0
RETRYABLE = {"40001", "XX000"}


def emit(service, operation, ms, retries, sqlstate):
    """Print one transaction's result as an EMF log line."""
    print(json.dumps({
        "_aws": {
            "Timestamp": int(time.time() * 1000),
            "CloudWatchMetrics": [{
                "Namespace": NAMESPACE,
                "Dimensions": [["Service"], ["Service", "Operation"]],
                "Metrics": [
                    {"Name": "TransactionTime", "Unit": "Milliseconds"},
                    {"Name": "Retries", "Unit": "Count"},
                    {"Name": "Failed", "Unit": "Count"},
                ],
            }],
        },
        "Service": service,
        "Operation": operation,
        "TransactionTime": round(ms, 1),
        "Retries": retries,
        "Failed": 1 if sqlstate else 0,
        "SqlState": sqlstate or "",       # in the log, not a dimension
    }), flush=True)


def run_in_transaction(conn, work, service, operation, report=emit):
    """Run work(cur) in a transaction, retry conflicts, and report it.

    Work must be idempotent: see Chapter 7 for server unavailable errors.
    """
    start = time.monotonic()
    attempt = 0
    sqlstate = "unknown"
    try:
        while True:
            try:
                with conn.cursor() as cur:
                    result = work(cur)
                conn.commit()
                sqlstate = None
                return result
            except psycopg2.Error as e:
                sqlstate = e.pgcode or "connection"
                if not conn.closed:
                    conn.rollback()
                if (sqlstate not in RETRYABLE
                        or attempt == MAX_ATTEMPTS - 1):
                    raise
            attempt += 1
            ceiling = min(MAX_DELAY, BASE_DELAY * 2 ** attempt)
            time.sleep(random.uniform(0, ceiling))
    finally:
        ms = (time.monotonic() - start) * 1000
        report(service, operation, ms, attempt, sqlstate)
