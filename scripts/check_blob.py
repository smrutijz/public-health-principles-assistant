"""Pass/fail check of the Azure Blob OCR cache. Never prints secrets."""
import os
from dotenv import load_dotenv
load_dotenv()
from app.utils.ocrCache import get_cache, BlobCache

for k in ("AZURE_STORAGE_ACCOUNT", "AZURE_STORAGE_KEY"):
    print(f"  {'OK  ' if os.getenv(k, '').strip() else 'FAIL'} {k} {'set' if os.getenv(k, '').strip() else 'EMPTY'}")
cache = get_cache()
print("  backend:", type(cache).__name__)
try:
    cache.put("_healthcheck", '{"ok": true}')
    print("  OK   write/read:", cache.get("_healthcheck"))
except Exception as e:
    print(f"  FAIL {type(e).__name__}: {str(e).splitlines()[0][:200]}")
