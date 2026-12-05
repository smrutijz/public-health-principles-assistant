"""Print the agent's proposed lessons (human review inbox).
Run: uv run python scripts/show_learned_notes.py [--clear]
Merge good ones by hand into app/agent_files/memory_seed/AGENTS.md (code-owned; synced to Blob on the next run), then --clear."""
import os, sys
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
from app.utils.blobBackend import get_store
from app.utils.bookTools import LEARNED_KEY

store = get_store()
data = store.get(LEARNED_KEY)
print(data.decode("utf-8") if data else "(no learned notes)")
if "--clear" in sys.argv and data:
    store.put(LEARNED_KEY, b"# Learned notes (pending human review)\n")
    print("inbox cleared")
