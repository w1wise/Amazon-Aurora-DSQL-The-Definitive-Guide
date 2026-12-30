# Chapter 2: CloudFormation Examples

## Prerequisites

- AWS CLI v2 installed and configured
- Valid AWS credentials (`aws sts get-caller-identity`)

## Templates

| Template | What it creates |
|---|---|
| `single-region.yaml` | Single-region DSQL cluster |
| `multi-region.yaml` | Multi-region cluster (deploy once per region, then peer) |
| `three-region.yaml` | Three-Region cluster with no witness (deploy once per Region, then peer) |
| `iam-roles.yaml` | App runtime + migration IAM roles |
| `privatelink.yaml` | VPC + DSQL cluster + VPC endpoint + a resource-based policy that blocks connections from outside the VPC |

## 1. Single-Region Cluster

```bash
aws cloudformation deploy \
  --template-file single-region.yaml \
  --stack-name dsql-book-single \
  --region us-east-1
```

## 2. Multi-Region Cluster

Multi-region requires deploying the same template in two regions, then updating both with each other's ARN:

```bash
# Step 1: Deploy in first region (no peer yet)
aws cloudformation deploy \
  --template-file multi-region.yaml \
  --stack-name dsql-book-mr \
  --region us-east-1

# Step 2: Get the ARN from first region
ARN1=$(aws cloudformation describe-stacks --stack-name dsql-book-mr --region us-east-1 \
  --query 'Stacks[0].Outputs[?OutputKey==`ClusterArn`].OutputValue' --output text)

# Step 3: Deploy in second region with first region's ARN
aws cloudformation deploy \
  --template-file multi-region.yaml \
  --stack-name dsql-book-mr \
  --parameter-overrides PeerClusterArn=$ARN1 \
  --region us-east-2

# Step 4: Get the ARN from second region
ARN2=$(aws cloudformation describe-stacks --stack-name dsql-book-mr --region us-east-2 \
  --query 'Stacks[0].Outputs[?OutputKey==`ClusterArn`].OutputValue' --output text)

# Step 5: Update first region with second region's ARN
aws cloudformation deploy \
  --template-file multi-region.yaml \
  --stack-name dsql-book-mr \
  --parameter-overrides PeerClusterArn=$ARN2 \
  --region us-east-1
```

This is why the chapter notes that multi-region in CloudFormation takes two passes, while Terraform's `aws_dsql_cluster_peering` resource does it in one apply. Note that the ARN attribute on `AWS::DSQL::Cluster` is `ResourceArn`, not `Arn`.

### Three Regions, no witness

A three-Region cluster also takes two passes. The first creates a cluster in each Region with `MultiRegionEnabled: true`. The second gives every cluster the same list of all three ARNs, including its own:

```bash
# Pass 1: create a cluster in each Region
for region in us-east-1 us-east-2 us-west-2; do
  aws cloudformation deploy --template-file three-region.yaml \
    --stack-name dsql-book-3r --region $region
done

# Collect the three ARNs into a comma-separated list
arn() {
  aws cloudformation describe-stacks --stack-name dsql-book-3r --region $1 \
    --query 'Stacks[0].Outputs[?OutputKey==`ClusterArn`].OutputValue' --output text
}
ARNS="$(arn us-east-1),$(arn us-east-2),$(arn us-west-2)"

# Pass 2: peer them
for region in us-east-1 us-east-2 us-west-2; do
  aws cloudformation deploy --template-file three-region.yaml \
    --stack-name dsql-book-3r --region $region \
    --parameter-overrides "ClusterArns=$ARNS"
done

# The stacks finish before the clusters do, so wait until all three are ACTIVE
for region in us-east-1 us-east-2 us-west-2; do
  id=$(arn $region)
  aws dsql wait cluster-active --region $region --identifier "${id##*/}"
done
```

A cluster you never peer stays in `PENDING_SETUP` and counts against your multi-Region quota until you delete it.

## 3. IAM Roles

> **Note:** This template creates IAM roles, which requires `iam:CreateRole` permissions. Use `--capabilities CAPABILITY_NAMED_IAM` as shown below. If your current role doesn't have IAM permissions, treat this as a reference example.

```bash
# Get the cluster ARN first
CLUSTER_ARN=$(aws cloudformation describe-stacks --stack-name dsql-book-single --region us-east-1 \
  --query 'Stacks[0].Outputs[?OutputKey==`ClusterArn`].OutputValue' --output text)

aws cloudformation deploy \
  --template-file iam-roles.yaml \
  --stack-name dsql-book-iam \
  --parameter-overrides ClusterArn=$CLUSTER_ARN \
  --capabilities CAPABILITY_NAMED_IAM \
  --region us-east-1
```

## 4. PrivateLink

```bash
aws cloudformation deploy \
  --template-file privatelink.yaml \
  --stack-name dsql-book-privatelink \
  --region us-east-1
```

Inside the VPC, connect to the `PrivateLinkEndpoint` output (`<cluster-id>.<service-identifier>.<region>.on.aws`) and generate the auth token for that hostname. The stack's `PolicyDocument` denies connections that don't come through the VPC, so you can't connect from outside it.

## View Outputs (any stack)

```bash
aws cloudformation describe-stacks \
  --stack-name STACK_NAME \
  --query 'Stacks[0].Outputs' \
  --output table \
  --region us-east-1
```

## Cleanup

```bash
# Delete in reverse order of dependencies
aws cloudformation delete-stack --stack-name dsql-book-privatelink --region us-east-1
aws cloudformation delete-stack --stack-name dsql-book-iam --region us-east-1
for region in us-east-1 us-east-2 us-west-2; do
  aws cloudformation delete-stack --stack-name dsql-book-3r --region $region
done
aws cloudformation delete-stack --stack-name dsql-book-mr --region us-east-2
aws cloudformation delete-stack --stack-name dsql-book-mr --region us-east-1
aws cloudformation delete-stack --stack-name dsql-book-single --region us-east-1
```
