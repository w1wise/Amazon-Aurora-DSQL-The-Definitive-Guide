#!/usr/bin/env python3
"""Create a single-region DSQL cluster and poll until ACTIVE."""
import argparse
import time
import boto3


def main():
    parser = argparse.ArgumentParser(description="Create a single-region DSQL cluster")
    parser.add_argument("--region", default="us-east-1")
    parser.add_argument("--name", default="dsql-book-ch2")
    parser.add_argument("--deletion-protection", action="store_true")
    args = parser.parse_args()

    client = boto3.client("dsql", region_name=args.region)

    print(f"Creating cluster in {args.region}...")
    started = time.monotonic()
    resp = client.create_cluster(
        deletionProtectionEnabled=args.deletion_protection,
        tags={"Name": args.name, "Environment": "dev"},
    )

    cluster_id = resp["identifier"]
    arn = resp["arn"]
    # The response includes the endpoint; older SDKs may not return it
    endpoint = resp.get("endpoint") or f"{cluster_id}.dsql.{args.region}.on.aws"

    print(f"  Identifier: {cluster_id}")
    print(f"  ARN:        {arn}")
    print(f"  Endpoint:   {endpoint}")
    print(f"  Status:     {resp['status']}")

    # Poll until ACTIVE
    print("\nWaiting for cluster to become ACTIVE...")
    while True:
        status = client.get_cluster(identifier=cluster_id)["status"]
        print(f"  Status: {status}")
        if status == "ACTIVE":
            break
        if status == "FAILED":
            print("ERROR: Cluster creation failed.")
            return
        time.sleep(5)

    print(f"\nCluster is ACTIVE after {time.monotonic() - started:.0f} seconds!")
    print(f"Endpoint: {endpoint}")
    print(f"\nTo connect, run:")
    print(f"  python connect_admin.py --cluster-id {cluster_id} --region {args.region}")


if __name__ == "__main__":
    main()
