"""Pass/fail check of Supabase config. Never prints secret values."""
import os, sys
from dotenv import load_dotenv
load_dotenv()

def ok(m): print(f"  OK   {m}")
def bad(m): print(f"  FAIL {m}")

for k in ("SUPABASE_URL", "SUPABASE_SERVICE_KEY", "SUPABASE_DB_CONNECTION_STRING"):
    (ok if os.getenv(k, "").strip() else bad)(f"{k} {'set' if os.getenv(k,'').strip() else 'EMPTY'}")

url, key = os.getenv("SUPABASE_URL", "").strip(), os.getenv("SUPABASE_SERVICE_KEY", "").strip()
if url and key:
    try:
        from supabase import create_client
        c = create_client(url, key)
        c.table("ph_documents").select("id").limit(1).execute()
        ok("REST API reachable, 'ph_documents' table exists")
    except Exception as e:
        bad(f"REST API: {type(e).__name__}: {str(e)[:200]}")

dsn = os.getenv("SUPABASE_DB_CONNECTION_STRING", "").strip()
if dsn:
    try:
        import psycopg2
        with psycopg2.connect(dsn, connect_timeout=10) as conn, conn.cursor() as cur:
            cur.execute("select extname from pg_extension where extname='vector'")
            ok("Postgres connected") if True else None
            (ok if cur.fetchone() else bad)("pgvector extension")
            cur.execute("select to_regclass('public.ph_documents'), to_regclass('public.ph_chunks'), to_regproc('public.ph_hybrid_search')")
            d, c_, f = cur.fetchone()
            (ok if d else bad)("table ph_documents"); (ok if c_ else bad)("table ph_chunks"); (ok if f else bad)("function ph_hybrid_search")
    except Exception as e:
        bad(f"Postgres: {type(e).__name__}: {str(e).splitlines()[0][:200]}")
