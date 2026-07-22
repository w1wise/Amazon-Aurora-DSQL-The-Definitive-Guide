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

# Phase 1: Create both clusters with witness region only (no peering)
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

# Phase 2: Peer them using null_resource + AWS CLI
# (Terraform can't express bidirectional peering in a single apply without a cycle)
resource "null_resource" "peer_clusters" {
  depends_on = [aws_dsql_cluster.cluster_1, aws_dsql_cluster.cluster_2]

  provisioner "local-exec" {
    command = <<-EOT
      echo "Peering cluster 1 -> cluster 2..."
      aws dsql update-cluster \
        --identifier ${aws_dsql_cluster.cluster_1.identifier} \
        --multi-region-properties witnessRegion=${var.witness_region},clusters=${aws_dsql_cluster.cluster_2.arn} \
        --region ${var.region_1}

      echo "Peering cluster 2 -> cluster 1..."
      aws dsql update-cluster \
        --identifier ${aws_dsql_cluster.cluster_2.identifier} \
        --multi-region-properties witnessRegion=${var.witness_region},clusters=${aws_dsql_cluster.cluster_1.arn} \
        --region ${var.region_2}

      echo "Waiting for clusters to become ACTIVE..."
      while true; do
        S1=$(aws dsql get-cluster --identifier ${aws_dsql_cluster.cluster_1.identifier} --region ${var.region_1} --query status --output text)
        S2=$(aws dsql get-cluster --identifier ${aws_dsql_cluster.cluster_2.identifier} --region ${var.region_2} --query status --output text)
        echo "  Cluster 1: $S1, Cluster 2: $S2"
        if [ "$S1" = "ACTIVE" ] && [ "$S2" = "ACTIVE" ]; then break; fi
        sleep 5
      done
      echo "Peering complete!"
    EOT
  }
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
  value = "python ../python/verify_multi_region.py --cluster-id-1 ${aws_dsql_cluster.cluster_1.identifier} --region-1 ${var.region_1} --cluster-id-2 ${aws_dsql_cluster.cluster_2.identifier} --region-2 ${var.region_2}"
}
