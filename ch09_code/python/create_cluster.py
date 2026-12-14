#!/usr/bin/env python3
"""Amazon Aurora DSQL: The Definitive Guide, by Wendy L. Wise

Create a single-Region DSQL cluster for the Chapter 9 examples and poll
until it's ACTIVE. Pass --statement-statistics to turn on the
STATEMENT_STATISTICS metric group, which publishes per-statement metrics
to CloudWatch (and adds CloudWatch charges).
"""
import argparse
import time

import boto3


def main():
    parser = argparse.ArgumentParser(description="Create a DSQL cluster for Chapter 9")
    parser.add_argument("--region", default="us-east-1")
    parser.add_argument("--name", default="dsql-book-ch9")
    parser.add_argument("--statement-statistics", action="store_true",
                        help="Turn on the STATEMENT_STATISTICS metric group")
    args = parser.parse_args()

    client = boto3.client("dsql", region_name=args.region)
    params = {
        "deletionProtectionEnabled": False,
        "tags": {"Name": args.name, "Environment": "dev"},
    }
    if args.statement_statistics:
        params["metricGroups"] = [{"metricGroup": "STATEMENT_STATISTICS"}]

    print(f"Creating cluster in {args.region}...")
    resp = client.create_cluster(**params)
    cluster_id = resp["identifier"]
    print(f"  Identifier: {cluster_id}")
    print(f"  Endpoint:   {cluster_id}.dsql.{args.region}.on.aws")
    print(f"  Metric groups: {resp.get('metricGroups', [])}")

    print("\nWaiting for cluster to become ACTIVE...")
    while True:
        status = client.get_cluster(identifier=cluster_id)["status"]
        print(f"  Status: {status}")
        if status == "ACTIVE":
            break
        if status == "FAILED":
            raise SystemExit("Cluster creation failed.")
        time.sleep(5)

    print("\nCluster is ACTIVE. To run the examples:")
    print(f"  python ch09_examples.py --cluster-id {cluster_id} --region {args.region}")
    print("\nWhen you're done:")
    print(f"  python delete_cluster.py --cluster-id {cluster_id} --region {args.region}")


if __name__ == "__main__":
    main()
