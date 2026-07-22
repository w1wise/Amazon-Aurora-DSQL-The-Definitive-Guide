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

variable "vpc_cidr" {
  default = "10.0.0.0/16"
}

# --- VPC ---

resource "aws_vpc" "main" {
  cidr_block           = var.vpc_cidr
  enable_dns_support   = true
  enable_dns_hostnames = true

  tags = { Name = "dsql-book-vpc", ManagedBy = "terraform" }
}

data "aws_availability_zones" "available" {
  state = "available"
}

resource "aws_subnet" "private" {
  count             = 2
  vpc_id            = aws_vpc.main.id
  cidr_block        = cidrsubnet(var.vpc_cidr, 8, count.index)
  availability_zone = data.aws_availability_zones.available.names[count.index]

  tags = { Name = "dsql-book-private-${count.index}", ManagedBy = "terraform" }
}

# --- DSQL Cluster ---

resource "aws_dsql_cluster" "main" {
  deletion_protection_enabled = false
  tags                        = { Name = "dsql-book-privatelink", ManagedBy = "terraform" }
}

# --- Security Group for VPC Endpoint ---

resource "aws_security_group" "dsql_endpoint" {
  name_prefix = "dsql-endpoint-"
  vpc_id      = aws_vpc.main.id

  ingress {
    description = "PostgreSQL from VPC"
    from_port   = 5432
    to_port     = 5432
    protocol    = "tcp"
    cidr_blocks = [var.vpc_cidr]
  }

  tags = { Name = "dsql-book-endpoint-sg", ManagedBy = "terraform" }
}

# --- VPC Endpoint (PrivateLink) ---

resource "aws_vpc_endpoint" "dsql" {
  vpc_id              = aws_vpc.main.id
  service_name        = aws_dsql_cluster.main.vpc_endpoint_service_name
  vpc_endpoint_type   = "Interface"
  subnet_ids          = aws_subnet.private[*].id
  security_group_ids  = [aws_security_group.dsql_endpoint.id]
  private_dns_enabled = true

  tags = { Name = "dsql-book-vpce", ManagedBy = "terraform" }
}

output "cluster_endpoint" {
  value       = "${aws_dsql_cluster.main.identifier}.dsql.${var.region}.on.aws"
  description = "Same endpoint works whether connecting via public internet or PrivateLink"
}

output "vpc_endpoint_id" {
  value = aws_vpc_endpoint.dsql.id
}

output "note" {
  value = "With private_dns_enabled=true, applications in this VPC connect using the same cluster endpoint. Traffic routes through PrivateLink automatically."
}
