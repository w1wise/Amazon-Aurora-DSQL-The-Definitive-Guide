#!/usr/bin/env python3
"""Amazon Aurora DSQL: The Definitive Guide, by Wendy L. Wise

Delete the DSQL cluster created for the Chapter 9 examples. The script
refuses to delete a cluster with deletion protection turned on, so it
can't remove a cluster you meant to keep.
"""
import argparse

import boto3


def main():
    parser = argparse.ArgumentParser(description="Delete the Chapter 9 DSQL cluster")
    parser.add_argument("--cluster-id", required=True)
    parser.add_argument("--region", default="us-east-1")
    args = parser.parse_args()

    client = boto3.client("dsql", region_name=args.region)
    try:
        cluster = client.get_cluster(identifier=args.cluster_id)
    except client.exceptions.ResourceNotFoundException:
        print(f"Cluster {args.cluster_id} not found in {args.region}.")
        return

    if cluster["status"] in ("DELETED", "DELETING"):
        print(f"Cluster {args.cluster_id} is already {cluster['status']}.")
        return
    if cluster.get("deletionProtectionEnabled"):
        raise SystemExit(f"Cluster {args.cluster_id} has deletion protection on. "
                         "Not deleting it.")

    print(f"Deleting cluster {args.cluster_id} in {args.region}...")
    client.delete_cluster(identifier=args.cluster_id)
    print("Delete initiated.")


if __name__ == "__main__":
    main()
