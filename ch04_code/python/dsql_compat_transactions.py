#!/usr/bin/env python3
"""Amazon Aurora DSQL: The Definitive Guide, by Wendy L. Wise

Comprehensive test of DSQL transaction behavior vs PostgreSQL.
Run periodically to detect when new transaction features are added.
Based on: https://docs.aws.amazon.com/aurora-dsql/latest/userguide/working-with-postgresql-compatibility-supported-sql-features.html

The connection stays in autocommit mode and every test issues its own
BEGIN/COMMIT. If psycopg2 opened the transaction for us, statements like
BEGIN ISOLATION LEVEL ... would never reach DSQL as transaction openers.
"""
import argparse

import psycopg2

from dsql_helper import connect, drop_schema, error_message, report

SCHEMA = "ch4_txn"
ROW1 = "a0000000-0000-0000-0000-000000000001"
ROW2 = "a0000000-0000-0000-0000-000000000002"


def must_fail(sqlstate, sql):
    """Mark a statement that has to fail with this SQLSTATE."""
    return (sqlstate, sql)


def expect_error(cur, sqlstate, sql):
    try:
        cur.execute(sql)
    except psycopg2.Error as e:
        if e.pgcode != sqlstate:
            raise
    else:
        raise AssertionError(f"expected SQLSTATE {sqlstate}, but it succeeded: {sql[:60]}")


