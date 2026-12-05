"""Apply sql/schema.sql (idempotent) to the Supabase Postgres."""
import os
import psycopg2
from dotenv import load_dotenv

load_dotenv()
with psycopg2.connect(os.environ["SUPABASE_DB_CONNECTION_STRING"], connect_timeout=15) as conn:
    with conn.cursor() as cur:
        cur.execute(open("sql/schema.sql", encoding="utf-8").read())
print("schema applied")
