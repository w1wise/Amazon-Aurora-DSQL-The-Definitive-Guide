"""Check what each database role can and can't do.

Every statement runs in a transaction that is rolled back.
The IAM identity you run this with must be mapped to each role.
"""
import argparse
import sys

import psycopg2
from psycopg2 import errorcodes

ACCOUNT = ("INSERT INTO payments.accounts (tenant_id, owner_name)"
           " VALUES ('t', 'n')")
ENTRY = ("INSERT INTO payments.ledger_entries"
         " (transfer_id, account_id, amount) VALUES"
         " (gen_random_uuid(), gen_random_uuid(), 1)")

# role, statement, should it be allowed?
CHECKS = [
    ("payments_app", "SELECT count(*) FROM payments.ledger_entries", True),
    ("payments_app", ENTRY, True),
    ("payments_app", "UPDATE payments.ledger_entries SET amount = 0", False),
    ("payments_app", "DELETE FROM payments.ledger_entries", False),
    ("payments_app", "CREATE TABLE payments.oops (id int)", False),
    ("payments_report", "SELECT * FROM payments.account_balances", True),
    ("payments_report", "SELECT * FROM payments.accounts", False),
    ("payments_report", ACCOUNT, False),
    ("payments_auditor", "SELECT * FROM payments.ledger_entries", False),
]


def is_allowed(conn, statement):
    """Run the statement, roll it back, and say whether it was allowed."""
    try:
        with conn.cursor() as cur:
            cur.execute(statement)
        return True
    except psycopg2.Error as e:
        if e.pgcode == errorcodes.INSUFFICIENT_PRIVILEGE:
            return False
        raise
    finally:
        conn.rollback()


def run_checks(connect):
    failures = 0
    for role in dict.fromkeys(c[0] for c in CHECKS):
        conn = connect(role)
        try:
            for _, statement, expected in (c for c in CHECKS if c[0] == role):
                allowed = is_allowed(conn, statement)
                ok = allowed == expected
                failures += not ok
                print(f"{'ok  ' if ok else 'FAIL'} {role:<17}"
                      f"{'allowed' if allowed else 'refused':<9}"
                      f"{statement[:44]}")
        finally:
            conn.close()
    return failures


def main():
    import aurora_dsql_psycopg2 as dsql

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--host", required=True, help="cluster endpoint")
    parser.add_argument("--region", required=True)
    parser.add_argument("--root-cert", required=True,
                        help="path to AmazonRootCA1.pem")
    args = parser.parse_args()

    def connect(role):
        return dsql.connect(host=args.host, region=args.region, user=role,
                            sslmode="verify-full",
                            sslrootcert=args.root_cert)

    failures = run_checks(connect)
    print(f"{failures} unexpected result(s)")
    sys.exit(1 if failures else 0)


if __name__ == "__main__":
    main()
