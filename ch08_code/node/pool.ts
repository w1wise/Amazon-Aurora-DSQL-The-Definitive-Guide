// Amazon Aurora DSQL: The Definitive Guide, by Wendy L. Wise
//
// A connection pool with the DSQL connector for node-postgres, plus the
// Chapter 7 retry wrapper running on a pooled client.
//
//   DSQL_ENDPOINT=<cluster-id>.dsql.us-east-1.on.aws DSQL_USER=admin npm run pool

import { AuroraDSQLPool } from "@aws/aurora-dsql-node-postgres-connector";
import type { PoolClient } from "pg";

const endpoint = process.env.DSQL_ENDPOINT;
if (!endpoint) throw new Error("Set DSQL_ENDPOINT to your cluster endpoint");

const pool = new AuroraDSQLPool({
  host: endpoint,
  user: process.env.DSQL_USER ?? "app_role",
  max: 20,                        // ceiling for this process
  idleTimeoutMillis: 10 * 60_000, // release idle connections after 10 minutes
  maxLifetimeSeconds: 55 * 60,    // recycle before DSQL's 60-minute limit
});

const MAX_ATTEMPTS = 8;
const BASE_DELAY_MS = 20;
const MAX_DELAY_MS = 2000;
// 40001: OCC conflict. XX000: server unavailable.
const RETRYABLE = new Set(["40001", "XX000"]);

const sleep = (ms: number) => new Promise((r) => setTimeout(r, ms));

// The Chapter 7 wrapper, unchanged. work must be safe to repeat.
async function runInTransaction<T>(
  client: PoolClient,
  work: (client: PoolClient) => Promise<T>,
  maxAttempts = MAX_ATTEMPTS,
): Promise<T> {
  for (let attempt = 0; attempt < maxAttempts; attempt++) {
    try {
      await client.query("BEGIN");
      const result = await work(client);
      await client.query("COMMIT");
      return result;
    } catch (err: any) {
      // don't mask the original error
      await client.query("ROLLBACK").catch(() => {});
      if (!RETRYABLE.has(err?.code) || attempt === maxAttempts - 1) {
        throw err; // non-retryable, or out of attempts
      }
      const ceiling = Math.min(MAX_DELAY_MS, BASE_DELAY_MS * 2 ** attempt);
      await sleep(Math.random() * ceiling); // exponential backoff, full jitter
    }
  }
  throw new Error("transaction did not succeed within retry budget");
}

async function main() {
  // Single statements can go straight through the pool.
  const { rows } = await pool.query(
    "SELECT id, name FROM myapp.items ORDER BY random() LIMIT 1",
  );
  console.log("Random item:", rows[0]);

  // Multi-statement transactions check out a client and always release it.
  const client = await pool.connect();
  try {
    const count = await runInTransaction(client, async (c) => {
      const res = await c.query("SELECT count(*)::int AS n FROM myapp.items");
      return res.rows[0].n as number;
    });
    console.log(`myapp.items has ${count} rows`);
  } finally {
    client.release();
  }

  // Many concurrent queries share at most `max` connections.
  const start = Date.now();
  await Promise.all(
    Array.from({ length: 200 }, () => pool.query("SELECT 1")),
  );
  console.log(
    `200 concurrent queries in ${Date.now() - start} ms using ` +
      `${pool.totalCount} connections (max 20)`,
  );

  await pool.end();
}

main().catch((err) => {
  console.error(err);
  process.exit(1);
});
