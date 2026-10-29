#!/usr/bin/env python3
"""Delete DSQL clusters created by the Chapter 2 scripts."""
import argparse
import time
import boto3


def delete_cluster(client, cluster_id, region):
    """Disable deletion protection if needed, then delete."""
    try:
        cluster = client.get_cluster(identifier=cluster_id)
    except client.exceptions.ResourceNotFoundException:
        print(f"  Cluster {cluster_id} not found in {region}, skipping.")
        return

    status = cluster["status"]
    if status in ("DELETED", "DELETING"):
        print(f"  Cluster {cluster_id} is already {status}, skipping.")
        return

    if cluster.get("deletionProtectionEnabled"):
        print(f"  Disabling deletion protection on {cluster_id}...")
        client.update_cluster(identifier=cluster_id, deletionProtectionEnabled=False)
        # Wait for the update to finish. An IDLE or INACTIVE cluster stays in
        # that state through an update, so wait for "not UPDATING", not ACTIVE.
        while client.get_cluster(identifier=cluster_id)["status"] == "UPDATING":
            time.sleep(3)

    print(f"  Deleting cluster {cluster_id} in {region}...")
    client.delete_cluster(identifier=cluster_id)
    print(f"  Delete initiated.")


def main():
    parser = argparse.ArgumentParser(description="Clean up DSQL clusters from Chapter 2 labs")
    parser.add_argument("--cluster-ids", nargs="+", required=True, help="Cluster IDs to delete")
    parser.add_argument("--regions", nargs="+", required=True, help="Regions for each cluster (same order as --cluster-ids)")
    args = parser.parse_args()

    if len(args.cluster_ids) != len(args.regions):
        print("ERROR: Must provide the same number of --cluster-ids and --regions")
        return

    for cluster_id, region in zip(args.cluster_ids, args.regions):
        print(f"\nCleaning up cluster {cluster_id} in {region}...")
        client = boto3.client("dsql", region_name=region)
        delete_cluster(client, cluster_id, region)

    print("\nCleanup complete!")
    print("Note: Clusters may take a moment to fully delete. Check the console to confirm.")


if __name__ == "__main__":
    main()
