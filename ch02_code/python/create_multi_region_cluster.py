#!/usr/bin/env python3
"""Create a multi-region DSQL cluster: two clusters + peering."""
import argparse
import time
import boto3


def wait_for_status(client, cluster_id, label, target="ACTIVE"):
    """Poll until cluster reaches target status."""
    while True:
        status = client.get_cluster(identifier=cluster_id)["status"]
        print(f"  {label}: {status}")
        if status == target:
            return
        if status == "FAILED":
            raise RuntimeError(f"{label} failed")
        time.sleep(5)


def main():
    parser = argparse.ArgumentParser(description="Create a multi-region DSQL cluster")
    parser.add_argument("--region-1", default="us-east-1")
    parser.add_argument("--region-2", default="us-east-2")
    parser.add_argument("--witness-region", default="us-west-2")
    args = parser.parse_args()

    started = time.monotonic()
    client1 = boto3.client("dsql", region_name=args.region_1)
    client2 = boto3.client("dsql", region_name=args.region_2)

    # Step 1: Create first cluster
    print(f"Step 1: Creating cluster in {args.region_1}...")
    resp1 = client1.create_cluster(
        deletionProtectionEnabled=False,
        multiRegionProperties={"witnessRegion": args.witness_region},
        tags={"Name": "dsql-book-cluster-1"},
    )
    id1, arn1 = resp1["identifier"], resp1["arn"]
    print(f"  Identifier: {id1}")
    print(f"  ARN: {arn1}")

    # Step 2: Create second cluster
    print(f"\nStep 2: Creating cluster in {args.region_2}...")
    resp2 = client2.create_cluster(
        deletionProtectionEnabled=False,
        multiRegionProperties={"witnessRegion": args.witness_region},
        tags={"Name": "dsql-book-cluster-2"},
    )
    id2, arn2 = resp2["identifier"], resp2["arn"]
    print(f"  Identifier: {id2}")
    print(f"  ARN: {arn2}")

    # Step 3: Peer immediately — don't wait for ACTIVE first.
    # Clusters go to PENDING_SETUP when created with a witness region
    # and stay there until peered.
    print(f"\nStep 3: Peering cluster 1 -> cluster 2...")
    client1.update_cluster(
        identifier=id1,
        multiRegionProperties={"witnessRegion": args.witness_region, "clusters": [arn2]},
    )

    print(f"Step 4: Peering cluster 2 -> cluster 1...")
    client2.update_cluster(
        identifier=id2,
        multiRegionProperties={"witnessRegion": args.witness_region, "clusters": [arn1]},
    )

    # Step 5: Now wait for both to become ACTIVE
    print("\nStep 5: Waiting for both clusters to become ACTIVE...")
    wait_for_status(client1, id1, "Cluster 1")
    wait_for_status(client2, id2, "Cluster 2")

    ep1 = resp1.get("endpoint") or f"{id1}.dsql.{args.region_1}.on.aws"
    ep2 = resp2.get("endpoint") or f"{id2}.dsql.{args.region_2}.on.aws"

    print(f"\nMulti-region cluster is ready after {time.monotonic() - started:.0f} seconds!")
    print(f"  Cluster 1: {ep1}")
    print(f"  Cluster 2: {ep2}")
    print(f"  Witness:   {args.witness_region}")
    print(f"\nTo verify replication, run:")
    print(f"  python verify_multi_region.py --cluster-id-1 {id1} --region-1 {args.region_1} --cluster-id-2 {id2} --region-2 {args.region_2}")


if __name__ == "__main__":
    main()
