# Chapter 4: PostgreSQL Compatibility Code

Python scripts for testing DSQL's PostgreSQL compatibility.

## Prerequisites

```bash
pip install -r requirements.txt
```

You need a DSQL cluster and AWS credentials configured (via `aws configure` or environment variables).

## Compatibility Test Suite

These scripts comprehensively test DSQL against the full PostgreSQL 16 feature set. Run them periodically to detect when new features are added. Each script prints the DSQL version at the top and flags any changes with `⚠️ CHANGES DETECTED`.

| Script | Tests | Description |
|--------|-------|-------------|
| `dsql_compat_data_types.py` | ~71 | All PG data types: supported columns, runtime-only types, unsupported types, numeric precision, JSON operators, collation |
| `dsql_compat_foreign_keys.py` | ~25 | All FK variants: CASCADE, SET NULL/DEFAULT, RESTRICT, NO ACTION, MATCH, DEFERRABLE, NOT VALID, composite, self-referencing |
| `dsql_compat_ddl_dml.py` | ~144 | Full DDL/DML: CREATE/ALTER/DROP for all object types, all ALTER TABLE actions, query features (CTEs, window functions, MERGE, etc.) |
| `dsql_compat_permissions.py` | ~83 | All GRANT/REVOKE: tables, sequences, functions, views, schemas, domains, roles, default privileges, introspection functions |
| `dsql_compat_transactions.py` | ~44 | All transaction features: isolation levels, savepoints, 2PC, lock modes, FOR UPDATE variants, advisory locks, batch sizes |
| `dsql_compat_catalogs.py` | ~95 | System catalog access: pg_catalog views, information_schema, privilege functions, admin functions, size functions |

**Total: ~460 tests**

## Other Scripts

| Script | Description |
|--------|-------------|
| `explore_catalog.py` | Lab Step 1: Explore system catalogs, test system column access |
| `referential_integrity.py` | Workaround: Application-level referential integrity without foreign keys |
| `outbox_pattern.py` | Workaround: Transactional outbox pattern (trigger replacement) |

## Usage

All scripts take `--cluster-id` (required) and `--region` (defaults to us-east-1):

```bash
# Run the full compatibility suite
python dsql_compat_data_types.py --cluster-id abc123xyz
python dsql_compat_foreign_keys.py --cluster-id abc123xyz
python dsql_compat_ddl_dml.py --cluster-id abc123xyz
python dsql_compat_permissions.py --cluster-id abc123xyz
python dsql_compat_transactions.py --cluster-id abc123xyz
python dsql_compat_catalogs.py --cluster-id abc123xyz

# Run the workaround demos
python referential_integrity.py --cluster-id abc123xyz
python outbox_pattern.py --cluster-id abc123xyz
```

## Reading the Output

Each compatibility script uses this format:

```
✓ PASS       Feature works as expected (supported)
✓ REJECTED   Feature correctly blocked (unsupported)
✗ FAIL       Feature broke that previously worked — regression!
! ACCEPTED   Feature now works that was previously blocked — new capability!
```

The summary at the bottom reports total unexpected results. A clean run shows:
```
✓ All features behaving as expected
```

## Cleanup

All scripts clean up after themselves (drop schemas they create). If a script fails mid-run, connect manually and drop any `ch4_*` schemas and roles:

```sql
DROP SCHEMA IF EXISTS ch4_types CASCADE;
DROP SCHEMA IF EXISTS ch4_fk_test CASCADE;
DROP SCHEMA IF EXISTS ch4_compat CASCADE;
DROP SCHEMA IF EXISTS ch4_perms CASCADE;
DROP SCHEMA IF EXISTS ch4_txn CASCADE;
DROP SCHEMA IF EXISTS ch4_cat CASCADE;
DROP SCHEMA IF EXISTS ch4_lab CASCADE;
DROP SCHEMA IF EXISTS ch4_ref CASCADE;
DROP SCHEMA IF EXISTS ch4_outbox CASCADE;
DROP ROLE IF EXISTS ch4_test_role;
DROP ROLE IF EXISTS ch4_test_user;
DROP ROLE IF EXISTS ch4_group;
DROP ROLE IF EXISTS ch4_compat_reader;
```
