# Chapter 6 — Isolation, Consistency, and Concurrency

Code for verifying DSQL's concurrency behavior against a live cluster.

## `test_set_serializable.py`

Verifies how DSQL responds to an isolation-level request. **Verified result:**
the level is fixed at Repeatable Read (snapshot isolation). `SERIALIZABLE` is
**rejected** by every mechanism (`SQLSTATE 0A000`). `SET TRANSACTION ISOLATION
LEVEL ...` is unsupported *even for* `REPEATABLE READ`
(`setting configuration parameter "TRANSACTION" not supported`). The only
accepted isolation-level statement is `SET SESSION CHARACTERISTICS AS
TRANSACTION ISOLATION LEVEL REPEATABLE READ`, which is a no-op.

It checks this two ways:

1. **Request probe** — on a fresh connection per probe, tries to set the level
   through all three standard mechanisms (`default_transaction_isolation`,
   `SET SESSION CHARACTERISTICS`, and `SET TRANSACTION ISOLATION LEVEL`), for
   both `SERIALIZABLE` and `REPEATABLE READ`, recording for each whether DSQL
   errors (with SQLSTATE + message) or accepts it and what
   `SHOW transaction_isolation` reports.
2. **Write-skew demonstration** — since the level can't be changed, Repeatable
   Read is the only level. Two transactions read the same aggregate and write
   *different* rows; both commit, showing the write-skew anomaly the database
   cannot prevent for you.

## `test_snapshot_timing.py`

Verifies **when** DSQL establishes a transaction's snapshot (`tau_start`): at
`BEGIN`, or at the first statement that reads or writes? **Verified result:**
DSQL takes the snapshot at **`BEGIN`** — the *opposite* of PostgreSQL Repeatable
Read, which defers it to the first statement. A row another session commits
after your `BEGIN` is invisible even if your first `SELECT` runs later.

The probe is a discriminating experiment across two sessions:

1. Session A issues `BEGIN` and reads nothing.
2. Session B commits a row *after* A's `BEGIN` but *before* A's first read.
3. Session A's first `SELECT` — it **misses** that row, showing the snapshot was
   taken at `BEGIN` (if it *saw* the row, the snapshot would be at the first
   statement, PostgreSQL-style).
4. Session B commits another row *after* A's first read; A must **not** see it
   either, confirming the snapshot is frozen for the rest of the transaction.

Use `--gap-seconds` (default 2) to widen the pause between A's `BEGIN` and its
first read.

### Prerequisites

- Python 3.12+
- `pip install -r requirements.txt`
- AWS credentials with Aurora DSQL permissions (`aws sts get-caller-identity`)

### Usage

```bash
pip install -r requirements.txt

# Full lifecycle: create a cluster, verify, then delete it
python test_set_serializable.py --region us-east-1
python test_snapshot_timing.py --region us-east-1

# Reuse an existing cluster and leave it running afterward
python test_set_serializable.py --cluster-id <cluster-id> --keep
python test_snapshot_timing.py --cluster-id <cluster-id> --keep
```

Each script creates a real DSQL cluster by default and deletes it when finished.
Use `--cluster-id` to point at an existing cluster (it is never deleted unless
the script created it), and `--keep` to skip deletion of a cluster it created.

> **Cost note:** These provision a real DSQL cluster. It is deleted
> automatically unless you pass `--cluster-id` or `--keep`.
