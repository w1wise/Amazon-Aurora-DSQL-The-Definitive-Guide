# Chapter 10: Multi-Region Architecture Deep Dive

Python experiments that show how a multi-Region Aurora DSQL cluster behaves:
latency, consistency, conflicts, cost, and what happens when one Region's
endpoint stops accepting connections.

> **Cost:** these scripts create clusters in two or three Regions, and writes
> are billed for each extra peer. Delete every peer when you finish. A deleted
> peer still costs money until all of them are deleted.

## Prerequisites

```bash
pip install -r requirements.txt
```

You need AWS credentials with permission to create, peer, get, and delete DSQL
clusters (`dsql:CreateCluster`, `dsql:UpdateCluster`, `dsql:GetCluster`,
`dsql:DeleteCluster`, `dsql:PutMultiRegionProperties`,
`dsql:PutWitnessRegion`, `dsql:AddPeerCluster`), plus `dsql:DbConnectAdmin`.
Enable any opt-in Regions in your account first.

## Step 1: Create the clusters

```bash
# Two peers and a witness
python create_clusters.py --regions us-east-1 us-east-2 --witness us-west-2

# Or three peers and no witness
python create_clusters.py --three-region \
  --regions us-east-1 us-east-2 us-west-2
```

The script prints the `--cluster` arguments to use in the next steps.

## Step 2: Run the experiments

```bash
python ch10_examples.py \
  --cluster us-east-1=<cluster-1-id> \
  --cluster us-east-2=<cluster-2-id>
```

| Name | What it shows |
|------|---------------|
| `latency` | A baseline query, a primary key read, an `UPDATE`, and a `COMMIT` on each endpoint |
| `consistency` | Stale reads after committing in one Region and reading from another (expect zero) |
| `conflict` | Two Regions updating one row: no blocking, then `40001` for the second commit |
| `cost` | The DPU estimate for one `INSERT`. Add `--compare us-east-1=<single-region-id>` to compare with a single-Region cluster |

Use `--only <name>` to run one, and `--rounds` to change the sample size.

Latency includes the network between you and the endpoint. Run the script in
AWS CloudShell or on an EC2 instance in each peer Region, and only use the
numbers for that Region.

## Step 3: Test a Regional failure

`fis.yaml` creates an AWS FIS experiment that fails connections to one cluster,
and a role that can only affect that cluster. Use it on a test cluster. For
anything else, pass `StopAlarmArn`.

```bash
aws cloudformation deploy --region us-east-2 \
  --stack-name dsql-book-ch10-fis --template-file fis.yaml \
  --capabilities CAPABILITY_IAM \
  --parameter-overrides ClusterId=<cluster-2-id>

# Terminal 1: prefer us-east-2, fall back to us-east-1
python traffic_shift.py \
  --cluster us-east-2=<cluster-2-id> --cluster us-east-1=<cluster-1-id>

# Terminal 2: start the experiment
aws fis start-experiment --region us-east-2 \
  --experiment-template-id <ExperimentTemplateId from the stack outputs>
```

## Cleanup

```bash
aws cloudformation delete-stack --region us-east-2 \
  --stack-name dsql-book-ch10-fis
python delete_clusters.py \
  --cluster us-east-1=<cluster-1-id> --cluster us-east-2=<cluster-2-id>
```

List every peer. The script warns you if you miss one, and it won't delete a
cluster that has deletion protection turned on.
