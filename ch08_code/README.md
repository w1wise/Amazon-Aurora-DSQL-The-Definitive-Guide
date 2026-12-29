# Chapter 8: Connection Management and Pooling

Runnable versions of the Chapter 8 examples: connection pools, a Lambda handler, a retry wrapper that covers OCC conflicts and dropped connections, a connection storm simulator, and a pool sizing calculator.

| Folder | Contents |
|--------|----------|
| [`python/`](python/) | All the Python examples, plus the create/setup/delete cluster scripts |
| [`node/`](node/) | `AuroraDSQLPool` with the Chapter 7 retry wrapper (TypeScript) |
| [`java/`](java/) | HikariCP with the Aurora DSQL Connector for JDBC |

## Prerequisites

- AWS credentials with `dsql:CreateCluster`, `dsql:GetCluster`, `dsql:DeleteCluster`, and `dsql:DbConnectAdmin` (plus `dsql:DbConnect` if you connect as `app_role`)
- Python 3.10+ for the Python examples
- Node.js 20+ for the Node example
- JDK 17+ and Maven for the Java example

> **Note on costs:** these examples create a real DSQL cluster. Delete it when you're done (Step 5).

## Step 1: Create a cluster and the schema

```bash
cd python
pip install -r requirements.txt

python create_cluster.py --region us-east-1
python setup_schema.py --cluster-id <cluster-id> --region us-east-1
```

`setup_schema.py` creates the `myapp` schema, a seeded `myapp.items` table, and a `myapp.counters` table for the retry demo.

Every example defaults to connecting as `admin` so you can run them right away. To follow the chapter's advice and use the least-privilege `app_role` from Chapter 2, map it to an IAM role you can assume, then pass `--user app_role`:

```bash
python setup_schema.py --cluster-id <cluster-id> --region us-east-1 \
    --app-role-arn arn:aws:iam::123456789012:role/my-app-task-role
```

## Step 2: Try the Python examples

| Script | Chapter section | What it shows |
|--------|-----------------|---------------|
| `sizing.py` | Sizing Your Pool | Little's Law, the fleet check, and cold-start math. No AWS access needed. |
| `pool_example.py` | A Pool in Python | `psycopg_pool` with the DSQL connector. Prints pool stats after a burst of concurrent reads. |
| `retry_example.py` | Handling Connection Errors | `run_with_retries` against one hot row. Shows retries climbing and proves no updates were lost. |
| `lambda_handler.py` | Connecting from AWS Lambda | Module-scope connection, age tracking, and connect backoff. Runs locally too. |
| `connection_storm.py` | Avoiding Connection Storms | Opens connections as fast as it can and counts `53400 rate exceeded` rejections. |

```bash
python sizing.py
python sizing.py --tps 2000 --txn-ms 15 --instances 120 --min-size 10

python pool_example.py  --cluster-id <cluster-id> --region us-east-1
python retry_example.py --cluster-id <cluster-id> --region us-east-1 --workers 8

DSQL_ENDPOINT=<cluster-id>.dsql.us-east-1.on.aws DSQL_USER=admin python lambda_handler.py
```

To deploy `lambda_handler.py` as a real function, package it with the dependencies in `requirements.txt`, set `DSQL_ENDPOINT` in the function's environment, set the handler to `lambda_handler.handler`, and map the function's execution role to `app_role` with `AWS IAM GRANT`.

### The connection storm

`connection_storm.py` deliberately spends the cluster's connection rate budget. Run it only against a test cluster that nothing else is using, and wait a minute between runs so the 1,000-connection burst bucket refills.

```bash
# Every client tries once. Watch how many give up.
python connection_storm.py --cluster-id <cluster-id> --region us-east-1 --mode naive

# Wait a minute, then retry with exponential backoff and jitter. Nobody gives up.
python connection_storm.py --cluster-id <cluster-id> --region us-east-1 --mode backoff
```

The default of 2,000 connections is well past the burst bucket. If your machine can't open connections fast enough to outrun the 100 per second refill, you'll see few or no rejections; raise `--workers`.

Each open connection uses a file descriptor, and many shells allow only 256 per process. The script raises that limit for itself. If it can't, it tells you to run `ulimit -n` with a higher number or to use a smaller `--connections` value.

## Step 3: Try the Node example

```bash
cd node
npm install
DSQL_ENDPOINT=<cluster-id>.dsql.us-east-1.on.aws DSQL_USER=admin npm run pool
```

## Step 4: Try the Java example

```bash
cd java
DSQL_ENDPOINT=<cluster-id>.dsql.us-east-1.on.aws DSQL_USER=admin mvn -q compile exec:java
```

## Step 5: Delete the cluster

```bash
cd python
python delete_cluster.py --cluster-id <cluster-id> --region us-east-1
```

## A note on psycopg and savepoints

The Python examples open every connection with `autocommit=True`. In psycopg's default mode, a `conn.transaction()` block opened while a transaction is already in progress becomes a `SAVEPOINT`. DSQL has supported savepoints since December 2026 (Chapter 4), but a savepoint doesn't commit anything when the block ends, so your work stays uncommitted until the outer transaction does. With autocommit on, the outermost `conn.transaction()` block issues a real `BEGIN` and `COMMIT`, which is what the retry wrapper needs.
