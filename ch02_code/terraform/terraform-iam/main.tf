terraform {
  required_version = ">= 1.5"

  required_providers {
    aws = {
      source  = "hashicorp/aws"
      version = ">= 5.0"
    }
  }
}

provider "aws" {
  region = var.region
}

variable "region" {
  default = "us-east-1"
}

variable "cluster_arn" {
  description = "ARN of the DSQL cluster to grant access to (get from: terraform -chdir=../terraform-single-region output -raw cluster_arn)"
  type        = string
}

# Application runtime role — can only generate connect tokens (DML via custom role)
resource "aws_iam_role" "app_runtime" {
  name = "dsql-book-app-runtime"

  assume_role_policy = jsonencode({
    Version = "2012-10-17"
    Statement = [{
      Action    = "sts:AssumeRole"
      Effect    = "Allow"
      Principal = { Service = "ecs-tasks.amazonaws.com" }
    }]
  })

  tags = { ManagedBy = "terraform" }
}

resource "aws_iam_role_policy" "app_dsql_connect" {
  name = "dsql-connect"
  role = aws_iam_role.app_runtime.id

  policy = jsonencode({
    Version = "2012-10-17"
    Statement = [{
      Effect   = "Allow"
      Action   = "dsql:DbConnect"
      Resource = var.cluster_arn
    }]
  })
}

# Migration/admin role — can generate admin tokens (DDL + DML)
resource "aws_iam_role" "migration" {
  name = "dsql-book-migration"

  assume_role_policy = jsonencode({
    Version = "2012-10-17"
    Statement = [{
      Action    = "sts:AssumeRole"
      Effect    = "Allow"
      Principal = { Service = "ecs-tasks.amazonaws.com" }
    }]
  })

  tags = { ManagedBy = "terraform" }
}

resource "aws_iam_role_policy" "migration_dsql_admin" {
  name = "dsql-admin"
  role = aws_iam_role.migration.id

  policy = jsonencode({
    Version = "2012-10-17"
    Statement = [{
      Effect   = "Allow"
      Action   = "dsql:DbConnectAdmin"
      Resource = var.cluster_arn
    }]
  })
}

output "app_runtime_role_arn" {
  value       = aws_iam_role.app_runtime.arn
  description = "Use this ARN with: AWS IAM GRANT app_role TO '<this ARN>'"
}

output "migration_role_arn" {
  value       = aws_iam_role.migration.arn
  description = "Use this for schema migrations only"
}
