"""Pass/fail check of the Postgres database + schema. Never prints secrets."""
import os

import psycopg2
from dotenv import load_dotenv

load_dotenv()


def ok(m): print(f"  OK   {m}")
def bad(m): print(f"  FAIL {m}")


dsn = os.getenv("POSTGRES_DSN", "").strip()
(ok if dsn else bad)(f"POSTGRES_DSN {'set' if dsn else 'EMPTY'}")

if dsn:
    try:
        with psycopg2.connect(dsn, connect_timeout=10) as conn, conn.cursor() as cur:
            ok("Postgres connected")
            cur.execute("select 1 from pg_extension where extname='vector'")
            (ok if cur.fetchone() else bad)("pgvector extension")
            cur.execute("select to_regclass('public.ph_documents'), to_regclass('public.ph_chunks'), "
                        "to_regproc('public.ph_hybrid_search')")
            d, c, f = cur.fetchone()
            (ok if d else bad)("table ph_documents")
            (ok if c else bad)("table ph_chunks")
            (ok if f else bad)("function ph_hybrid_search")
    except Exception as e:
        bad(f"Postgres: {type(e).__name__}: {str(e).splitlines()[0][:200]}")
