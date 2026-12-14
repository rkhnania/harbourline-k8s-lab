# Off-site backups for the VM cluster's Longhorn volumes, in Amazon S3 (14 Dec 2026).
#
# The failover drill (12 Dec) proved the replicas: a node drained, nothing lost.
# It also named the gap: replicas are written at the same instant, so a bad
# migration or a DROP TABLE lands on both. A backup is a separate point-in-time
# copy, somewhere else. This stack is the "somewhere else".
#
# Local state, like terraform/proxmox: one operator, one machine. *.tfstate is
# git-ignored. The state holds no secret - the access key is NOT made here
# (see scripts/seal-longhorn-s3.sh for why).
terraform {
  required_version = ">= 1.6"
  required_providers {
    aws = {
      source  = "hashicorp/aws"
      version = "~> 6.0"
    }
  }
}

provider "aws" {
  region = var.region
  default_tags {
    tags = {
      Project   = "harbourline-k8s-lab"
      Purpose   = "longhorn-backups"
      ManagedBy = "terraform/aws-backups"
    }
  }
}
