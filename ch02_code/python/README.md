# Chapter 2: Creating and Configuring DSQL Clusters — Code Samples

Working Python scripts for every code sample in Chapter 2. Run them in order to follow along with the chapter.

## Setup

```bash
pip install -r requirements.txt
```

Ensure your AWS credentials are valid (`aws sts get-caller-identity`).

## Scripts (run in order)

| # | Script | What it does |
|---|---|---|
| 1 | `create_single_region_cluster.py` | Creates a single-region cluster, polls until ACTIVE |
| 2 | `connect_admin.py` | Generates admin token, connects with psycopg2, runs test SQL |
| 3 | `connect_with_connector.py` | Connects using the official aurora-dsql-python-connector |
| 4 | `setup_custom_role.py` | Creates schema, role, grants permissions, maps IAM identity |
| 5 | `connect_custom_role.py` | Connects as the custom role (not admin) |
| 6 | `create_multi_region_cluster.py` | Creates two clusters, peers them, polls until ACTIVE |
| 7 | `create_three_region_cluster.py` | Creates a cluster in each of three Regions (no witness), peers them, polls until ACTIVE |
| 8 | `verify_multi_region.py` | Writes to cluster 1, reads from cluster 2 (works with any two peers) |
| 9 | `cleanup.py` | Deletes all clusters created by these scripts |

## Common arguments

Most scripts accept `--region` (default: `us-east-1`) and `--cluster-id` where needed.

Run any script with `--help` for usage details.
