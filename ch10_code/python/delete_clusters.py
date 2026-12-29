#!/usr/bin/env python3
"""Amazon Aurora DSQL: The Definitive Guide, by Wendy L. Wise

Delete every peer of the Chapter 10 multi-Region cluster. The script won't
delete anything if any of the clusters has deletion protection turned on.
"""
import argparse

import boto3

from dsql_helper import cluster_arg


def main():
    parser = argparse.ArgumentParser(description="Delete the Chapter 10 clusters")
    parser.add_argument("--cluster", type=cluster_arg, action="append",
                        required=True, metavar="REGION=ID")
    args = parser.parse_args()

    to_delete, listed, peers = [], set(), set()
    for region, cluster_id in args.cluster:
        client = boto3.client("dsql", region_name=region)
        try:
            cluster = client.get_cluster(identifier=cluster_id)
        except client.exceptions.ResourceNotFoundException:
            print(f"{region}={cluster_id} not found, skipping.")
            continue
        listed.add(cluster["arn"])
        peers.update(cluster.get("multiRegionProperties", {}).get("clusters", []))
        if cluster.get("deletionProtectionEnabled"):
            raise SystemExit(f"{region}={cluster_id} has deletion protection "
                             "on. Nothing was deleted.")
        if cluster["status"] in ("PENDING_DELETE", "DELETING", "DELETED"):
            print(f"{region}={cluster_id} is already {cluster['status']}.")
            continue
        to_delete.append((client, region, cluster_id))

    for client, region, cluster_id in to_delete:
        status = client.delete_cluster(identifier=cluster_id)["status"]
        print(f"{region}={cluster_id}: {status}")

    # A deleted peer waits in PENDING_DELETE, and still costs money, until
    # every other peer is deleted too.
    for arn in sorted(peers - listed):
        print(f"WARNING: you didn't list this peer, so check that it's "
              f"deleted: {arn}")


if __name__ == "__main__":
    main()
