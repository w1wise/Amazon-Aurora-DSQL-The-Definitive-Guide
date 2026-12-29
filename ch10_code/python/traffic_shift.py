#!/usr/bin/env python3
"""Amazon Aurora DSQL: The Definitive Guide, by Wendy L. Wise

Send one write per second to the first cluster listed, and move to the next
one when it can't connect. Run it during the AWS FIS experiment in fis.yaml.

It opens a new connection for every request, because the experiment injects
connection failures. A real application would use a pool (Chapter 8).
"""
import argparse
import time
import uuid

import psycopg2

from dsql_helper import cluster_arg, connect, execute_with_retry, open_connection

TABLE = """CREATE TABLE IF NOT EXISTS ch10.requests (
    id         uuid PRIMARY KEY,
    region     text NOT NULL,
    created_at timestamptz NOT NULL DEFAULT now()
)"""


def handle_request(clusters, request_id):
    """Try each Region in order. Return the one that did the work."""
    for region, cluster_id in clusters:
        try:
            conn = open_connection(region, cluster_id, timeout=3)
        except psycopg2.OperationalError as e:
            print(f"    {region}: {str(e).strip().splitlines()[-1][:90]}")
            continue
        try:
            # The request ID is the idempotency key. If an earlier attempt
            # committed but its reply was lost, this insert does nothing.
            execute_with_retry(
                conn,
                "INSERT INTO ch10.requests (id, region) VALUES (%s, %s) "
                "ON CONFLICT (id) DO NOTHING", (request_id, region))
            return region
        except psycopg2.OperationalError as e:
            print(f"    {region}: {str(e).strip().splitlines()[-1][:90]}")
        finally:
            conn.close()
    return None


def main():
    parser = argparse.ArgumentParser(description="Regional traffic shift demo")
    parser.add_argument("--cluster", type=cluster_arg, action="append",
                        required=True, metavar="REGION=ID",
                        help="In order of preference")
    parser.add_argument("--minutes", type=float, default=10)
    args = parser.parse_args()

    conn = connect(*args.cluster[0])
    try:
        execute_with_retry(conn, "CREATE SCHEMA IF NOT EXISTS ch10")
        execute_with_retry(conn, TABLE)
    finally:
        conn.close()

    served = {}
    end = time.monotonic() + args.minutes * 60
    try:
        while time.monotonic() < end:
            start = time.monotonic()
            region = handle_request(args.cluster, str(uuid.uuid4()))
            elapsed = (time.monotonic() - start) * 1000
            served[region] = served.get(region, 0) + 1
            print(f"{time.strftime('%H:%M:%S')}  "
                  f"{region or 'FAILED':<12} {elapsed:7.0f} ms", flush=True)
            time.sleep(max(0, 1 - (time.monotonic() - start)))
    except KeyboardInterrupt:
        pass
    print("\nRequests served:")
    for region, count in served.items():
        print(f"  {region or 'FAILED'}: {count}")


if __name__ == "__main__":
    main()
