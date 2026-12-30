-- Optional second layer for shared tables. Run as payments_migrate.
CREATE VIEW tenant_api.accounts WITH (security_barrier = true) AS
    SELECT account_id, tenant_id, owner_name, balance
    FROM payments.accounts
    WHERE tenant_id = current_setting('app.tenant_id', true)
    WITH CHECK OPTION;

GRANT SELECT, INSERT, UPDATE ON tenant_api.accounts TO payments_app;

-- The view only helps if the application can't go around it
REVOKE ALL ON payments.accounts FROM payments_app;

-- The view filters on tenant_id every time, so index it
CREATE INDEX ASYNC accounts_tenant ON payments.accounts (tenant_id)
    INCLUDE (owner_name, balance);
