#!/usr/bin/env python3
"""Create a three-Region DSQL cluster: three peered clusters, no witness.

Needs boto3 1.45.3 or later for the multiRegionEnabled property.
"""
import argparse
import time

import boto3

from create_multi_region_cluster import wait_for_status


def main():
    parser = argparse.ArgumentParser(description="Create a three-Region DSQL cluster")
    parser.add_argument("--regions", nargs=3, default=["us-east-1", "us-east-2", "us-west-2"])
    args = parser.parse_args()

    started = time.monotonic()
    clients = {region: boto3.client("dsql", region_name=region) for region in args.regions}
    ids, arns = {}, []

    # Step 1: Create a cluster in each Region, with no witness and no peers
    for region, client in clients.items():
        print(f"Step 1: Creating cluster in {region}...")
        resp = client.create_cluster(
            deletionProtectionEnabled=False,
            multiRegionProperties={"multiRegionEnabled": True},
            tags={"Name": "dsql-book-three-region"},
        )
        ids[region] = resp["identifier"]
        arns.append(resp["arn"])
        print(f"  Identifier: {ids[region]}")

    # Step 2: Give every cluster the same list of all three ARNs, its own
    # included. They stay in PENDING_SETUP until all three are updated.
    for region, client in clients.items():
        print(f"Step 2: Peering the cluster in {region}...")
        client.update_cluster(identifier=ids[region], multiRegionProperties={"clusters": arns})

    # Step 3: Wait for all three to become ACTIVE
    print("Step 3: Waiting for all three clusters to become ACTIVE...")
    for region, client in clients.items():
        wait_for_status(client, ids[region], region)

    print(f"\nThree-Region cluster is ready after {time.monotonic() - started:.0f} seconds!")
    for region in args.regions:
        print(f"  {region}: {ids[region]}.dsql.{region}.on.aws")

    r1, r2, _ = args.regions
    print("\nTo verify replication between any two of them, run:")
    print(f"  python verify_multi_region.py --cluster-id-1 {ids[r1]} --region-1 {r1} "
          f"--cluster-id-2 {ids[r2]} --region-2 {r2}")
    print("\nTo delete all three, run:")
    print(f"  python cleanup.py --cluster-ids {' '.join(ids.values())} --regions {' '.join(ids)}")


if __name__ == "__main__":
    main()
