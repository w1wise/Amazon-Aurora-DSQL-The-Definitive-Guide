# Chapter 5: Schema Design Code Examples

Python scripts for testing all code examples in Chapter 5 against a live DSQL cluster.

## Prerequisites

```bash
pip install -r requirements.txt
```

You need AWS credentials configured (via `aws configure` or environment variables) with permissions to create and delete DSQL clusters (`dsql:CreateCluster`, `dsql:GetCluster`, `dsql:DeleteCluster`, `dsql:DbConnectAdmin`).

## Usage

Three-step workflow: create a cluster, run the tests, then explicitly delete the cluster when done.

### Step 1: Create a cluster

```bash
python create_cluster.py --region us-east-1
```

This creates a single-region cluster and polls until ACTIVE (usually a few seconds). Note the cluster ID printed at the end.

### Step 2: Run the tests

```bash
python ch05_schema_design.py --cluster-id <cluster-id> --region us-east-1
```

### Step 3: Delete the cluster

```bash
python delete_cluster.py --cluster-id <cluster-id> --region us-east-1
```

## Scripts

| Script | Description |
|--------|-------------|
| `create_cluster.py` | Create a single-region DSQL cluster for testing |
| `ch05_schema_design.py` | Run all Chapter 5 code examples (~77 tests) |
| `delete_cluster.py` | Delete the test cluster when done |

## Test Coverage

The test suite exercises the code examples from Chapter 5:

| Section | Tests |
|---------|-------|
| Primary Key Strategy | UUID PKs, identity columns (bigint + explicit `CACHE`), SERIAL/`uuidv7()` rejection, updating a PK value, composite and natural keys, the 8-column key limit |
| Index Design | `CREATE INDEX ASYNC`, `sys.jobs` (`INDEX_BUILD`), `CALL sys.wait_for_job`, `IF NOT EXISTS`, and `EXPLAIN` checks that covering, partial, expression, and jsonb-field indexes are actually used; GIN, jsonb-column, and non-immutable expression rejection |
| Referential Integrity | Native FKs via `NOT VALID` + `ALTER TABLE ASYNC VALIDATE`, app-level validation in one transaction, soft deletes with a partial index, orphan detection, bounded cascade delete |
| Schema Migrations | Idempotent DDL, `ADD COLUMN` + separate `SET DEFAULT`, inline-constraint/`SET NOT NULL`/`ALTER TYPE`/`TRUNCATE` rejection, a 3,500-row backfill that fails in one statement and succeeds in batches |
| Complete Schema | The full e-commerce schema from the chapter, constraint behavior (case-insensitive unique email, CHECK, FK RESTRICT and CASCADE), and the partial covering index on open orders |

## Reading the Output

```
✓ PASS       Feature works as expected (supported)
✓ REJECTED   Feature correctly blocked (unsupported)
✗ FAIL       Feature broke that previously worked — regression!
! ACCEPTED   Feature now works that was previously blocked — new capability!
```

A clean run shows:
```
✓ All Chapter 5 code examples behaving as expected
```

## Manual Cleanup

If the test script fails mid-run, connect manually and drop:

```sql
DROP SCHEMA IF EXISTS ch5_test CASCADE;
DROP SCHEMA IF EXISTS ch5_shop CASCADE;
```

Then delete the cluster:
```bash
python delete_cluster.py --cluster-id <cluster-id> --region us-east-1
```
