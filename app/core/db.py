"""Postgres connection helper."""

import os
from contextlib import contextmanager

import psycopg2
from dotenv import load_dotenv

load_dotenv()


@contextmanager
def get_conn():
    """Yield a connection and always close it. Callers commit explicitly;
    anything uncommitted is discarded when the connection closes.
    (psycopg2's own `with conn:` only ends the transaction -- it never closes.)"""
    dsn = os.getenv("POSTGRES_DSN", "").strip()
    if not dsn:
        raise EnvironmentError("POSTGRES_DSN is required but not set.")
    conn = psycopg2.connect(dsn, connect_timeout=15)
    try:
        yield conn
    finally:
        conn.close()
