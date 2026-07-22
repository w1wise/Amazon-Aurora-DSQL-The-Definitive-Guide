#!/usr/bin/env python3
"""Amazon Aurora DSQL: The Definitive Guide, by Wendy L. Wise
Test: What referential integrity features does DSQL support?

Run periodically to detect when foreign key support is added.
Based on: https://docs.aws.amazon.com/aurora-dsql/latest/userguide/
"""
import argparse
from dsql_helper import connect


def test_constraint(cur, conn, name, sql, schema="ch4_fk_test"):
    """Try to execute a constraint-related SQL statement."""
    try:
        cur.execute(sql)
        return True, "accepted"
    except Exception as e:
        conn.rollback()
        cur.execute(f"SET search_path TO {schema};")
        msg = e.diag.message_primary if hasattr(e, 'diag') and e.diag else str(e)
        return False, msg


def main():
    parser = argparse.ArgumentParser(description="Test DSQL referential integrity support")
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

    cur.execute("DROP SCHEMA IF EXISTS ch4_fk_test CASCADE;")
    cur.execute("CREATE SCHEMA ch4_fk_test;")
    cur.execute("SET search_path TO ch4_fk_test;")

    # Create parent table
    cur.execute("""
        CREATE TABLE parents (
            id uuid DEFAULT gen_random_uuid() PRIMARY KEY,
            name text NOT NULL
        );
    """)
    cur.execute("INSERT INTO parents (id, name) VALUES ('a0000000-0000-0000-0000-000000000001', 'Parent 1');")

    # =========================================================================
    print("=" * 60)
    print("FOREIGN KEY CONSTRAINT TESTS")
    print("=" * 60)
    # =========================================================================

    tests = []

    # Test 1: Inline FK reference
    tests.append(("Inline FK (REFERENCES)", """
        CREATE TABLE fk_inline (
            id uuid DEFAULT gen_random_uuid() PRIMARY KEY,
            parent_id uuid REFERENCES parents(id)
        );
    """))

    # Test 2: Named FK constraint
    tests.append(("Named FK constraint", """
        CREATE TABLE fk_named (
            id uuid DEFAULT gen_random_uuid() PRIMARY KEY,
            parent_id uuid,
            CONSTRAINT fk_parent FOREIGN KEY (parent_id) REFERENCES parents(id)
        );
    """))

    # Test 3: FK with ON DELETE CASCADE
    tests.append(("FK ON DELETE CASCADE", """
        CREATE TABLE fk_cascade (
            id uuid DEFAULT gen_random_uuid() PRIMARY KEY,
            parent_id uuid REFERENCES parents(id) ON DELETE CASCADE
        );
    """))

    # Test 4: FK with ON DELETE SET NULL
    tests.append(("FK ON DELETE SET NULL", """
        CREATE TABLE fk_setnull (
            id uuid DEFAULT gen_random_uuid() PRIMARY KEY,
            parent_id uuid REFERENCES parents(id) ON DELETE SET NULL
        );
    """))

    # Test 5: FK with ON UPDATE CASCADE
    tests.append(("FK ON UPDATE CASCADE", """
        CREATE TABLE fk_update (
            id uuid DEFAULT gen_random_uuid() PRIMARY KEY,
            parent_id uuid REFERENCES parents(id) ON UPDATE CASCADE
        );
    """))

    # Test 6: FK with ON DELETE RESTRICT
    tests.append(("FK ON DELETE RESTRICT", """
        CREATE TABLE fk_restrict (
            id uuid DEFAULT gen_random_uuid() PRIMARY KEY,
            parent_id uuid REFERENCES parents(id) ON DELETE RESTRICT
        );
    """))

    # Test 7: Composite FK
    cur.execute("""
        CREATE TABLE composite_parent (
            tenant_id uuid,
            item_id uuid,
            name text,
            PRIMARY KEY (tenant_id, item_id)
        );
    """)
    tests.append(("Composite FK (multi-column)", """
        CREATE TABLE fk_composite (
            id uuid DEFAULT gen_random_uuid() PRIMARY KEY,
            tenant_id uuid,
            item_id uuid,
            FOREIGN KEY (tenant_id, item_id) REFERENCES composite_parent(tenant_id, item_id)
        );
    """))

    # Test 8: Self-referencing FK
    tests.append(("Self-referencing FK", """
        CREATE TABLE fk_self (
            id uuid DEFAULT gen_random_uuid() PRIMARY KEY,
            parent_id uuid REFERENCES fk_self(id)
        );
    """))

    # Test 9: ALTER TABLE ADD FK
    cur.execute("""
        CREATE TABLE fk_alter_target (
            id uuid DEFAULT gen_random_uuid() PRIMARY KEY,
            parent_id uuid
        );
    """)
    tests.append(("ALTER TABLE ADD FK", """
        ALTER TABLE fk_alter_target
        ADD CONSTRAINT fk_added FOREIGN KEY (parent_id) REFERENCES parents(id);
    """))

    # Test 10: ON DELETE SET DEFAULT
    tests.append(("FK ON DELETE SET DEFAULT", """
        CREATE TABLE fk_setdefault (
            id uuid DEFAULT gen_random_uuid() PRIMARY KEY,
            parent_id uuid DEFAULT 'a0000000-0000-0000-0000-000000000001'
                REFERENCES parents(id) ON DELETE SET DEFAULT
        );
    """))

    # Test 11: ON UPDATE SET NULL
    tests.append(("FK ON UPDATE SET NULL", """
        CREATE TABLE fk_update_setnull (
            id uuid DEFAULT gen_random_uuid() PRIMARY KEY,
            parent_id uuid REFERENCES parents(id) ON UPDATE SET NULL
        );
    """))

    # Test 12: ON UPDATE SET DEFAULT
    tests.append(("FK ON UPDATE SET DEFAULT", """
        CREATE TABLE fk_update_setdefault (
            id uuid DEFAULT gen_random_uuid() PRIMARY KEY,
            parent_id uuid DEFAULT 'a0000000-0000-0000-0000-000000000001'
                REFERENCES parents(id) ON UPDATE SET DEFAULT
        );
    """))

    # Test 13: ON UPDATE RESTRICT
    tests.append(("FK ON UPDATE RESTRICT", """
        CREATE TABLE fk_update_restrict (
            id uuid DEFAULT gen_random_uuid() PRIMARY KEY,
            parent_id uuid REFERENCES parents(id) ON UPDATE RESTRICT
        );
    """))

    # Test 14: ON DELETE NO ACTION (default)
    tests.append(("FK ON DELETE NO ACTION", """
        CREATE TABLE fk_noaction (
            id uuid DEFAULT gen_random_uuid() PRIMARY KEY,
            parent_id uuid REFERENCES parents(id) ON DELETE NO ACTION
        );
    """))

    # Test 15: MATCH FULL
    tests.append(("FK MATCH FULL", """
        CREATE TABLE fk_match_full (
            id uuid DEFAULT gen_random_uuid() PRIMARY KEY,
            parent_id uuid REFERENCES parents(id) MATCH FULL
        );
    """))

    # Test 16: MATCH SIMPLE
    tests.append(("FK MATCH SIMPLE", """
        CREATE TABLE fk_match_simple (
            id uuid DEFAULT gen_random_uuid() PRIMARY KEY,
            parent_id uuid REFERENCES parents(id) MATCH SIMPLE
        );
    """))

    # Test 17: DEFERRABLE INITIALLY DEFERRED
    tests.append(("FK DEFERRABLE INITIALLY DEFERRED", """
        CREATE TABLE fk_deferred (
            id uuid DEFAULT gen_random_uuid() PRIMARY KEY,
            parent_id uuid REFERENCES parents(id) DEFERRABLE INITIALLY DEFERRED
        );
    """))

    # Test 18: DEFERRABLE INITIALLY IMMEDIATE
    tests.append(("FK DEFERRABLE INITIALLY IMMEDIATE", """
        CREATE TABLE fk_immediate (
            id uuid DEFAULT gen_random_uuid() PRIMARY KEY,
            parent_id uuid REFERENCES parents(id) DEFERRABLE INITIALLY IMMEDIATE
        );
    """))

    # Test 19: NOT VALID FK
    cur.execute("""
        CREATE TABLE fk_notvalid_target (
            id uuid DEFAULT gen_random_uuid() PRIMARY KEY,
            parent_id uuid
        );
    """)
    tests.append(("FK NOT VALID", """
        ALTER TABLE fk_notvalid_target
        ADD CONSTRAINT fk_nv FOREIGN KEY (parent_id) REFERENCES parents(id) NOT VALID;
    """))

    # Test 20: VALIDATE CONSTRAINT on FK
    tests.append(("VALIDATE CONSTRAINT (FK)", """
        ALTER TABLE fk_notvalid_target VALIDATE CONSTRAINT fk_nv;
    """))

    fk_pass = 0
    fk_fail = 0
    for name, sql in tests:
        success, result = test_constraint(cur, conn, name, sql)
        if success:
            fk_pass += 1
            status = "✓ SUPPORTED"
        else:
            fk_fail += 1
            status = "✗ REJECTED"
        print(f"  {status}  {name:<30} -> {result[:50]}")

    # =========================================================================
    print()
    print("=" * 60)
    print("OTHER CONSTRAINT TESTS (for reference)")
    print("=" * 60)
    # =========================================================================

    other_tests = []

    # These should work
    other_tests.append(("PRIMARY KEY", """
        CREATE TABLE pk_test (id uuid PRIMARY KEY, val text);
    """, True))

    other_tests.append(("UNIQUE constraint", """
        CREATE TABLE unique_test (id uuid PRIMARY KEY, email text UNIQUE);
    """, True))

    other_tests.append(("NOT NULL", """
        CREATE TABLE notnull_test (id uuid PRIMARY KEY, name text NOT NULL);
    """, True))

    other_tests.append(("CHECK constraint", """
        CREATE TABLE check_test (id uuid PRIMARY KEY, age integer CHECK (age > 0));
    """, True))

    other_tests.append(("DEFAULT value", """
        CREATE TABLE default_test (id uuid DEFAULT gen_random_uuid() PRIMARY KEY, created_at timestamptz DEFAULT now());
    """, True))

    other_pass = 0
    other_fail = 0
    for name, sql, expected in other_tests:
        success, result = test_constraint(cur, conn, name, sql)
        if success == expected:
            other_pass += 1
            status = "✓ PASS" if success else "✓ PASS (rejected)"
        else:
            other_fail += 1
            status = "! UNEXPECTED"
        print(f"  {status}  {name:<30} -> {result[:50]}")

    # =========================================================================
    # FK enforcement test (only runs if FK creation succeeded)
    # =========================================================================
    if fk_pass > 0:
        print()
        print("=" * 60)
        print("FK ENFORCEMENT TESTS (FK creation succeeded!)")
        print("=" * 60)

        # Test: insert with invalid parent
        print("\n  Testing insert with non-existent parent_id...")
        try:
            cur.execute("""
                INSERT INTO fk_inline (parent_id)
                VALUES ('deadbeef-dead-dead-dead-deaddeaddead');
            """)
            print("    ! Insert with bad FK accepted (not enforced?)")
        except Exception as e:
            conn.rollback()
            cur.execute("SET search_path TO ch4_fk_test;")
            print(f"    ✓ Insert rejected: {e.diag.message_primary if hasattr(e, 'diag') and e.diag else e}")

        # Test: insert with valid parent
        print("  Testing insert with valid parent_id...")
        try:
            cur.execute("""
                INSERT INTO fk_inline (parent_id)
                VALUES ('a0000000-0000-0000-0000-000000000001');
            """)
            print("    ✓ Insert with valid FK accepted")
        except Exception as e:
            conn.rollback()
            cur.execute("SET search_path TO ch4_fk_test;")
            print(f"    ✗ Insert rejected: {e.diag.message_primary if hasattr(e, 'diag') and e.diag else e}")

        # Test: delete parent with children
        print("  Testing delete parent that has children...")
        try:
            cur.execute("DELETE FROM parents WHERE id = 'a0000000-0000-0000-0000-000000000001';")
            print("    ! Parent delete accepted (FK not enforced on delete?)")
        except Exception as e:
            conn.rollback()
            cur.execute("SET search_path TO ch4_fk_test;")
            print(f"    ✓ Delete rejected: {e.diag.message_primary if hasattr(e, 'diag') and e.diag else e}")

    # =========================================================================
    print()
    print("=" * 60)
    print("SUMMARY")
    print("=" * 60)
    print(f"  Foreign key tests:   {fk_pass} supported, {fk_fail} rejected")
    print(f"  Other constraints:   {other_pass} as expected, {other_fail} unexpected")

    if fk_pass > 0:
        print(f"\n  🎉 FOREIGN KEY SUPPORT DETECTED! {fk_pass} FK variant(s) accepted.")
        print("     Review enforcement tests above to confirm they are actually enforced.")
    else:
        print("\n  Foreign keys still not supported. Use application-level referential integrity.")
        print("  See: referential_integrity.py for the workaround pattern.")

    # Cleanup (retry on OCC conflict)
    print()
    for attempt in range(3):
        try:
            cur.execute("DROP SCHEMA ch4_fk_test CASCADE;")
            print("Cleanup complete.")
            break
        except Exception:
            conn.rollback()
            import time
            time.sleep(1)

    cur.close()
    conn.close()


if __name__ == "__main__":
    main()
