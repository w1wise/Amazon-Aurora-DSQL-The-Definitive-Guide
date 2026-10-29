# Chapter 2: Creating and Configuring DSQL Clusters — Terraform Examples

Infrastructure as Code examples for every IaC sample in Chapter 2. Each directory is a self-contained Terraform project.

## Prerequisites

```bash
brew tap hashicorp/tap
brew install terraform
```

Ensure your AWS credentials are valid (`aws sts get-caller-identity`).

## Projects (run independently)

| # | Directory | What it creates | Cleanup |
|---|---|---|---|
| 1 | `terraform/` | Single-region DSQL cluster | `terraform destroy` |
| 2 | `terraform-multi-region/` | Two linked clusters + witness region | `terraform destroy` |
| 3 | `terraform-iam/` | App runtime + migration IAM roles | `terraform destroy` |
| 4 | `terraform-privatelink/` | VPC + DSQL cluster + VPC endpoint | `terraform destroy` |

## How to run any Terraform project

```bash
cd <directory>
terraform init      # One-time: downloads the AWS provider
terraform plan      # Preview what will be created (dry run)
terraform apply     # Create resources (type "yes" to confirm)
terraform destroy   # Delete everything (type "yes" to confirm)
```

## 1. Single-Region Cluster

```bash
cd terraform
terraform init && terraform apply
```

Outputs the cluster ID, endpoint, and a ready-to-paste `psql` connect command.

## 2. Multi-Region Cluster

```bash
cd terraform-multi-region
terraform init && terraform apply
```

Creates two clusters (us-east-1 + us-east-2), a witness in us-west-2, and peers them with two `aws_dsql_cluster_peering` resources (AWS provider 6.x), so one `terraform apply` does everything. Outputs both endpoints and a `verify_multi_region.py` command.

## 3. IAM Roles (Least Privilege)

> **Note:** This example creates IAM roles, which requires `iam:CreateRole` and `iam:PutRolePolicy` permissions. A DSQL-only role (like `DSQL_Admin`) won't have these. You'll need a role with IAM permissions, or treat this example as a reference for what to include in your real infrastructure.

Requires a cluster ARN. Run the single-region project first, then:

```bash
cd terraform-iam
terraform init
terraform apply -var="cluster_arn=$(terraform -chdir=../terraform-single-region output -raw cluster_arn)"
```

Creates two IAM roles:
- `dsql-book-app-runtime` — `dsql:DbConnect` only (for application runtime)
- `dsql-book-migration` — `dsql:DbConnectAdmin` only (for schema migrations)

## 4. PrivateLink (VPC Endpoint)

```bash
cd terraform-privatelink
terraform init && terraform apply
```

Creates a VPC, private subnets, a DSQL cluster, a VPC interface endpoint for connections, and a resource-based policy (`aws_dsql_cluster_policy`, AWS provider 6.61+) that denies connections from outside the VPC. Applications in the VPC connect to the `privatelink_endpoint` output, which has the form `<cluster-id>.<service-identifier>.<region>.on.aws`, not the public endpoint. After you apply it, you can't connect from outside the VPC.


```bash
aws cloudformation deploy \
  --template-file cloudformation/single-region.yaml \
  --stack-name dsql-book-ch2 \
  --region us-east-1

# View outputs
aws cloudformation describe-stacks --stack-name dsql-book-ch2 \
  --query 'Stacks[0].Outputs' --output table --region us-east-1

# Cleanup
aws cloudformation delete-stack --stack-name dsql-book-ch2 --region us-east-1
```

## Cleanup

Always destroy resources when done to avoid charges:

```bash
# Run in each directory you applied
terraform destroy
```

DSQL charges for storage as long as data exists. There are no idle compute charges.