def run_txn(cur, conn, statements):
    """Run statements in order and return (success, message).

    Each test supplies its own BEGIN and COMMIT. On error, roll back any
    open transaction so the next test starts clean. A statement wrapped in
    must_fail() has to raise an error, and the test carries on after it.
    """
    try:
        for sql in statements:
            if isinstance(sql, tuple):
                expect_error(cur, *sql)
            else:
                cur.execute(sql)
        return True, "accepted"
    except Exception as e:
        msg = error_message(e)
        try:
            cur.execute("ROLLBACK;")
        except Exception:
            conn.rollback()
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
    print("Test baseline: PostgreSQL 16")
    print()

    # Setup
    cur.execute(f"DROP SCHEMA IF EXISTS {SCHEMA} CASCADE;")
    cur.execute(f"CREATE SCHEMA {SCHEMA};")
    cur.execute(f"SET search_path TO {SCHEMA};")
    cur.execute("""CREATE TABLE ch4_txn.test_table (
        id uuid DEFAULT gen_random_uuid() PRIMARY KEY,
        val text,
        num integer DEFAULT 0
    );""")
    cur.execute(f"INSERT INTO ch4_txn.test_table (id, val, num) VALUES ('{ROW1}', 'row1', 1);")
    cur.execute(f"INSERT INTO ch4_txn.test_table (id, val, num) VALUES ('{ROW2}', 'row2', 2);")

    total_pass = 0
    total_fail = 0

    def run(tests, expected_pass):
        nonlocal total_pass, total_fail
        for name, stmts in tests:
            success, msg = run_txn(cur, conn, stmts)
            if report(name, success, msg, expected_pass):
                total_pass += 1
            else:
                total_fail += 1

    def section(title):
        print()
        print("=" * 60)
        print(title)
        print("=" * 60)

    upd1 = f"UPDATE ch4_txn.test_table SET val = 'x' WHERE id = '{ROW1}'"
    sel1 = f"SELECT * FROM ch4_txn.test_table WHERE id = '{ROW1}'"

    # =========================================================================
    section("TRANSACTION BASICS — SUPPORTED (expected to succeed)")
    # =========================================================================
    run([
        ("BEGIN / COMMIT (DML only)", ["BEGIN", upd1, "COMMIT"]),
        ("BEGIN / multiple DML / COMMIT", [
            "BEGIN", upd1,
            f"UPDATE ch4_txn.test_table SET val = 'multi2' WHERE id = '{ROW2}'",
            "COMMIT"]),
        ("INSERT + UPDATE in same txn", [
            "BEGIN",
            "INSERT INTO ch4_txn.test_table (val, num) VALUES ('new_row', 99)",
            "UPDATE ch4_txn.test_table SET num = 100 WHERE val = 'new_row'",
            "COMMIT"]),
        ("INSERT + DELETE in same txn", [
            "BEGIN",
            "INSERT INTO ch4_txn.test_table (val, num) VALUES ('to_delete', 0)",
            "DELETE FROM ch4_txn.test_table WHERE val = 'to_delete'",
            "COMMIT"]),
        ("SELECT + UPDATE in same txn", ["BEGIN", sel1, upd1, "COMMIT"]),
        ("FOR UPDATE (equality)", ["BEGIN", sel1 + " FOR UPDATE", upd1, "COMMIT"]),
        ("FOR UPDATE (range scan)", [
            "BEGIN", "SELECT * FROM ch4_txn.test_table WHERE num > 0 FOR UPDATE", "COMMIT"]),
        ("FOR UPDATE (multi-table)", [
            "BEGIN",
            "SELECT t.* FROM ch4_txn.test_table t JOIN ch4_txn.test_table t2 ON true FOR UPDATE",
            "COMMIT"]),
        ("FOR UPDATE SKIP LOCKED", [
            "BEGIN", "SELECT * FROM ch4_txn.test_table WHERE num > 0 FOR UPDATE SKIP LOCKED", "COMMIT"]),
        ("FOR UPDATE NOWAIT", [
            "BEGIN", "SELECT * FROM ch4_txn.test_table WHERE num > 0 FOR UPDATE NOWAIT", "COMMIT"]),
        ("FOR KEY SHARE", ["BEGIN", sel1 + " FOR KEY SHARE", "COMMIT"]),
        ("SET CONSTRAINTS ALL DEFERRED", ["BEGIN", "SET CONSTRAINTS ALL DEFERRED", "COMMIT"]),
        ("SET CONSTRAINTS ALL IMMEDIATE", ["BEGIN", "SET CONSTRAINTS ALL IMMEDIATE", "COMMIT"]),
    ], expected_pass=True)

    # =========================================================================
    section("TRANSACTION CONTROL — SUPPORTED (expected to succeed)")
    # =========================================================================
    run([
        ("BEGIN TRANSACTION", ["BEGIN TRANSACTION", "SELECT 1", "COMMIT"]),
        ("START TRANSACTION", ["START TRANSACTION", "SELECT 1", "COMMIT"]),
        ("BEGIN ISOLATION LEVEL REPEATABLE READ", [
            "BEGIN ISOLATION LEVEL REPEATABLE READ", sel1, "COMMIT"]),
        ("START TRANSACTION ISOLATION LEVEL REPEATABLE READ", [
            "START TRANSACTION ISOLATION LEVEL REPEATABLE READ", sel1, "COMMIT"]),
        ("BEGIN READ ONLY", ["BEGIN READ ONLY", sel1, "COMMIT"]),
        ("BEGIN READ WRITE", ["BEGIN READ WRITE", upd1, "COMMIT"]),
        ("COMMIT AND NO CHAIN", ["BEGIN", upd1, "COMMIT AND NO CHAIN"]),
        ("END (alias for COMMIT)", ["BEGIN", upd1, "END"]),
        ("ROLLBACK", [
            "BEGIN", "INSERT INTO ch4_txn.test_table (val) VALUES ('will_rollback')", "ROLLBACK"]),
        ("ABORT (alias for ROLLBACK)", [
            "BEGIN", "INSERT INTO ch4_txn.test_table (val) VALUES ('will_abort')", "ABORT"]),
        ("SET SESSION CHARACTERISTICS ... REPEATABLE READ", [
            "SET SESSION CHARACTERISTICS AS TRANSACTION ISOLATION LEVEL REPEATABLE READ"]),
    ], expected_pass=True)

    # Confirm the rolled-back and aborted rows really are gone
    cur.execute("SELECT count(*) AS n FROM ch4_txn.test_table WHERE val IN ('will_rollback', 'will_abort');")
    leftover = cur.fetchone()["n"]
    if report("ROLLBACK/ABORT discarded writes", leftover == 0,
              f"{leftover} rows survived", expected_pass=True):
        total_pass += 1
    else:
        total_fail += 1

    # =========================================================================
    section("SAVEPOINTS — SUPPORTED (expected to succeed)")
    # =========================================================================
    def ins(val):
        return f"INSERT INTO ch4_txn.test_table (val) VALUES ('{val}')"

    dup = f"INSERT INTO ch4_txn.test_table (id, val) VALUES ('{ROW1}', 'sp_dup')"
    run([
        ("SAVEPOINT", ["BEGIN", ins("sp_keep"), "SAVEPOINT sp1", ins("sp_keep"), "COMMIT"]),
        ("ROLLBACK TO SAVEPOINT", [
            "BEGIN", ins("sp_keep"), "SAVEPOINT sp1", ins("sp_undone"),
            "ROLLBACK TO SAVEPOINT sp1", "COMMIT"]),
        ("RELEASE SAVEPOINT", [
            "BEGIN", "SAVEPOINT sp1", ins("sp_keep"), "RELEASE SAVEPOINT sp1", "COMMIT"]),
        ("Nested savepoints", [
            "BEGIN", "SAVEPOINT sp1", ins("sp_keep"), "SAVEPOINT sp2", ins("sp_undone"),
            "ROLLBACK TO SAVEPOINT sp2", "RELEASE SAVEPOINT sp1", "COMMIT"]),
        ("Recover from a unique violation", [
            "BEGIN", "SAVEPOINT sp1", must_fail("23505", dup),
            "ROLLBACK TO SAVEPOINT sp1", ins("sp_keep"), "COMMIT"]),
        ("Undo DDL, then run DML in the same txn", [
            "BEGIN", "SAVEPOINT sp1", "CREATE TABLE ch4_txn.undone_ddl (id int PRIMARY KEY)",
            "ROLLBACK TO SAVEPOINT sp1", ins("sp_keep"), "COMMIT"]),
    ], expected_pass=True)

    # The six tests insert seven rows to keep and two to undo
    cur.execute("""SELECT count(*) FILTER (WHERE val = 'sp_keep') AS kept,
                          count(*) FILTER (WHERE val = 'sp_undone') AS undone
                   FROM ch4_txn.test_table;""")
    row = cur.fetchone()
    if report("Savepoints kept and undid the right rows", row["kept"] == 7 and row["undone"] == 0,
              f"kept {row['kept']} (want 7), undone rows left {row['undone']} (want 0)",
              expected_pass=True):
        total_pass += 1
    else:
        total_fail += 1

    # =========================================================================
    section("DSQL-SPECIFIC CONSTRAINTS — UNSUPPORTED (expected to fail)")
    # =========================================================================
    run([
        ("DDL + DML in same transaction", [
            "BEGIN",
            "CREATE TABLE ch4_txn.ddl_dml_test (id int PRIMARY KEY)",
            "INSERT INTO ch4_txn.ddl_dml_test VALUES (1)",
            "COMMIT"]),
        ("Multiple DDL in same transaction", [
            "BEGIN",
            "CREATE TABLE ch4_txn.multi_ddl_1 (id int PRIMARY KEY)",
            "CREATE TABLE ch4_txn.multi_ddl_2 (id int PRIMARY KEY)",
            "COMMIT"]),
        ("DDL after DML in same transaction", [
            "BEGIN",
            "INSERT INTO ch4_txn.test_table (val) VALUES ('before_ddl')",
            "CREATE TABLE ch4_txn.after_dml (id int PRIMARY KEY)",
            "COMMIT"]),
        ("Write inside BEGIN READ ONLY", [
            "BEGIN READ ONLY", upd1, "COMMIT"]),
    ], expected_pass=False)

    # =========================================================================
    section("ISOLATION LEVELS — UNSUPPORTED (expected to fail)")
    # =========================================================================
    run([
        ("BEGIN ISOLATION LEVEL SERIALIZABLE", [
            "BEGIN ISOLATION LEVEL SERIALIZABLE", sel1, "COMMIT"]),
        ("BEGIN ISOLATION LEVEL READ COMMITTED", [
            "BEGIN ISOLATION LEVEL READ COMMITTED", sel1, "COMMIT"]),
        ("BEGIN ISOLATION LEVEL READ UNCOMMITTED", [
            "BEGIN ISOLATION LEVEL READ UNCOMMITTED", sel1, "COMMIT"]),
        ("SET TRANSACTION ISOLATION LEVEL (any level)", [
            "BEGIN", "SET TRANSACTION ISOLATION LEVEL REPEATABLE READ", "COMMIT"]),
        ("SET SESSION CHARACTERISTICS ... SERIALIZABLE", [
            "SET SESSION CHARACTERISTICS AS TRANSACTION ISOLATION LEVEL SERIALIZABLE"]),
        ("SET default_transaction_isolation", [
            "SET default_transaction_isolation = 'serializable'"]),
    ], expected_pass=False)

    # =========================================================================
    section("TRANSACTION FEATURES — UNSUPPORTED (expected to fail)")
    # =========================================================================
    run([
        ("DECLARE CURSOR", [
            "BEGIN", "DECLARE cur1 CURSOR FOR SELECT * FROM ch4_txn.test_table"]),
        ("COMMIT AND CHAIN", ["BEGIN", upd1, "COMMIT AND CHAIN"]),
        ("ROLLBACK AND CHAIN", [
            "BEGIN", "INSERT INTO ch4_txn.test_table (val) VALUES ('chain_rb')", "ROLLBACK AND CHAIN"]),
        ("SET TRANSACTION READ ONLY", ["BEGIN", sel1, "SET TRANSACTION READ ONLY"]),
        ("PREPARE TRANSACTION (2PC)", [
            "BEGIN", "INSERT INTO ch4_txn.test_table (val) VALUES ('2pc_test')",
            "PREPARE TRANSACTION 'txn_id_123'"]),
        ("FOR SHARE", ["BEGIN", sel1 + " FOR SHARE"]),
        ("FOR NO KEY UPDATE", ["BEGIN", sel1 + " FOR NO KEY UPDATE"]),
        ("Advisory lock in transaction", ["BEGIN", "SELECT pg_advisory_lock(42)"]),
        ("Advisory xact lock", ["BEGIN", "SELECT pg_advisory_xact_lock(42)"]),
        ("LOCK TABLE EXCLUSIVE", ["BEGIN", "LOCK TABLE ch4_txn.test_table IN EXCLUSIVE MODE"]),
        ("LOCK TABLE SHARE", ["BEGIN", "LOCK TABLE ch4_txn.test_table IN SHARE MODE"]),
        ("LOCK TABLE ROW EXCLUSIVE", ["BEGIN", "LOCK TABLE ch4_txn.test_table IN ROW EXCLUSIVE MODE"]),
        ("LOCK TABLE ACCESS SHARE", ["BEGIN", "LOCK TABLE ch4_txn.test_table IN ACCESS SHARE MODE"]),
        ("LOCK TABLE ACCESS EXCLUSIVE", ["BEGIN", "LOCK TABLE ch4_txn.test_table IN ACCESS EXCLUSIVE MODE"]),
    ], expected_pass=False)

    # =========================================================================
    section("AUTOCOMMIT BEHAVIOR")
    # =========================================================================
    run([
        ("Single DDL in autocommit", ["CREATE TABLE ch4_txn.autocommit_ddl (id uuid PRIMARY KEY)"]),
        ("DDL persisted after autocommit", ["SELECT * FROM ch4_txn.autocommit_ddl"]),
    ], expected_pass=True)

    # =========================================================================
    section("TRANSACTION SIZE LIMITS (3,000 rows per transaction)")
    # =========================================================================
    def bulk_insert(n):
        values = ",".join(f"('bulk', {i})" for i in range(n))
        return f"INSERT INTO ch4_txn.test_table (val, num) VALUES {values}"

    def bulk(n):
        return ["BEGIN", bulk_insert(n), "COMMIT"]

    run([("1,000 rows in one transaction", bulk(1000)),
         ("3,000 rows in one transaction", bulk(3000)),
         ("Rolled-back rows don't count toward 3,000", [
             "BEGIN", "SAVEPOINT sp1", bulk_insert(2000),
             "ROLLBACK TO SAVEPOINT sp1", bulk_insert(2000), "COMMIT"])], expected_pass=True)
    run([("3,001 rows in one transaction", bulk(3001))], expected_pass=False)

    # =========================================================================
    section("SUMMARY")
    # =========================================================================
    total = total_pass + total_fail
    print(f"  Total tests:  {total}")
    print(f"  As expected:  {total_pass}")
    print(f"  Unexpected:   {total_fail}")

    if total_fail > 0:
        print(f"\n  ⚠️  {total_fail} CHANGE(S) DETECTED — review results above")
    else:
        print("\n  ✓ All features behaving as expected")

    print()
    drop_schema(cur, conn, SCHEMA)
    cur.close()
    conn.close()


if __name__ == "__main__":
    main()
