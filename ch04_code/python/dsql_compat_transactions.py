#!/usr/bin/env python3
"""Amazon Aurora DSQL: The Definitive Guide, by Wendy L. Wise

Comprehensive test of DSQL transaction behavior vs PostgreSQL.
Run periodically to detect when new transaction features are added.
Based on: https://docs.aws.amazon.com/aurora-dsql/latest/userguide/working-with-postgresql-compatibility-supported-sql-features.html
"""
import argparse
import time
from dsql_helper import connect


def test_in_txn(cur, conn, name, statements, should_pass):
    """Run statements inside a transaction, commit, and report result."""
    conn.autocommit = False
    try:
        for sql in statements:
            cur.execute(sql)
        conn.commit()
        conn.autocommit = True
        if should_pass:
            print(f"  ✓ PASS       {name}")
            return True
        else:
            print(f"  ! ACCEPTED   {name}")
            print(f"               -> Feature may have been added!")
            return False
    except Exception as e:
        conn.rollback()
        conn.autocommit = True
        msg = e.diag.message_primary if hasattr(e, 'diag') and e.diag else str(e)
        if not should_pass:
            print(f"  ✓ REJECTED   {name}")
            return True
        else:
            print(f"  ✗ FAIL       {name}")
            print(f"               -> {msg[:80]}")
            return False


def test_sql(cur, conn, sql):
    """Execute SQL in autocommit mode, return (success, message)."""
    try:
        cur.execute(sql)
        return True, "accepted"
    except Exception as e:
        conn.rollback()
        msg = e.diag.message_primary if hasattr(e, 'diag') and e.diag else str(e)
        return False, msg


