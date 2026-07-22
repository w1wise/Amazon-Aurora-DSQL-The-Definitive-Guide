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
| [`ch02_code/`](ch02_code/) | **Ch. 2 — Creating and Configuring DSQL Clusters** | Cluster provisioning and connection examples in three flavors: [Python](ch02_code/python/), [Terraform](ch02_code/terraform/), and [CloudFormation](ch02_code/cloudformation/). Covers single-region, multi-region, custom IAM roles, and PrivateLink. |
| [`ch04_code/`](ch04_code/) | **Ch. 4 — PostgreSQL Compatibility** | A ~460-test [Python suite](ch04_code/python/) that probes DSQL against the full PostgreSQL 16 feature set (data types, foreign keys, DDL/DML, permissions, transactions, catalogs), plus workarounds like application-level referential integrity and the transactional outbox pattern. |
| [`ch05_code/`](ch05_code/) | **Ch. 5 — Schema Design** | [Python examples](ch05_code/python/) for schema design on DSQL, with a simple create-cluster → run-tests → delete-cluster workflow. |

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
