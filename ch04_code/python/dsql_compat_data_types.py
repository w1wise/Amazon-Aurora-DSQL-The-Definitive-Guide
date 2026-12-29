#!/usr/bin/env python3
"""Amazon Aurora DSQL: The Definitive Guide, by Wendy L. Wise

Test DSQL data type support and behavior differences.

Run periodically to detect changes in supported/unsupported data types.
Based on: https://docs.aws.amazon.com/aurora-dsql/latest/userguide/working-with-postgresql-compatibility-supported-data-types.html
"""
import argparse
import time
from dsql_helper import connect, drop_schema, error_message


def test_column_type(cur, conn, type_name, column_def, insert_val, schema="ch4_types"):
    """Try to create a table with the given column type, insert, and read back."""
    table = f"test_{''.join(c if c.isalnum() else '_' for c in type_name)}"
    try:
        cur.execute(f"CREATE TABLE {table} (id uuid DEFAULT gen_random_uuid() PRIMARY KEY, val {column_def});")
        cur.execute(f"INSERT INTO {table} (val) VALUES ({insert_val});")
        cur.execute(f"SELECT val FROM {table};")
        result = cur.fetchone()['val']
        return True, str(result)
    except Exception as e:
        conn.rollback()
        cur.execute(f"SET search_path TO {schema};")
        msg = e.diag.message_primary if hasattr(e, 'diag') and e.diag else str(e)
        return False, msg


def test_runtime_type(cur, conn, type_name, query, schema="ch4_types"):
    """Test a query-runtime-only type (works in expressions, not as columns)."""
    try:
        cur.execute(query)
        result = cur.fetchone()
        val = list(result.values())[0] if result else "NULL"
        return True, str(val)
    except Exception as e:
        conn.rollback()
        cur.execute(f"SET search_path TO {schema};")
        msg = e.diag.message_primary if hasattr(e, 'diag') and e.diag else str(e)
        return False, msg


