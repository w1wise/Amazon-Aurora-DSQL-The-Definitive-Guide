terraform {
  required_version = ">= 1.5"

  required_providers {
    aws = {
      source  = "hashicorp/aws"
      version = ">= 6.61"   # aws_dsql_cluster_policy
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
    description = "PostgreSQL from inside the VPC"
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

# --- Resource-based policy: only allow connections that come through this VPC ---
# A VPC endpoint doesn't turn off the public endpoint. This policy does: any
# connection attempt that doesn't arrive through the VPC is denied. You won't be
# able to connect from your laptop after you apply it.

resource "aws_dsql_cluster_policy" "vpc_only" {
  identifier = aws_dsql_cluster.main.identifier

  policy = jsonencode({
    Version = "2012-10-17"
    Statement = [{
      Sid       = "DenyConnectionsFromOutsideVPC"
      Effect    = "Deny"
      Principal = { AWS = "*" }
      Action    = ["dsql:DbConnect", "dsql:DbConnectAdmin"]
      Resource  = "*"
      Condition = {
        StringNotEquals = { "aws:SourceVpc" = aws_vpc.main.id }
      }
    }]
  })
}

locals {
  # The service name looks like com.amazonaws.us-east-1.dsql-fnh4. The last
  # part, dsql-fnh4, is cluster-specific and is part of the PrivateLink hostname.
  service_identifier = element(split(".", aws_dsql_cluster.main.vpc_endpoint_service_name), 3)
}

output "public_endpoint" {
  value = "${aws_dsql_cluster.main.identifier}.dsql.${var.region}.on.aws"
}

output "privatelink_endpoint" {
  value       = "${aws_dsql_cluster.main.identifier}.${local.service_identifier}.${var.region}.on.aws"
  description = "Hostname to use from inside the VPC. Generate the auth token for this hostname too."
}

output "vpc_endpoint_service_name" {
  value = aws_dsql_cluster.main.vpc_endpoint_service_name
}

output "vpc_endpoint_id" {
  value = aws_vpc_endpoint.dsql.id
}
