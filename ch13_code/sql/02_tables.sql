-- Run as payments_migrate, so that it owns the tables.
CREATE TABLE payments.accounts (
    account_id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    tenant_id  text NOT NULL,
    owner_name text NOT NULL,
    balance    numeric(18,2) NOT NULL DEFAULT 0
);

CREATE TABLE payments.transfers (
    transfer_id     uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    tenant_id       text NOT NULL,
    idempotency_key text NOT NULL,
    amount          numeric(18,2) NOT NULL CHECK (amount > 0),
    created_at      timestamptz NOT NULL DEFAULT now(),
    UNIQUE (tenant_id, idempotency_key)
);

CREATE TABLE payments.ledger_entries (
    entry_id    uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    transfer_id uuid NOT NULL,
    account_id  uuid NOT NULL,
    amount      numeric(18,2) NOT NULL,
    created_at  timestamptz NOT NULL DEFAULT now()
);

GRANT SELECT, INSERT, UPDATE ON payments.accounts TO payments_app;
GRANT SELECT, INSERT ON payments.transfers TO payments_app;
GRANT SELECT, INSERT ON payments.ledger_entries TO payments_app;

-- Reporting sees balances, but not who owns them
CREATE VIEW payments.account_balances AS
    SELECT account_id, tenant_id, balance
    FROM payments.accounts;

GRANT SELECT ON payments.account_balances TO payments_report;
GRANT SELECT ON payments.ledger_entries TO payments_report;
