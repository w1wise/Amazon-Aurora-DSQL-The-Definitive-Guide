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

This creates a single-region cluster and polls until ACTIVE (~30-60 seconds). Note the cluster ID printed at the end.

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
| `ch05_schema_design.py` | Run all Chapter 5 code examples (~45 tests) |
| `delete_cluster.py` | Delete the test cluster when done |

## Test Coverage

The test suite exercises all code examples from Chapter 5:

| Section | Tests |
|---------|-------|
| Primary Key Strategy | UUID PKs, composite keys, natural keys, sequential ID rejection |
| Index Design | CREATE INDEX ASYNC, INCLUDE, multi-column, monitoring, partial/expression rejection, workarounds |
| Referential Integrity | App-level validation, soft deletes, LEFT JOIN orphan detection, ON CONFLICT, cascade delete |
| Schema Migrations | Batch backfill, idempotent DDL, TRUNCATE rejection, index validity check |
| Migration Tooling | Flyway-style single-statement patterns |
| Complete Schema | Full e-commerce table + index creation and end-to-end DML |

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
DROP SCHEMA IF EXISTS ch5_ecom CASCADE;
```

Then delete the cluster:
```bash
python delete_cluster.py --cluster-id <cluster-id> --region us-east-1
```
