# Chapter 4: PostgreSQL Compatibility Code

Python scripts for testing DSQL's PostgreSQL compatibility.

## Prerequisites

```bash
pip install -r requirements.txt
```

You need a DSQL cluster and AWS credentials configured (via `aws configure` or environment variables).

## Compatibility Test Suite

These scripts test DSQL against the PostgreSQL 16 feature set. Run them periodically to detect when new features are added. Each script prints the DSQL version at the top and flags any changes with `⚠️ CHANGES DETECTED`. Every rejected statement prints DSQL's error, so you can confirm it was rejected for the reason the test claims.

| Script | Tests | Description |
|--------|-------|-------------|
| `dsql_compat_data_types.py` | ~80 | All PG data types: supported columns (including `jsonb` and network addresses), runtime-only types (arrays), unsupported types, `numeric` precision (default `(18,6)`, max 1000), which types can be indexed, JSON operators, collation |
| `dsql_compat_foreign_keys.py` | ~30 | All FK variants (CASCADE, SET NULL/DEFAULT, RESTRICT, NO ACTION, MATCH, DEFERRABLE, composite, self-referencing), `NOT VALID` + `ALTER TABLE ASYNC ... VALIDATE`, enforcement, a cascade that exceeds the 3,000-row limit, and the OCC conflict between a parent delete and a child insert |
| `dsql_compat_ddl_dml.py` | ~210 | Full DDL/DML: CREATE/ALTER/DROP for all object types, every ALTER TABLE action, partial and expression indexes, identity columns and sequences, PL/pgSQL functions, procedures, and `DO` blocks, triggers, `CREATE STATISTICS`, `COPY` over STDIN/STDOUT, extensions, query features (CTEs, window functions, MERGE, etc.) |
| `dsql_compat_permissions.py` | ~90 | All GRANT/REVOKE: tables, sequences, functions, views, schemas, domains, roles, default privileges, `CREATE SCHEMA AUTHORIZATION`, introspection functions |
| `dsql_compat_transactions.py` | ~60 | Transaction control (`BEGIN`/`START TRANSACTION` options, aliases, `AND CHAIN`), isolation levels, savepoints, 2PC, locking clauses, advisory locks, and the 3,000-row limit |
| `dsql_compat_catalogs.py` | ~100 | System catalog access: pg_catalog views, information_schema, privilege functions, admin functions, size functions |

**Total: ~575 tests**

## Pattern Demos

| Script | Description |
|--------|-------------|
| `app_referential_integrity.py` | Application-level referential integrity. DSQL has native foreign keys; use this pattern when FK reads hurt a hot path or you want custom errors. |
| `outbox_pattern.py` | Transactional outbox pattern for events that have to leave the database, with workers that claim events using `SELECT ... FOR UPDATE` and retry OCC conflicts |

## Usage

All scripts take `--cluster-id` (required) and `--region` (defaults to us-east-1). If the cluster is `INACTIVE`, the first connection wakes it up; the helper retries for you.

```bash
# Run the full compatibility suite
python dsql_compat_data_types.py --cluster-id abc123xyz
python dsql_compat_foreign_keys.py --cluster-id abc123xyz
python dsql_compat_ddl_dml.py --cluster-id abc123xyz
python dsql_compat_permissions.py --cluster-id abc123xyz
python dsql_compat_transactions.py --cluster-id abc123xyz
python dsql_compat_catalogs.py --cluster-id abc123xyz

# Run the pattern demos
python app_referential_integrity.py --cluster-id abc123xyz
python outbox_pattern.py --cluster-id abc123xyz
```

## Reading the Output

Each compatibility script uses this format:

```
✓ PASS       Feature works as expected (supported)
✓ REJECTED   Feature correctly blocked (unsupported), followed by DSQL's error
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
DROP SCHEMA IF EXISTS ch4_auth_schema CASCADE;
DROP SCHEMA IF EXISTS ch4_nested CASCADE;
DROP SCHEMA IF EXISTS ch4_ref CASCADE;
DROP SCHEMA IF EXISTS ch4_outbox CASCADE;
DROP ROLE IF EXISTS ch4_test_role;
DROP ROLE IF EXISTS ch4_test_user;
DROP ROLE IF EXISTS ch4_group;
DROP ROLE IF EXISTS ch4_compat_reader;
DROP ROLE IF EXISTS ch4_grantee;
DROP ROLE IF EXISTS ch4_rolecreator;
DROP ROLE IF EXISTS ch4_schema_owner;
```
