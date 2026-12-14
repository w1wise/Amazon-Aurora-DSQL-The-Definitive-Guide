# Chapter 9: Querying and Performance

Python experiments for every example in Chapter 9. The scripts load a small
orders schema, run each query with `EXPLAIN ANALYZE VERBOSE`, and save the
full plan, execution time, and statement DPU estimate so you can compare them.

## Prerequisites

```bash
pip install -r requirements.txt
```

You need boto3 1.44.15 or later to turn on statement statistics. You also
need AWS credentials with `dsql:CreateCluster`, `dsql:GetCluster`,
`dsql:DeleteCluster`, and `dsql:DbConnectAdmin`.

## Usage

### Step 1: Create a cluster

```bash
python create_cluster.py --region us-east-1 --statement-statistics
```

`--statement-statistics` turns on the `STATEMENT_STATISTICS` metric group so
you can find the experiments in CloudWatch Database Insights. It adds
CloudWatch metric and log charges. Leave it off if you only want the plans.

### Step 2: Run the experiments

```bash
python ch09_examples.py --cluster-id <cluster-id> --region us-east-1
```

The first run loads 2,000 customers and 200,000 orders in 2,500-row batches,
which keeps each transaction under the 3,000-row limit. To rerun one
experiment against the data you already loaded:

```bash
python ch09_examples.py --cluster-id <cluster-id> --skip-load --only pagination
```

### Step 3: Delete the cluster

```bash
python delete_cluster.py --cluster-id <cluster-id> --region us-east-1
```

The script won't delete a cluster that has deletion protection turned on.

## Experiments

| Name | What it shows |
|------|---------------|
| `indexes` | The same order-history query with no index, a single-column index, a covering index without the primary key, and a covering index with it |
| `filters` | Index conditions, storage filters, and query processor filters, plus `SELECT *` against an explicit column list |
| `like` | A prefix `LIKE` becoming an index range, against a leading wildcard |
| `pagination` | `OFFSET` against keyset pagination at depths of 0, 1,000, 10,000, and 50,000 rows, plus two keyset forms that DSQL can't turn into an index range |
| `joins` | A batched nested-loop join with `dsql.enable_batched_nestloop` on and off |
| `round_trips` | 51 N+1 queries against one `= ANY()` query, timed from the client |
| `aggregates` | `count(*)` on the whole table against a count for one customer |
| `estimates` | Estimated and actual rows for a selective and a non-selective status |
| `types` | A `bigint` column compared to an `integer` literal and to a `bigint` literal |
| `plpgsql` | Three statements and a commit from the client against one `CALL` to a PL/pgSQL procedure |

Each experiment writes its plans to `results/<number>_<name>.txt`. The
summary line shows the median of three runs.

Client-side timings (`round_trips` and `plpgsql`) depend on the network
latency between your machine and the cluster. Run them from an EC2 instance
in the cluster's Region to see production-like numbers.

## Cleanup

`ch09_examples.py` creates everything in the `ch9` schema. To remove the data
and keep the cluster, run `DROP SCHEMA ch9 CASCADE;`.
