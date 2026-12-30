<div align="center">

<img src="images/Book%20Cover.png" alt="Amazon Aurora DSQL: The Definitive Guide — book cover" width="320">

# Amazon Aurora DSQL: The Definitive Guide

### Companion Code Examples

By **Wendy L. Wise** (O'Reilly Media)

</div>

---

This repository contains the companion code for *Amazon Aurora DSQL: The Definitive Guide*. Every runnable example from the book lives here — Python scripts, Terraform configurations, and CloudFormation templates — organized by chapter so you can follow along as you read.

Aurora DSQL is AWS's serverless, distributed SQL database with active-active multi-region capabilities and PostgreSQL compatibility. These examples walk through provisioning clusters, connecting securely, exploring PostgreSQL compatibility, and designing schemas that work well on DSQL.

## What's Inside

| Folder | Chapter | Contents |
|--------|---------|----------|
| [`ch02_code/`](ch02_code/) | **Ch. 2 — Creating and Configuring DSQL Clusters** | Cluster provisioning and connection examples in three flavors: [Python](ch02_code/python/), [Terraform](ch02_code/terraform/), and [CloudFormation](ch02_code/cloudformation/). Covers single-region, multi-region (two Regions plus a witness, or three Regions), custom IAM roles, and PrivateLink. |
| [`ch04_code/`](ch04_code/) | **Ch. 4 — PostgreSQL Compatibility** | A ~575-test [Python suite](ch04_code/python/) that probes DSQL against the PostgreSQL 16 feature set (data types, foreign keys, DDL/DML, extensions, permissions, transactions, catalogs), plus the application-level referential integrity and transactional outbox patterns. |
| [`ch05_code/`](ch05_code/) | **Ch. 5 — Schema Design** | [Python examples](ch05_code/python/) for schema design on DSQL, with a simple create-cluster → run-tests → delete-cluster workflow. |
| [`ch06_code/`](ch06_code/) | **Ch. 6 — Isolation, Consistency, and Concurrency** | [Python probes](ch06_code/python/) that verify DSQL's fixed isolation level (every `SERIALIZABLE` request is rejected), demonstrate write skew, and show the snapshot is taken at `BEGIN`. |
| [`ch07_code/`](ch07_code/) | **Ch. 7 — Optimistic Concurrency Control in Practice** | The [retry wrapper and examples](ch07_code/python/): a forced OCC conflict, hot-row contention with and without retries, `SELECT ... FOR UPDATE`, idempotency keys, and a sharded counter. |
| [`ch08_code/`](ch08_code/) | **Ch. 8 — Connection Management and Pooling** | Connection pools in [Python](ch08_code/python/), [Node.js](ch08_code/node/), and [Java](ch08_code/java/), plus a Lambda handler, a retry wrapper for OCC conflicts and dropped connections, a connection storm simulator, and a pool sizing calculator. |
| [`ch09_code/`](ch09_code/) | **Ch. 9 — Querying and Performance** | [Python experiments](ch09_code/python/) that load a 200,000-row orders table and capture `EXPLAIN ANALYZE VERBOSE` plans and DPU estimates for index designs, filter levels, `LIKE`, OFFSET vs keyset pagination, batched joins, N+1 queries, row estimates, and PL/pgSQL, plus a cluster script that turns on statement statistics. |
| [`ch10_code/`](ch10_code/) | **Ch. 10 — Multi-Region Architecture Deep Dive** | [Python experiments](ch10_code/python/) for a multi-Region cluster: read and commit latency from each Region, cross-Region consistency, a write conflict between Regions, and the DPU cost of replicated writes, plus an AWS FIS experiment and a traffic shift demo for testing a Regional failure. |
| [`ch13_code/`](ch13_code/) | **Ch. 13 — Securing DSQL in Production** | [SQL](ch13_code/sql/) for least-privilege roles, an append-only ledger, and a tenant view, a [permission test](ch13_code/python/), and Athena queries over audit logs. |
| [`ch14_code/`](ch14_code/) | **Ch. 14 — Observability and Monitoring** | [CloudFormation templates](ch14_code/cloudformation/) for a dashboard and alarms, a retry wrapper that reports metrics, and a [script](ch14_code/python/) that causes conflicts, scans, and open transactions so you can see them on the dashboard. A [guard script](ch14_code/python/spend_guard.py) stops a load test at a spending limit. |

Each chapter folder has its own README with detailed, step-by-step instructions.

## Prerequisites

- An AWS account with permissions for Aurora DSQL
- Valid AWS credentials — verify with `aws sts get-caller-identity`
- **Python** examples: Python 3.12+ and `pip install -r requirements.txt` (per folder)
- **Terraform** examples: Terraform CLI (`brew install terraform`)
- **CloudFormation** examples: AWS CLI v2

## Getting Started

```bash
git clone https://github.com/w1wise/Amazon-Aurora-DSQL-The-Definitive-Guide.git
cd Amazon-Aurora-DSQL-The-Definitive-Guide

# Example: run the Chapter 2 Python samples
cd ch02_code/python
pip install -r requirements.txt
python create_single_region_cluster.py --help
```

Then follow the README in whichever chapter folder you're working through.

> **Note on costs:** Several examples create real AWS resources (DSQL clusters, VPCs, endpoints). Remember to clean up when you're done — each chapter includes cleanup scripts or `terraform destroy` instructions.
