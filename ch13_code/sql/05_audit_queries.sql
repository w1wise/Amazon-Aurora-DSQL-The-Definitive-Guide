-- Amazon Athena, not DSQL. Replace the bucket, account ID, and Region.
CREATE EXTERNAL TABLE dsql_audit (
    event_timestamp bigint,
    session_id      string,
    iam_arn         string,
    session_user    string,
    transaction_id  string,
    statement_id    int,
    substatement_id int,
    class           string,
    command         string,
    statement_text  string,
    parameters      string,
    rows_affected   bigint
)
ROW FORMAT SERDE 'org.openx.data.jsonserde.JsonSerDe'
LOCATION
  's3://amzn-s3-demo-bucket/AWSLogs/123456789012/dsql/us-east-1/';

-- Who changed balances?
SELECT from_unixtime(event_timestamp / 1000) AS at,
       iam_arn, session_user, command, statement_text, rows_affected
FROM dsql_audit
WHERE class = 'WRITE'
  AND lower(statement_text) LIKE '%accounts%'
ORDER BY event_timestamp;

-- Who changed roles or permissions?
SELECT from_unixtime(event_timestamp / 1000) AS at,
       iam_arn, session_user, command, statement_text
FROM dsql_audit
WHERE class = 'ROLE'
ORDER BY event_timestamp;

-- Everything one IAM role did, in order
SELECT from_unixtime(event_timestamp / 1000) AS at,
       session_id, transaction_id, command, statement_text
FROM dsql_audit
WHERE iam_arn = 'arn:aws:iam::123456789012:role/payments-app'
ORDER BY event_timestamp, session_id, transaction_id,
         statement_id, substatement_id;
