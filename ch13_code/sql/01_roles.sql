-- Run as admin. Replace 123456789012 with your AWS account ID.
CREATE SCHEMA payments;
CREATE SCHEMA tenant_api;

CREATE ROLE payments_migrate WITH LOGIN;
CREATE ROLE payments_app WITH LOGIN;
CREATE ROLE payments_report WITH LOGIN;
CREATE ROLE payments_auditor WITH LOGIN;

-- Migrations create and own the tables and views
GRANT USAGE, CREATE ON SCHEMA payments, tenant_api TO payments_migrate;

-- The other roles can see into the schemas, but can't create anything
GRANT USAGE ON SCHEMA payments, tenant_api TO payments_app;
GRANT USAGE ON SCHEMA payments TO payments_report;

-- The auditor chooses what gets recorded, and has no table access
GRANT pg_dsql_audit_admin TO payments_auditor;

AWS IAM GRANT payments_migrate
    TO 'arn:aws:iam::123456789012:role/payments-migrate';
AWS IAM GRANT payments_app
    TO 'arn:aws:iam::123456789012:role/payments-app';
AWS IAM GRANT payments_report
    TO 'arn:aws:iam::123456789012:role/payments-report';
AWS IAM GRANT payments_auditor
    TO 'arn:aws:iam::123456789012:role/payments-auditor';