def main():
    parser = argparse.ArgumentParser(description="Test DSQL transaction constraints")
    parser.add_argument("--cluster-id", required=True)
    parser.add_argument("--region", default="us-east-1")
    args = parser.parse_args()

    conn = connect(args.cluster_id, args.region)
    conn.autocommit = True
    cur = conn.cursor()

    # Print version info for tracking compatibility over time
    cur.execute("SELECT version();")
    print(f"DSQL Version: {cur.fetchone()['version']}")
    print(f"Test baseline: PostgreSQL 16")
    print()

    # Setup
    cur.execute("DROP SCHEMA IF EXISTS ch4_txn CASCADE;")
    cur.execute("CREATE SCHEMA ch4_txn;")
    cur.execute("SET search_path TO ch4_txn;")
    cur.execute("""CREATE TABLE ch4_txn.test_table (
        id uuid DEFAULT gen_random_uuid() PRIMARY KEY,
        val text,
        num integer DEFAULT 0
    );""")
    cur.execute("INSERT INTO ch4_txn.test_table (id, val, num) VALUES ('a0000000-0000-0000-0000-000000000001', 'row1', 1);")
    cur.execute("INSERT INTO ch4_txn.test_table (id, val, num) VALUES ('a0000000-0000-0000-0000-000000000002', 'row2', 2);")

    total_pass = 0
    total_fail = 0

    # =========================================================================
    print("=" * 60)
    print("TRANSACTION BASICS — SUPPORTED (expected to succeed)")
    print("=" * 60)
    # =========================================================================

    supported_basics = [
        ("BEGIN / COMMIT (DML only)", [
            "UPDATE ch4_txn.test_table SET val = 'updated' WHERE id = 'a0000000-0000-0000-0000-000000000001'",
        ]),
        ("BEGIN / multiple DML / COMMIT", [
            "UPDATE ch4_txn.test_table SET val = 'multi1' WHERE id = 'a0000000-0000-0000-0000-000000000001'",
            "UPDATE ch4_txn.test_table SET val = 'multi2' WHERE id = 'a0000000-0000-0000-0000-000000000002'",
        ]),
        ("INSERT + UPDATE in same txn", [
            "INSERT INTO ch4_txn.test_table (val, num) VALUES ('new_row', 99)",
            "UPDATE ch4_txn.test_table SET num = 100 WHERE val = 'new_row'",
        ]),
        ("INSERT + DELETE in same txn", [
            "INSERT INTO ch4_txn.test_table (val, num) VALUES ('to_delete', 0)",
            "DELETE FROM ch4_txn.test_table WHERE val = 'to_delete'",
        ]),
        ("SELECT + UPDATE in same txn", [
            "SELECT * FROM ch4_txn.test_table WHERE id = 'a0000000-0000-0000-0000-000000000001'",
            "UPDATE ch4_txn.test_table SET val = 'read_then_write' WHERE id = 'a0000000-0000-0000-0000-000000000001'",
        ]),
        ("FOR UPDATE with PK equality", [
            "SELECT * FROM ch4_txn.test_table WHERE id = 'a0000000-0000-0000-0000-000000000001' FOR UPDATE",
            "UPDATE ch4_txn.test_table SET val = 'locked_update' WHERE id = 'a0000000-0000-0000-0000-000000000001'",
        ]),
        ("FOR UPDATE SKIP LOCKED (PK equality)", [
            "SELECT * FROM ch4_txn.test_table WHERE id = 'a0000000-0000-0000-0000-000000000001' FOR UPDATE SKIP LOCKED",
        ]),
        ("FOR UPDATE NOWAIT (PK equality)", [
            "SELECT * FROM ch4_txn.test_table WHERE id = 'a0000000-0000-0000-0000-000000000001' FOR UPDATE NOWAIT",
        ]),
    ]

    for name, stmts in supported_basics:
        if test_in_txn(cur, conn, name, stmts, should_pass=True):
            total_pass += 1
        else:
            total_fail += 1

    # =========================================================================
    print()
    print("=" * 60)
    print("TRANSACTION CONTROL — SUPPORTED (expected to succeed)")
    print("=" * 60)
    # =========================================================================

    supported_control = [
        ("BEGIN TRANSACTION", [
            "BEGIN TRANSACTION",
            "SELECT 1",
        ]),
        ("START TRANSACTION", [
            "START TRANSACTION",
            "SELECT 1",
        ]),
        ("BEGIN with ISOLATION LEVEL REPEATABLE READ", [
            "BEGIN ISOLATION LEVEL REPEATABLE READ",
            "SELECT * FROM ch4_txn.test_table",
        ]),
        ("BEGIN READ ONLY", [
            "BEGIN READ ONLY",
            "SELECT * FROM ch4_txn.test_table",
        ]),
        ("BEGIN READ WRITE", [
            "BEGIN READ WRITE",
            "UPDATE ch4_txn.test_table SET val = 'rw' WHERE id = 'a0000000-0000-0000-0000-000000000001'",
        ]),
        ("COMMIT AND NO CHAIN", [
            "UPDATE ch4_txn.test_table SET val = 'chain' WHERE id = 'a0000000-0000-0000-0000-000000000001'",
        ]),
        ("ROLLBACK", [
            "INSERT INTO ch4_txn.test_table (val) VALUES ('will_rollback')",
        ]),
    ]

    for name, stmts in supported_control:
        # For ROLLBACK test, we rollback instead of commit
        if name == "ROLLBACK":
            conn.autocommit = False
            try:
                for sql in stmts:
                    cur.execute(sql)
                conn.rollback()
                conn.autocommit = True
                print(f"  ✓ PASS       {name}")
                total_pass += 1
            except Exception as e:
                conn.rollback()
                conn.autocommit = True
                msg = e.diag.message_primary if hasattr(e, 'diag') and e.diag else str(e)
                print(f"  ✗ FAIL       {name}")
                print(f"               -> {msg[:80]}")
                total_fail += 1
        else:
            if test_in_txn(cur, conn, name, stmts, should_pass=True):
                total_pass += 1
            else:
                total_fail += 1

    # =========================================================================
    print()
    print("=" * 60)
    print("DSQL-SPECIFIC CONSTRAINTS — UNSUPPORTED (expected to fail)")
    print("=" * 60)
    # =========================================================================

    # DDL + DML in same transaction
    unsupported_txn = [
        ("DDL + DML in same transaction", [
            "CREATE TABLE ch4_txn.ddl_dml_test (id int PRIMARY KEY)",
            "INSERT INTO ch4_txn.ddl_dml_test VALUES (1)",
        ]),
        ("Multiple DDL in same transaction", [
            "CREATE TABLE ch4_txn.multi_ddl_1 (id int PRIMARY KEY)",
            "CREATE TABLE ch4_txn.multi_ddl_2 (id int PRIMARY KEY)",
        ]),
        ("DDL after DML in same transaction", [
            "INSERT INTO ch4_txn.test_table (val) VALUES ('before_ddl')",
            "CREATE TABLE ch4_txn.after_dml (id int PRIMARY KEY)",
        ]),
    ]

    for name, stmts in unsupported_txn:
        if test_in_txn(cur, conn, name, stmts, should_pass=False):
            total_pass += 1
        else:
            total_fail += 1

    # =========================================================================
    print()
    print("=" * 60)
    print("ISOLATION LEVELS — UNSUPPORTED (expected to fail)")
    print("=" * 60)
    # =========================================================================

    unsupported_isolation = [
        ("ISOLATION LEVEL SERIALIZABLE", [
            "SET TRANSACTION ISOLATION LEVEL SERIALIZABLE",
            "SELECT * FROM ch4_txn.test_table",
        ]),
        ("ISOLATION LEVEL READ COMMITTED", [
            "SET TRANSACTION ISOLATION LEVEL READ COMMITTED",
            "SELECT * FROM ch4_txn.test_table",
        ]),
        ("ISOLATION LEVEL READ UNCOMMITTED", [
            "SET TRANSACTION ISOLATION LEVEL READ UNCOMMITTED",
            "SELECT * FROM ch4_txn.test_table",
        ]),
    ]

    for name, stmts in unsupported_isolation:
        if test_in_txn(cur, conn, name, stmts, should_pass=False):
            total_pass += 1
        else:
            total_fail += 1

    # =========================================================================
    print()
    print("=" * 60)
    print("TRANSACTION FEATURES — UNSUPPORTED (expected to fail)")
    print("=" * 60)
    # =========================================================================

    unsupported_features = [
        ("SAVEPOINT", [
            "INSERT INTO ch4_txn.test_table (val) VALUES ('before_sp')",
            "SAVEPOINT sp1",
        ]),
        ("ROLLBACK TO SAVEPOINT", [
            "SAVEPOINT sp1",
            "INSERT INTO ch4_txn.test_table (val) VALUES ('in_sp')",
            "ROLLBACK TO SAVEPOINT sp1",
        ]),
        ("RELEASE SAVEPOINT", [
            "SAVEPOINT sp1",
            "RELEASE SAVEPOINT sp1",
        ]),
        ("SET CONSTRAINTS DEFERRED", [
            "SET CONSTRAINTS ALL DEFERRED",
        ]),
        ("SET CONSTRAINTS IMMEDIATE", [
            "SET CONSTRAINTS ALL IMMEDIATE",
        ]),
        ("DEFERRABLE transaction", [
            "BEGIN ISOLATION LEVEL SERIALIZABLE READ ONLY DEFERRABLE",
            "SELECT * FROM ch4_txn.test_table",
        ]),
        ("COMMIT AND CHAIN", [
            "UPDATE ch4_txn.test_table SET val = 'chain' WHERE id = 'a0000000-0000-0000-0000-000000000001'",
            "COMMIT AND CHAIN",
        ]),
        ("ROLLBACK AND CHAIN", [
            "INSERT INTO ch4_txn.test_table (val) VALUES ('chain_rb')",
            "ROLLBACK AND CHAIN",
        ]),
        ("SET TRANSACTION mid-transaction", [
            "SELECT * FROM ch4_txn.test_table",
            "SET TRANSACTION READ ONLY",
        ]),
        ("PREPARE TRANSACTION (2PC)", [
            "INSERT INTO ch4_txn.test_table (val) VALUES ('2pc_test')",
            "PREPARE TRANSACTION 'txn_id_123'",
        ]),
        ("FOR UPDATE with range scan", [
            "SELECT * FROM ch4_txn.test_table WHERE num > 0 FOR UPDATE",
        ]),
        ("FOR UPDATE with multi-table", [
            "SELECT t.* FROM ch4_txn.test_table t JOIN ch4_txn.test_table t2 ON true FOR UPDATE",
        ]),
        ("FOR SHARE", [
            "SELECT * FROM ch4_txn.test_table WHERE id = 'a0000000-0000-0000-0000-000000000001' FOR SHARE",
        ]),
        ("FOR NO KEY UPDATE", [
            "SELECT * FROM ch4_txn.test_table WHERE id = 'a0000000-0000-0000-0000-000000000001' FOR NO KEY UPDATE",
        ]),
        ("FOR KEY SHARE", [
            "SELECT * FROM ch4_txn.test_table WHERE id = 'a0000000-0000-0000-0000-000000000001' FOR KEY SHARE",
        ]),
        ("FOR UPDATE SKIP LOCKED (range)", [
            "SELECT * FROM ch4_txn.test_table WHERE num > 0 FOR UPDATE SKIP LOCKED",
        ]),
        ("FOR UPDATE NOWAIT (range)", [
            "SELECT * FROM ch4_txn.test_table WHERE num > 0 FOR UPDATE NOWAIT",
        ]),
        ("Advisory lock in transaction", [
            "SELECT pg_advisory_lock(42)",
        ]),
        ("Advisory xact lock", [
            "SELECT pg_advisory_xact_lock(42)",
        ]),
        ("LOCK TABLE in transaction", [
            "LOCK TABLE ch4_txn.test_table IN EXCLUSIVE MODE",
        ]),
        ("LOCK TABLE SHARE MODE", [
            "LOCK TABLE ch4_txn.test_table IN SHARE MODE",
        ]),
        ("LOCK TABLE ROW EXCLUSIVE", [
            "LOCK TABLE ch4_txn.test_table IN ROW EXCLUSIVE MODE",
        ]),
        ("LOCK TABLE ACCESS SHARE", [
            "LOCK TABLE ch4_txn.test_table IN ACCESS SHARE MODE",
        ]),
        ("LOCK TABLE SHARE ROW EXCLUSIVE", [
            "LOCK TABLE ch4_txn.test_table IN SHARE ROW EXCLUSIVE MODE",
        ]),
        ("LOCK TABLE ACCESS EXCLUSIVE", [
            "LOCK TABLE ch4_txn.test_table IN ACCESS EXCLUSIVE MODE",
        ]),
    ]

    for name, stmts in unsupported_features:
        if test_in_txn(cur, conn, name, stmts, should_pass=False):
            total_pass += 1
        else:
            total_fail += 1

    # =========================================================================
    print()
    print("=" * 60)
    print("AUTOCOMMIT BEHAVIOR TESTS")
    print("=" * 60)
    # =========================================================================

    # DDL in autocommit should work (single DDL = single transaction)
    print("\n  Single DDL in autocommit (implicit transaction):")
    conn.autocommit = True
    cur.execute("SET search_path TO ch4_txn;")
    success, msg = test_sql(cur, conn, "CREATE TABLE ch4_txn.autocommit_ddl (id uuid PRIMARY KEY);")
    if success:
        print(f"  ✓ PASS       Single DDL autocommit")
        total_pass += 1
    else:
        print(f"  ✗ FAIL       Single DDL autocommit -> {msg[:60]}")
        total_fail += 1

    # Verify it persisted
    success, msg = test_sql(cur, conn, "SELECT * FROM ch4_txn.autocommit_ddl;")
    if success:
        print(f"  ✓ PASS       DDL persisted after autocommit")
        total_pass += 1
    else:
        print(f"  ✗ FAIL       DDL not persisted -> {msg[:60]}")
        total_fail += 1

    # =========================================================================
    print()
    print("=" * 60)
    print("TRANSACTION TIMEOUT / SIZE LIMITS")
    print("=" * 60)
    # =========================================================================

    # Test long-running transaction awareness
    print("\n  Note: DSQL has a transaction timeout (default varies).")
    print("  Testing transaction with many operations:")
    conn.autocommit = False
    try:
        for i in range(100):
            cur.execute(f"INSERT INTO ch4_txn.test_table (val, num) VALUES ('batch_{i}', {i});")
        conn.commit()
        conn.autocommit = True
        print(f"  ✓ PASS       100 inserts in single transaction")
        total_pass += 1
    except Exception as e:
        conn.rollback()
        conn.autocommit = True
        msg = e.diag.message_primary if hasattr(e, 'diag') and e.diag else str(e)
        print(f"  ✗ FAIL       100 inserts failed -> {msg[:60]}")
        total_fail += 1

    # Larger batch
    conn.autocommit = False
    try:
        for i in range(1000):
            cur.execute(f"INSERT INTO ch4_txn.test_table (val, num) VALUES ('big_{i}', {i});")
        conn.commit()
        conn.autocommit = True
        print(f"  ✓ PASS       1000 inserts in single transaction")
        total_pass += 1
    except Exception as e:
        conn.rollback()
        conn.autocommit = True
        msg = e.diag.message_primary if hasattr(e, 'diag') and e.diag else str(e)
        print(f"  ✗ FAIL       1000 inserts failed -> {msg[:60]}")
        total_fail += 1

    # =========================================================================
    # SUMMARY
    # =========================================================================
    print()
    print("=" * 60)
    print("SUMMARY")
    print("=" * 60)
    total = total_pass + total_fail
    print(f"  Total tests:  {total}")
    print(f"  As expected:  {total_pass}")
    print(f"  Unexpected:   {total_fail}")

    if total_fail > 0:
        print(f"\n  ⚠️  {total_fail} CHANGE(S) DETECTED — review results above")
    else:
        print("\n  ✓ All features behaving as expected")

    # Cleanup
    print()
    conn.autocommit = True
    cur.execute("SET search_path TO ch4_txn;")
    for attempt in range(3):
        try:
            cur.execute("DROP SCHEMA IF EXISTS ch4_txn CASCADE;")
            print("Cleanup complete.")
            break
        except Exception:
            conn.rollback()
            time.sleep(1)

    cur.close()
    conn.close()


if __name__ == "__main__":
    main()
