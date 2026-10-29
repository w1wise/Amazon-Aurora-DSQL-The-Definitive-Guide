#!/usr/bin/env python3
"""Amazon Aurora DSQL: The Definitive Guide, by Wendy L. Wise

Chapter 7: the run_in_transaction retry wrapper, exactly as in the chapter.
"""
import random
import time

import psycopg2

MAX_ATTEMPTS = 8
BASE_DELAY = 0.02   # 20 ms
MAX_DELAY = 2.0     # cap per-attempt sleep

# 40001: OCC conflict (OC000 or OC001). XX000: server unavailable.
RETRYABLE = {"40001", "XX000"}


def run_in_transaction(conn, work, max_attempts=MAX_ATTEMPTS, on_retry=None):
    """Run work(cur) in a transaction.

    Retries OCC conflicts and server unavailable errors. The connection must
    not be in autocommit mode: psycopg2 opens the transaction for us.
    on_retry, if given, is called with (attempt, error) before each retry.
    """
    for attempt in range(max_attempts):
        try:
            with conn.cursor() as cur:
                result = work(cur)
            conn.commit()
            return result
        except psycopg2.Error as e:
            conn.rollback()
            if e.pgcode not in RETRYABLE or attempt == max_attempts - 1:
                raise                 # non-retryable, or out of attempts
            if on_retry:
                on_retry(attempt, e)
            # exponential backoff with full jitter
            ceiling = min(MAX_DELAY, BASE_DELAY * (2 ** attempt))
            time.sleep(random.uniform(0, ceiling))
    raise RuntimeError("transaction did not succeed within retry budget")
