#!/usr/bin/env python3
"""Amazon Aurora DSQL: The Definitive Guide, by Wendy L. Wise

Create a multi-Region cluster for the Chapter 10 examples: two peers and a
witness by default, or three peers and no witness with --three-region.
"""
import argparse
import time

import boto3

POLL_SECONDS = 5
TIMEOUT_SECONDS = 1800


def wait_until_active(client, cluster_id, region):
    deadline = time.monotonic() + TIMEOUT_SECONDS
    while time.monotonic() < deadline:
        status = client.get_cluster(identifier=cluster_id)["status"]
        print(f"  {region}: {status}")
        if status == "ACTIVE":
            return
        if status == "FAILED":
            raise SystemExit(f"Cluster creation failed in {region}.")
        time.sleep(POLL_SECONDS)
    raise SystemExit(f"Timed out waiting for the cluster in {region}.")


def main():
    parser = argparse.ArgumentParser(
        description="Create a multi-Region cluster for Chapter 10")
    parser.add_argument("--regions", nargs="+",
                        help="Peer Regions: two, or three with --three-region")
    parser.add_argument("--witness", default="us-west-2",
                        help="Witness Region (ignored with --three-region)")
    parser.add_argument("--three-region", action="store_true",
                        help="Create three peers and no witness")
    args = parser.parse_args()

    regions = args.regions or ["us-east-1", "us-east-2"] + (
        ["us-west-2"] if args.three_region else [])
    if len(set(regions)) != (3 if args.three_region else 2):
        parser.error("pass two different Regions, or three with --three-region")
    if not args.three_region and args.witness in regions:
        parser.error("the witness must be a different Region from the peers")

    topology = ({"multiRegionEnabled": True} if args.three_region
                else {"witnessRegion": args.witness})
    clients = {r: boto3.client("dsql", region_name=r) for r in regions}
    ids, arns = {}, {}

    # If a later step fails, the IDs printed here are what you need to clean up.
    for region, client in clients.items():
        resp = client.create_cluster(
            deletionProtectionEnabled=False,
            multiRegionProperties=topology,
            tags={"Name": "dsql-book-ch10", "Environment": "dev"},
        )
        ids[region], arns[region] = resp["identifier"], resp["arn"]
        print(f"Created {region}={ids[region]}")

    for region, client in clients.items():
        if args.three_region:
            # Three peers: every cluster gets the same list, itself included
            peers = {"clusters": list(arns.values())}
        else:
            # Two peers: each cluster names the other one
            peers = {"witnessRegion": args.witness,
                     "clusters": [a for r, a in arns.items() if r != region]}
        client.update_cluster(
            identifier=ids[region], multiRegionProperties=peers)

    print("\nWaiting for every peer to become ACTIVE...")
    for region, client in clients.items():
        wait_until_active(client, ids[region], region)

    flags = " ".join(f"--cluster {r}={i}" for r, i in ids.items())
    print(f"\nRun the examples:\n  python ch10_examples.py {flags}")
    print(f"\nWhen you're done, delete every peer:\n"
          f"  python delete_clusters.py {flags}")


if __name__ == "__main__":
    main()
