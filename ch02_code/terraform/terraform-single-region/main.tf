terraform {
  required_version = ">= 1.5"

  required_providers {
    aws = {
      source  = "hashicorp/aws"
      version = ">= 6.0"
    }
  }
}

provider "aws" {
  region = var.region
}

variable "region" {
  default = "us-east-1"
}

variable "cluster_name" {
  default = "dsql-book-terraform"
}

# Create a single-region DSQL cluster
resource "aws_dsql_cluster" "main" {
  deletion_protection_enabled = false

  tags = {
    Name        = var.cluster_name
    Environment = "dev"
    ManagedBy   = "terraform"
  }
}

output "cluster_id" {
  value = aws_dsql_cluster.main.identifier
}

output "cluster_arn" {
  value = aws_dsql_cluster.main.arn
}

# The Terraform resource doesn't export the endpoint, so build it from the identifier
output "cluster_endpoint" {
  value = "${aws_dsql_cluster.main.identifier}.dsql.${var.region}.on.aws"
}

output "connect_command" {
  value = "TOKEN=$(aws dsql generate-db-connect-admin-auth-token --hostname ${aws_dsql_cluster.main.identifier}.dsql.${var.region}.on.aws --region ${var.region} --expires-in 3600) && PGPASSWORD=$TOKEN PGSSLMODE=require psql --host=${aws_dsql_cluster.main.identifier}.dsql.${var.region}.on.aws --port=5432 --dbname=postgres --username=admin"
}
