# Chapter 13: Securing DSQL in Production

SQL and a permission test for the payments service in Chapter 13.

Use a test cluster. The SQL creates two schemas (`payments` and
`tenant_api`) and four database roles.

| File | Run it as | What it does |
|---|---|---|
| `sql/01_roles.sql` | `admin` | Creates the schemas and roles, and maps each role to an IAM role |
| `sql/02_tables.sql` | `payments_migrate` | Creates the tables and grants access |
| `sql/03_tenant_view.sql` | `payments_migrate` | Optional: a view that shows one tenant's accounts |
| `sql/04_check_access.sql` | `admin` | Lists who can do what |
| `sql/05_audit_queries.sql` | Amazon Athena | Queries over delivered audit logs |
| `python/test_permissions.py` | Your IAM identity | Checks what each role can and can't do |

Replace `123456789012` and the IAM role names before you run anything.
Each IAM role needs `dsql:DbConnect` on the cluster.

## Run the permission test

The identity you run this with must be mapped to all four database roles.
On a test cluster, you can map your own IAM role to each one with
`AWS IAM GRANT`. Every statement is rolled back.

```bash
cd ch13_code/python
pip install -r requirements.txt
curl -O https://www.amazontrust.com/repository/AmazonRootCA1.pem
python test_permissions.py --host CLUSTER_ENDPOINT \
    --region us-east-1 --root-cert AmazonRootCA1.pem
```

The script exits with an error if any role can do more, or less, than
expected.
