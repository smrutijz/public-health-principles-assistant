"""Postgres (Supabase) connection helper."""

import os

import psycopg2
from dotenv import load_dotenv

load_dotenv()


def get_conn():
    dsn = os.getenv("SUPABASE_DB_CONNECTION_STRING", "").strip()
    if not dsn:
        raise EnvironmentError("SUPABASE_DB_CONNECTION_STRING is required but not set.")
    return psycopg2.connect(dsn, connect_timeout=15)
