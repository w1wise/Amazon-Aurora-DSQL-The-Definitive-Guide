"""Cause several kinds of trouble on a test cluster, one at a time.

Watch each one arrive on the dashboard from this chapter. Use a test
cluster: the script creates two tables and runs up DPU charges.
"""
import argparse
import random
import threading
import time
from datetime import datetime, timezone

import boto3
import psycopg2
from psycopg2.extras import execute_values

from tx_metrics import emit, run_in_transaction

ACCOUNTS = 500
TRANSFERS = 30_000
SERVICE = "make-trouble"
PHASES = ["steady", "conflicts", "scan", "open", "timeout"]


def connect(args):
    host = f"{args.cluster}.dsql.{args.region}.on.aws"
    token = boto3.client(
        "dsql", region_name=args.region
    ).generate_db_connect_admin_auth_token(host, args.region)
    return psycopg2.connect(
        host=host, dbname="postgres", user="admin", password=token,
        sslmode="verify-full", sslrootcert=args.root_cert,
        application_name=SERVICE)


def set_up(args):
    """Create and fill the tables, if they aren't there already."""
    conn = connect(args)
    conn.autocommit = True
    with conn.cursor() as cur:
        cur.execute("CREATE TABLE IF NOT EXISTS mon_accounts"
                    " (id int PRIMARY KEY, balance bigint NOT NULL)")
        cur.execute("CREATE TABLE IF NOT EXISTS mon_transfers"
                    " (id uuid PRIMARY KEY DEFAULT gen_random_uuid(),"
                    "  account_id int NOT NULL, amount bigint NOT NULL)")
        execute_values(
            cur, "INSERT INTO mon_accounts VALUES %s ON CONFLICT DO NOTHING",
            [(i, 1000) for i in range(ACCOUNTS)], page_size=ACCOUNTS)
        cur.execute("SELECT count(*) FROM mon_transfers")
        missing = TRANSFERS - cur.fetchone()[0]
        for start in range(0, missing, 2000):
            execute_values(
                cur, "INSERT INTO mon_transfers (account_id, amount)"
                " VALUES %s",
                [(random.randrange(ACCOUNTS), 1)
                 for _ in range(min(2000, missing - start))],
                page_size=2000)
    conn.close()


def move_money(source, target):
    """Move one unit between two accounts, lowest ID first."""
    def work(cur):
        for account, amount in sorted([(source, -1), (target, 1)]):
            cur.execute("UPDATE mon_accounts SET balance = balance + %s"
                        " WHERE id = %s", (amount, account))
    return work


def steady(conn, stop, report):
    """Normal traffic: transfers between random accounts."""
    while time.monotonic() < stop:
        pair = random.sample(range(1, ACCOUNTS), 2)
        run_in_transaction(conn, move_money(*pair), SERVICE, "transfer",
                           report)
        time.sleep(0.05)


def conflicts(conn, stop, report):
    """A hot row: every transfer uses account 0."""
    while time.monotonic() < stop:
        work = move_money(0, random.randrange(1, ACCOUNTS))
        try:
            run_in_transaction(conn, work, SERVICE, "transfer", report)
        except psycopg2.errors.SerializationFailure:
            pass                          # out of attempts; already counted


def scan(conn, stop, report):
    """A missing index: each lookup reads the whole table."""
    def work(cur):
        cur.execute("SELECT sum(amount) FROM mon_transfers"
                    " WHERE account_id = %s",
                    (random.randrange(ACCOUNTS),))
    while time.monotonic() < stop:
        run_in_transaction(conn, work, SERVICE, "history", report)


def leave_open(conn, stop, report):
    """Slow work inside a transaction, such as calling another service."""
    def work(cur):
        cur.execute("SELECT balance FROM mon_accounts WHERE id = 1")
        time.sleep(3)
    while time.monotonic() < stop:
        run_in_transaction(conn, work, SERVICE, "slow-app", report)


def timeout(conn, stop, report):
    """A transaction that stays open past the 5-minute limit."""
    def work(cur):
        cur.execute("SELECT 1")
        time.sleep(310)
        cur.execute("SELECT 1")
    try:
        run_in_transaction(conn, work, SERVICE, "too-long", report)
    except psycopg2.Error as e:
        print(f"# {e.pgcode}: {str(e).strip()}")


def run_phase(args, name):
    work = {"steady": steady, "conflicts": conflicts, "scan": scan,
            "open": leave_open, "timeout": timeout}[name]
    results = []

    def report(service, operation, ms, retries, sqlstate):
        results.append((ms, retries, sqlstate))
        if args.emf:
            emit(service, operation, ms, retries, sqlstate)

    workers = 1 if name == "timeout" else args.workers
    conns = [connect(args) for _ in range(workers)]
    started = datetime.now(timezone.utc)
    stop = time.monotonic() + args.seconds
    threads = [threading.Thread(target=work, args=(c, stop, report))
               for c in conns]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    for c in conns:
        c.close()
    times = sorted(r[0] for r in results)
    failed = sum(1 for r in results if r[2])
    print(f"# {name}: {started:%H:%M:%S} to "
          f"{datetime.now(timezone.utc):%H:%M:%S} UTC, "
          f"{len(results)} transactions, {failed} failed, "
          f"{sum(r[1] for r in results)} retries, "
          f"p50 {times[len(times) // 2]:.0f} ms, "
          f"p99 {times[int(len(times) * 0.99)]:.0f} ms", flush=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--cluster", required=True, help="cluster ID")
    parser.add_argument("--region", required=True)
    parser.add_argument("--root-cert", required=True,
                        help="path to AmazonRootCA1.pem")
    parser.add_argument("--only", choices=PHASES, action="append",
                        help="default: everything except timeout")
    parser.add_argument("--seconds", type=int, default=180)
    parser.add_argument("--workers", type=int, default=8)
    parser.add_argument("--emf", action="store_true",
                        help="print an EMF line for every transaction")
    args = parser.parse_args()

    set_up(args)
    for name in args.only or PHASES[:-1]:
        run_phase(args, name)


if __name__ == "__main__":
    main()
