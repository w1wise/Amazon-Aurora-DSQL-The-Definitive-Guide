"""Run a load test and stop it when the cluster reaches a DPU limit.

    python spend_guard.py --cluster ID --region us-east-1 \
        --max-dollars 5 -- python make_trouble.py ...

The guard adds up TotalDPU from the minute the test starts, so anything
else that uses the cluster counts too. CloudWatch runs a little behind,
so the final figure will be higher than the limit. Storage isn't included.
"""
import argparse
import os
import signal
import subprocess
import sys
import time
from datetime import datetime, timedelta, timezone

import boto3
from botocore.exceptions import BotoCoreError, ClientError

MAX_FAILED_READS = 3


def dpus_since(cloudwatch, cluster, start):
    """Add up the cluster's TotalDPU from start until now."""
    pages = cloudwatch.get_paginator("get_metric_data").paginate(
        MetricDataQueries=[{
            "Id": "dpu",
            "MetricStat": {
                "Metric": {
                    "Namespace": "AWS/AuroraDSQL",
                    "MetricName": "TotalDPU",
                    "Dimensions": [
                        {"Name": "ClusterId", "Value": cluster}]},
                "Period": 60,
                "Stat": "Sum"}}],
        StartTime=start,
        EndTime=datetime.now(timezone.utc) + timedelta(minutes=1))
    return sum(sum(page["MetricDataResults"][0]["Values"])
               for page in pages)


def stop(test):
    """Stop the test and everything it started."""
    for sig in (signal.SIGTERM, signal.SIGKILL):
        try:
            os.killpg(test.pid, sig)
            test.wait(timeout=10)
        except ProcessLookupError:
            return
        except subprocess.TimeoutExpired:
            continue


def watch(args, cloudwatch, test, start):
    """Return the reason the test ended."""
    failed_reads = 0
    while True:
        try:
            test.wait(timeout=args.every)
            return "the test finished"
        except subprocess.TimeoutExpired:
            pass
        try:
            used = dpus_since(cloudwatch, args.cluster, start)
            failed_reads = 0
        except (BotoCoreError, ClientError) as e:
            failed_reads += 1
            print(f"# can't read TotalDPU: {e}", flush=True)
            if failed_reads == MAX_FAILED_READS:
                return "the guard couldn't see what the test was spending"
            continue
        print(f"# {datetime.now(timezone.utc):%H:%M:%S} UTC: "
              f"{used:,.0f} of {args.max_dpus:,.0f} DPUs, "
              f"${used * args.price / 1e6:,.4f}", flush=True)
        if used >= args.max_dpus:
            return "the test reached its limit"


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--cluster", required=True, help="cluster ID")
    parser.add_argument("--region", required=True)
    limit = parser.add_mutually_exclusive_group(required=True)
    limit.add_argument("--max-dollars", type=float)
    limit.add_argument("--max-dpus", type=float)
    parser.add_argument("--price", type=float, default=8.00,
                        help="dollars per million DPUs in your Region")
    parser.add_argument("--every", type=int, default=15,
                        help="seconds between checks")
    parser.add_argument("command", nargs=argparse.REMAINDER,
                        help="-- and then the load test to run")
    args = parser.parse_args()
    command = args.command[1:] if args.command[:1] == ["--"] else args.command
    if not command:
        parser.error("add -- and then the command that runs your test")
    if args.max_dpus is None:
        args.max_dpus = args.max_dollars * 1e6 / args.price

    cloudwatch = boto3.client("cloudwatch", region_name=args.region)
    start = datetime.now(timezone.utc).replace(second=0, microsecond=0)
    dpus_since(cloudwatch, args.cluster, start)     # fail now, not mid-test
    test = subprocess.Popen(command, start_new_session=True)
    reason = "you stopped it"
    try:
        reason = watch(args, cloudwatch, test, start)
    except KeyboardInterrupt:
        pass
    finally:
        stop(test)
    print(f"# stopped: {reason}", flush=True)
    sys.exit(0 if reason == "the test finished" else 1)


if __name__ == "__main__":
    main()
