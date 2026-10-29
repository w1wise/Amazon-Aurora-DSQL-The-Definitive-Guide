# Chapter 7: Optimistic Concurrency Control in Practice

Python versions of the Chapter 7 examples, run against a live DSQL cluster.

## Setup

```bash
pip install -r requirements.txt
```

You need AWS credentials (`aws sts get-caller-identity`) and an existing cluster.

## Scripts

| Script | What it does |
|---|---|
| `retry.py` | The chapter's `run_in_transaction` wrapper: retries `40001` (OC000/OC001) and `XX000` (server unavailable) with exponential backoff and full jitter |
| `ch07_examples.py` | Runs every example: a deterministic write-write conflict, disjoint write sets, hot-row contention with and without retries, a `SELECT ... FOR UPDATE` seat reservation, idempotency keys, and a sharded counter |

## Usage

```bash
python ch07_examples.py --cluster-id <cluster-id> --region us-east-1
```

The script creates a `ch7_demo` schema, runs the examples, and drops the schema when it's done. Sample output:

```
3. Hot row: 8 threads x 10 decrements of one row
  ✓ PASS  without retries, some commits fail               12 ok, 68 failed
  ✓ PASS  with run_in_transaction, all 80 commit           80 ok, 164 retries, quantity=920
...
6. Sharded counter (16 shards)
  ✓ PASS  80 increments counted                            total=80, retries=18 (hot row needed 164)
```

Retry counts vary from run to run; the shape doesn't.
