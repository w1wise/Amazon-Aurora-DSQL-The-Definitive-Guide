#!/usr/bin/env python3
"""Amazon Aurora DSQL: The Definitive Guide, by Wendy L. Wise

Delete the DSQL cluster created for Chapter 8 tests.
"""
import argparse
import time
import boto3


def main():
    parser = argparse.ArgumentParser(description="Delete the Chapter 8 DSQL cluster")
    parser.add_argument("--cluster-id", required=True, help="Cluster ID to delete")
    parser.add_argument("--region", default="us-east-1")
    args = parser.parse_args()

    client = boto3.client("dsql", region_name=args.region)

    try:
        cluster = client.get_cluster(identifier=args.cluster_id)
    except client.exceptions.ResourceNotFoundException:
        print(f"Cluster {args.cluster_id} not found in {args.region}, nothing to delete.")
        return

    status = cluster["status"]
    if status in ("DELETED", "DELETING"):
        print(f"Cluster {args.cluster_id} is already {status}.")
        return

    # Disable deletion protection if enabled
    if cluster.get("deletionProtectionEnabled"):
        print(f"Disabling deletion protection on {args.cluster_id}...")
        client.update_cluster(identifier=args.cluster_id, deletionProtectionEnabled=False)
        while True:
            s = client.get_cluster(identifier=args.cluster_id)["status"]
            if s == "ACTIVE":
                break
            time.sleep(3)

    print(f"Deleting cluster {args.cluster_id} in {args.region}...")
    client.delete_cluster(identifier=args.cluster_id)
    print(f"Delete initiated. Cluster will be removed shortly.")
    print(f"\nTo confirm deletion, check the AWS console or run:")
    print(f"  aws dsql get-cluster --identifier {args.cluster_id} --region {args.region}")


if __name__ == "__main__":
    main()
