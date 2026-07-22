#!/usr/bin/env python3
"""Amazon Aurora DSQL: The Definitive Guide, by Wendy L. Wise

Create a single-region DSQL cluster for Chapter 5 tests and poll until ACTIVE.
"""
import argparse
import time
import boto3


def main():
    parser = argparse.ArgumentParser(description="Create a DSQL cluster for Chapter 5 tests")
    parser.add_argument("--region", default="us-east-1")
    parser.add_argument("--name", default="dsql-book-ch5")
    args = parser.parse_args()

    client = boto3.client("dsql", region_name=args.region)

    print(f"Creating cluster in {args.region}...")
    resp = client.create_cluster(
        deletionProtectionEnabled=False,
        tags={"Name": args.name, "Environment": "dev"},
    )

    cluster_id = resp["identifier"]
    arn = resp["arn"]
    endpoint = f"{cluster_id}.dsql.{args.region}.on.aws"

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

    print(f"\nCluster is ACTIVE!")
    print(f"Endpoint: {endpoint}")
    print(f"\nTo run the tests:")
    print(f"  python ch05_schema_design.py --cluster-id {cluster_id} --region {args.region}")
    print(f"\nWhen done, clean up with:")
    print(f"  python delete_cluster.py --cluster-id {cluster_id} --region {args.region}")


if __name__ == "__main__":
    main()