def main():
    parser = argparse.ArgumentParser(description="Test DSQL data types")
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

    cur.execute("DROP SCHEMA IF EXISTS ch4_types CASCADE;")
    cur.execute("CREATE SCHEMA ch4_types;")
    cur.execute("SET search_path TO ch4_types;")

    # =========================================================================
    # SUPPORTED COLUMN TYPES (per official docs)
    # =========================================================================
    supported_column_types = [
        # Numeric
        ("smallint", "smallint", "42"),
        ("integer", "integer", "100000"),
        ("bigint", "bigint", "9223372036854775807"),
        ("real", "real", "3.14"),
        ("double precision", "double precision", "3.141592653589793"),
        ("numeric(10,2)", "numeric(10,2)", "12345.67"),
        ("numeric", "numeric", "123.456"),
        ("numeric NaN", "numeric", "'NaN'"),
        # Character
        ("char(10)", "char(10)", "'hello'"),
        ("bpchar(10)", "bpchar(10)", "'bpchar'"),
        ("varchar(255)", "varchar(255)", "'hello world'"),
        ("varchar no limit", "varchar", "'no limit'"),
        ("text", "text", "'a long string'"),
        # Date/Time
        ("date", "date", "'2026-01-15'"),
        ("time", "time", "'14:30:00'"),
        ("timetz", "time with time zone", "'14:30:00+05'"),
        ("timestamp", "timestamp", "'2026-01-15 14:30:00'"),
        ("timestamptz", "timestamptz", "'2026-01-15 14:30:00+00'"),
        ("interval", "interval", "'2 hours 30 minutes'"),
        # Miscellaneous
        ("boolean", "boolean", "true"),
        ("bytea", "bytea", "E'\\\\xDEADBEEF'"),
        ("uuid", "uuid", "gen_random_uuid()"),
        ("json", "json", "'{\"key\": \"value\"}'"),
        ("jsonb", "jsonb", "'{\"key\": \"value\"}'"),
        ("numeric(1000,500)", "numeric(1000,500)", "1.5"),
        ("oid", "oid", "1"),
        # Network addresses
        ("inet", "inet", "'192.168.1.1'"),
        ("inet (IPv6)", "inet", "'2001:db8::5'"),
        ("cidr", "cidr", "'192.168.1.0/24'"),
        ("macaddr", "macaddr", "'08:00:2b:01:02:03'"),
        ("macaddr8", "macaddr8", "'08:00:2b:01:02:03:04:05'"),
    ]

    # =========================================================================
    # QUERY RUNTIME TYPES AND EXPRESSIONS
    # Arrays work in expressions but NOT as column types.
    # =========================================================================
    runtime_types = [
        ("array (integer)", "SELECT ARRAY[1,2,3] AS val;"),
        ("array (text)", "SELECT ARRAY['a','b','c'] AS val;"),
        ("array (boolean)", "SELECT ARRAY[true,false] AS val;"),
        ("array (uuid)", "SELECT ARRAY[gen_random_uuid()] AS val;"),
        ("multi-dimensional array", "SELECT ARRAY[[1,2],[3,4]] AS val;"),
        ("string_to_array", "SELECT string_to_array('a,b,c', ',') AS val;"),
        ("array_agg", "SELECT array_agg(x) AS val FROM generate_series(1,3) x;"),
        ("inet operations", "SELECT '192.168.1.1'::inet << '192.168.0.0/16'::inet AS val;"),
        ("jsonb cast", "SELECT '{\"key\": \"value\"}'::jsonb AS val;"),
        ("jsonb containment", "SELECT '{\"a\":1,\"b\":2}'::jsonb @> '{\"a\":1}'::jsonb AS val;"),
        ("jsonb path query", "SELECT jsonb_path_query_first('{\"a\":1}'::jsonb, '$.a') AS val;"),
        ("jsonb_build_object", "SELECT jsonb_build_object('k', 'v') AS val;"),
    ]

    # Runtime types should NOT work as column types
    runtime_as_columns = [
        ("integer[]", "integer[]", "ARRAY[1,2,3]"),
        ("text[]", "text[]", "ARRAY['a','b','c']"),
        ("boolean[]", "boolean[]", "ARRAY[true,false]"),
        ("uuid[]", "uuid[]", "ARRAY[gen_random_uuid()]"),
    ]

    # =========================================================================
    # UNSUPPORTED TYPES (not in docs at all)
    # =========================================================================
    unsupported_types = [
        ("xml", "xml", "'<root>test</root>'"),
        ("money", "money", "'12.34'"),
        ("serial", "serial", "DEFAULT"),
        ("bigserial", "bigserial", "DEFAULT"),
        ("smallserial", "smallserial", "DEFAULT"),
        ("bit(8)", "bit(8)", "B'10101010'"),
        ("bit varying(8)", "bit varying(8)", "B'101'"),
        ("point", "point", "'(1,2)'"),
        ("line", "line", "'{1,2,3}'"),
        ("lseg", "lseg", "'[(0,0),(1,1)]'"),
        ("box", "box", "'((0,0),(1,1))'"),
        ("path", "path", "'((0,0),(1,1),(2,0))'"),
        ("polygon", "polygon", "'((0,0),(1,1),(2,0))'"),
        ("circle", "circle", "'<(0,0),5>'"),
        ("tsvector", "tsvector", "to_tsvector('english', 'hello world')"),
        ("tsquery", "tsquery", "to_tsquery('english', 'hello')"),
        ("int4range", "int4range", "'[1,10)'"),
        ("int8range", "int8range", "'[1,100)'"),
        ("numrange", "numrange", "'[1.0,10.0)'"),
        ("tsrange", "tsrange", "'[2026-01-01, 2026-02-01)'"),
        ("tstzrange", "tstzrange", "'[2026-01-01 00:00:00+00, 2026-02-01 00:00:00+00)'"),
        ("daterange", "daterange", "'[2026-01-01, 2026-02-01)'"),
        ("int4multirange", "int4multirange", "'{[1,5), [8,10)}'"),
        ("hstore", "hstore", "'key=>value'"),
    ]

    # --- Run supported column type tests ---
    print("=" * 60)
    print("SUPPORTED COLUMN TYPES (expected to succeed)")
    print("=" * 60)
    supported_pass = 0
    supported_fail = 0
    for type_name, col_def, insert_val in supported_column_types:
        success, result = test_column_type(cur, conn, type_name, col_def, insert_val)
        status = "✓ PASS" if success else "✗ FAIL"
        if success:
            supported_pass += 1
        else:
            supported_fail += 1
        print(f"  {status}  {type_name:<20} -> {result[:60]}")

    # --- Run query runtime type tests ---
    print()
    print("=" * 60)
    print("QUERY RUNTIME TYPES AND EXPRESSIONS (expected to succeed)")
    print("=" * 60)
    runtime_pass = 0
    runtime_fail = 0
    for type_name, query in runtime_types:
        success, result = test_runtime_type(cur, conn, type_name, query)
        status = "✓ PASS" if success else "✗ FAIL"
        if success:
            runtime_pass += 1
        else:
            runtime_fail += 1
        print(f"  {status}  {type_name:<20} -> {result[:60]}")

    # --- Runtime types as columns (expected to fail) ---
    print()
    print("=" * 60)
    print("RUNTIME TYPES AS COLUMNS (expected to fail)")
    print("=" * 60)
    rt_col_pass = 0
    rt_col_fail = 0
    for type_name, col_def, insert_val in runtime_as_columns:
        success, result = test_column_type(cur, conn, type_name, col_def, insert_val)
        if not success:
            rt_col_pass += 1
            status = "✓ PASS (rejected)"
        else:
            rt_col_fail += 1
            status = "! UNEXPECTED (accepted)"
        print(f"  {status}  {type_name:<20} -> {result[:60]}")

    # --- Unsupported types ---
    print()
    print("=" * 60)
    print("UNSUPPORTED DATA TYPES (expected to fail)")
    print("=" * 60)
    unsupported_pass = 0
    unsupported_fail = 0
    for type_name, col_def, insert_val in unsupported_types:
        success, result = test_column_type(cur, conn, type_name, col_def, insert_val)
        if not success:
            unsupported_pass += 1
            status = "✓ PASS (rejected)"
        else:
            unsupported_fail += 1
            status = "! UNEXPECTED (accepted)"
        print(f"  {status}  {type_name:<20} -> {result[:60]}")

    # --- Numeric precision behavior ---
    print()
    print("=" * 60)
    print("NUMERIC PRECISION BEHAVIOR")
    print("=" * 60)
    cur.execute("CREATE TABLE numeric_default_test (val numeric);")
    cur.execute("INSERT INTO numeric_default_test VALUES (123456789012.123456789);")
    cur.execute("SELECT val FROM numeric_default_test;")
    result = cur.fetchone()['val']
    print(f"  numeric (no precision):  input=123456789012.123456789  stored={result}")
    print(f"  Note: defaults to numeric(18,6) — max 12 integer digits, 6 decimal")

    try:
        cur.execute("INSERT INTO numeric_default_test VALUES (123456789012345678.123456);")
        print("  numeric (no precision):  19+ integer digits accepted (default changed?)")
    except Exception as e:
        conn.rollback()
        print(f"  numeric (no precision):  19+ integer digits rejected -> {error_message(e)}")

    cur.execute("CREATE TABLE numeric_wide_test (val numeric(1000,10));")
    big = "9" * 990 + ".1234567890"
    cur.execute(f"INSERT INTO numeric_wide_test VALUES ({big});")
    cur.execute("SELECT length(val::text) AS digits FROM numeric_wide_test;")
    result = cur.fetchone()['digits']
    print(f"  numeric(1000,10):        stored a {result}-character value")
    print(f"  Note: max precision is 1000 when declared explicitly")

    # --- Collation behavior ---
    print()
    print("=" * 60)
    print("COLLATION BEHAVIOR (C collation)")
    print("=" * 60)
    cur.execute("CREATE TABLE collation_test (val text);")
    cur.execute("INSERT INTO collation_test VALUES ('apple'), ('Banana'), ('cherry'), ('Apricot');")
    cur.execute("SELECT val FROM collation_test ORDER BY val;")
    results = [r['val'] for r in cur.fetchall()]
    print(f"  Sorted: {results}")
    print(f"  Note: C collation sorts uppercase before lowercase (A < Z < a < z)")

    # --- Index support by type ---
    print()
    print("=" * 60)
    print("INDEX SUPPORT BY TYPE")
    print("=" * 60)
    cur.execute("""CREATE TABLE idx_types (id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
        n numeric(10,2), ip inet, net cidr, mac macaddr, mac8 macaddr8,
        j jsonb, js json, b bytea, iv interval, tz timetz);""")
    for col, expect in [("n", True), ("ip", True), ("net", True), ("mac", True), ("mac8", True),
                        ("j", False), ("js", False), ("b", False), ("iv", False), ("tz", False)]:
        try:
            cur.execute(f"CREATE INDEX ASYNC idx_types_{col} ON idx_types ({col});")
            ok, msg = True, "indexable"
        except Exception as e:
            conn.rollback()
            ok, msg = False, error_message(e)
        status = "✓ PASS" if ok == expect else "! UNEXPECTED"
        if ok != expect:
            supported_fail += 1
        print(f"  {status}  index on {col:<4} -> {msg[:70]}")

    # --- JSON operator support ---
    print()
    print("=" * 60)
    print("JSON OPERATOR SUPPORT")
    print("=" * 60)
    cur.execute("CREATE TABLE json_ops_test (id uuid DEFAULT gen_random_uuid() PRIMARY KEY, data jsonb);")
    cur.execute("""INSERT INTO json_ops_test (data) VALUES ('{"name": "alice", "prefs": {"theme": "dark"}}');""")
    cur.execute("SELECT data->>'name' AS name, data->'prefs'->>'theme' AS theme FROM json_ops_test;")
    row = cur.fetchone()
    print(f"  ->> operator:  name={row['name']}")
    print(f"  -> then ->>:   theme={row['theme']}")
    cur.execute("""SELECT data @> '{"name": "alice"}' AS contains FROM json_ops_test;""")
    print(f"  @> (jsonb):    {cur.fetchone()['contains']}")

    # --- Summary ---
    print()
    print("=" * 60)
    print("SUMMARY")
    print("=" * 60)
    print(f"  Supported column types:    {supported_pass} passed, {supported_fail} unexpected failures")
    print(f"  Runtime types (queries):   {runtime_pass} passed, {runtime_fail} unexpected failures")
    print(f"  Runtime types as columns:  {rt_col_pass} correctly rejected, {rt_col_fail} unexpectedly accepted")
    print(f"  Unsupported types:         {unsupported_pass} correctly rejected, {unsupported_fail} unexpectedly accepted")

    total_unexpected = supported_fail + runtime_fail + rt_col_fail + unsupported_fail
    if total_unexpected > 0:
        print(f"\n  ⚠️  {total_unexpected} CHANGE(S) DETECTED — review results above")
    else:
        print("\n  ✓ All types behaving as expected")

    print()
    drop_schema(cur, conn, "ch4_types")

    cur.close()
    conn.close()


if __name__ == "__main__":
    main()
