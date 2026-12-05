"""Human tool for the live AGENTS.md (Azure Blob `memories/AGENTS.md`). The app seeds it ONCE (first deployment);
after that this is the only way it changes.
  uv run python scripts/memory_sync.py pull            -> outputs/AGENTS.live.md
  uv run python scripts/memory_sync.py push [file]     -> upload file (default outputs/AGENTS.live.md) as the live rules
  uv run python scripts/memory_sync.py reset           -> overwrite live with the bundled seed (app/agent_files/memory_seed/AGENTS.md)
"""
import os, sys
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
from app.utils.blobBackend import get_store

KEY, LIVE, SEED = "memories/AGENTS.md", "outputs/AGENTS.live.md", "app/agent_files/memory_seed/AGENTS.md"
store, cmd = get_store(), (sys.argv[1] if len(sys.argv) > 1 else "pull")
if cmd == "pull":
    data = store.get(KEY)
    os.makedirs("outputs", exist_ok=True)
    open(LIVE, "wb").write(data or b"")
    print(f"pulled {len(data or b'')} bytes -> {LIVE}" if data else "no live AGENTS.md yet (it is seeded on the first query)")
elif cmd in ("push", "reset"):
    src = SEED if cmd == "reset" else (sys.argv[2] if len(sys.argv) > 2 else LIVE)
    store.put(KEY, open(src, "rb").read()); print(f"live AGENTS.md <- {src}")
else:
    sys.exit(__doc__)
