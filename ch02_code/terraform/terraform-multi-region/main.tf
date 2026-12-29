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
  alias  = "region1"
  region = var.region_1
}

provider "aws" {
  alias  = "region2"
  region = var.region_2
}

variable "region_1" {
  default = "us-east-1"
}

variable "region_2" {
  default = "us-east-2"
}

variable "witness_region" {
  default = "us-west-2"
}

# Create both clusters with the same witness Region. Each one waits in
# PENDING_SETUP until it's peered.
resource "aws_dsql_cluster" "cluster_1" {
  provider = aws.region1

  deletion_protection_enabled = false

  multi_region_properties {
    witness_region = var.witness_region
  }

  tags = {
    Name        = "dsql-book-cluster-1"
    Environment = "dev"
    ManagedBy   = "terraform"
  }
}

resource "aws_dsql_cluster" "cluster_2" {
  provider = aws.region2

  deletion_protection_enabled = false

  multi_region_properties {
    witness_region = var.witness_region
  }

  tags = {
    Name        = "dsql-book-cluster-2"
    Environment = "dev"
    ManagedBy   = "terraform"
  }
}

# Peer them. Peering is bidirectional, so each cluster gets its own peering
# resource that points at the other. Because the peering lives in separate
# resources, there's no dependency cycle between the two clusters.
resource "aws_dsql_cluster_peering" "cluster_1" {
  provider = aws.region1

  identifier     = aws_dsql_cluster.cluster_1.identifier
  clusters       = [aws_dsql_cluster.cluster_2.arn]
  witness_region = var.witness_region
}

resource "aws_dsql_cluster_peering" "cluster_2" {
  provider = aws.region2

  identifier     = aws_dsql_cluster.cluster_2.identifier
  clusters       = [aws_dsql_cluster.cluster_1.arn]
  witness_region = var.witness_region
}

output "cluster_1_id" {
  value = aws_dsql_cluster.cluster_1.identifier
}

output "cluster_1_endpoint" {
  value = "${aws_dsql_cluster.cluster_1.identifier}.dsql.${var.region_1}.on.aws"
}

output "cluster_2_id" {
  value = aws_dsql_cluster.cluster_2.identifier
}

output "cluster_2_endpoint" {
  value = "${aws_dsql_cluster.cluster_2.identifier}.dsql.${var.region_2}.on.aws"
}

output "witness_region" {
  value = var.witness_region
}

output "verify_command" {
  value = "python ../../python/verify_multi_region.py --cluster-id-1 ${aws_dsql_cluster.cluster_1.identifier} --region-1 ${var.region_1} --cluster-id-2 ${aws_dsql_cluster.cluster_2.identifier} --region-2 ${var.region_2}"
}
