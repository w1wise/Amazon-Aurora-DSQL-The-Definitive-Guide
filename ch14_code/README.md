# Chapter 14: Observability and Monitoring

A dashboard, a set of alarms, and a script that causes trouble so you can
see what it looks like.

| File | What it does |
|---|---|
| `cloudformation/monitoring.yaml` | A dashboard and 12 alarms for one cluster, plus an optional alarm for load tests |
| `cloudformation/two-region-dashboard.yaml` | One dashboard with two peer clusters side by side |
| `python/tx_metrics.py` | A retry wrapper that reports time, retries, and failures for each transaction |
| `python/make_trouble.py` | Causes conflicts, full scans, long-open transactions, and a timeout on a test cluster |
| `python/spend_guard.py` | Runs your load test and stops it when the cluster reaches a spending limit |

CloudWatch charges for alarms, dashboards, and custom metrics. The script
also uses DPUs.

## Create the dashboard and alarms

You need two Amazon SNS topics: one that wakes someone up, and one that
opens a ticket. Deploy one stack for each cluster, in its own Region:

```bash
aws cloudformation deploy --stack-name payments-dsql \
  --template-file cloudformation/monitoring.yaml --region us-east-1 \
  --parameter-overrides ClusterId=CLUSTER_ID ServiceName=payments-api \
    HourlyDpuLimit=13699 PageTopicArn=TOPIC_ARN TicketTopicArn=TOPIC_ARN
```

The thresholds are starting points. Change them after you've watched your
own traffic. The application graphs stay empty until your service reports
metrics to the `Payments` namespace.

The `LargeRepeatedScans` alarm needs statement statistics. Chapter 9 shows how
to turn them on. They add CloudWatch charges.

## Cause some trouble

Use a test cluster. The script creates `mon_accounts` and `mon_transfers`
and connects as `admin`.

```bash
cd python
pip install -r requirements.txt
curl -O https://www.amazontrust.com/repository/AmazonRootCA1.pem
python make_trouble.py --cluster CLUSTER_ID --region us-east-1 \
  --root-cert AmazonRootCA1.pem
```

Each phase runs for three minutes. Pick one with `--only conflicts`, or
change the length with `--seconds`. The `timeout` phase only runs when you
ask for it, because it takes more than five minutes. Add `--emf` to print
the metric line for every transaction.

## Load test without a surprise bill

Deploy the monitoring stack for the test cluster first, and add
`TestDpuLimit` with the most DPUs the test may use in a day. A $20 limit at
$8.00 per million DPUs is 2,500,000. Then let the guard run your load test:

```bash
python spend_guard.py --cluster CLUSTER_ID --region us-east-1 \
  --max-dollars 5 -- ./run-load-test.sh
```

The guard checks `TotalDPU` every 15 seconds and stops the test at the
limit. CloudWatch runs a little behind, so the test will go over by a
minute or so of spending. Set `--price` if your Region's DPU price isn't
$8.00 per million. The guard doesn't count storage, and it can only stop
what it started.

## Clean up

When you're finished, delete the stack and the test cluster.
