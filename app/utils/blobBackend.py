"""deepagents backend for the agent's long-term /memories/ -- readable AND writable (write overwrites, edit works).

Mirrors extraction-deepagent's app/utils/blobBackend.py, except write_file may replace an existing file
(so the agent can rewrite its notes), and storage is Azure Blob when AZURE_STORAGE_* is set, else a local folder.
Files are blobs under `prefix`; directories are synthesized from keys. No locking: concurrent writers can race
(memory is advisory, not correctness-critical).
"""

from __future__ import annotations

import fnmatch
import os
from pathlib import Path

from deepagents.backends.protocol import (
    BackendProtocol, EditResult, FileData, FileDownloadResponse, FileUploadResponse, FileInfo, GlobResult, GrepResult, LsResult, ReadResult, WriteResult,
)
from deepagents.backends.utils import check_empty_content, perform_string_replacement
from dotenv import load_dotenv

load_dotenv()


class _LocalStore:
    def __init__(self, folder: str):
        self.root = Path(folder)

    def keys(self, prefix: str) -> list[str]:
        base = self.root / prefix
        return [p.relative_to(self.root).as_posix() for p in base.rglob("*") if p.is_file()] if base.exists() else []

    def get(self, key: str) -> bytes | None:
        f = self.root / key
        return f.read_bytes() if f.exists() else None

    def put(self, key: str, data: bytes) -> None:
        f = self.root / key
        f.parent.mkdir(parents=True, exist_ok=True)
        f.write_bytes(data)


class _AzureStore:
    def __init__(self, account: str, key: str, container: str):
        from azure.storage.blob import BlobServiceClient
        conn = (f"DefaultEndpointsProtocol=https;AccountName={account};"
                f"AccountKey={key};EndpointSuffix=core.windows.net")
        self.c = BlobServiceClient.from_connection_string(conn).get_container_client(container)

    def keys(self, prefix: str) -> list[str]:
        return [b.name for b in self.c.list_blobs(name_starts_with=prefix)]

    def get(self, key: str) -> bytes | None:
        from azure.core.exceptions import ResourceNotFoundError
        try:
            return self.c.download_blob(key).readall()
        except ResourceNotFoundError:
            return None

    def put(self, key: str, data: bytes) -> None:
        self.c.upload_blob(key, data, overwrite=True)


def get_store():
    account, key = os.getenv("AZURE_STORAGE_ACCOUNT", "").strip(), os.getenv("AZURE_STORAGE_KEY", "").strip()
    if account and key:
        return _AzureStore(account, key, os.getenv("AZURE_STORAGE_CONTAINER", "").strip() or "public-health-principles-assistant")
    return _LocalStore(os.getenv("AGENT_MEMORY_DIR", "").strip() or "outputs/agent_memory")


class MemoryBackend(BackendProtocol):
    def __init__(self, store, prefix: str = "memories"):
        self.store, self.prefix = store, prefix.strip("/")

    def _key(self, path: str) -> str:
        rel = path.strip("/")
        return f"{self.prefix}/{rel}" if rel else self.prefix

    def _folder(self, path: str) -> str:
        rel = path.strip("/")
        return f"{self.prefix}/{rel}/" if rel else f"{self.prefix}/"

    def seed(self, path: str, content: str) -> None:
        """Create the file from the bundled default only if it doesn't exist yet."""
        if self.store.get(self._key(path)) is None:
            self.store.put(self._key(path), content.encode("utf-8"))

    def sync(self, path: str, content: str) -> None:
        """Code-owned file: make the stored copy match the bundled one (only writes when different)."""
        cur = self.store.get(self._key(path))
        if cur is None or cur.decode("utf-8", errors="replace") != content:
            self.store.put(self._key(path), content.encode("utf-8"))

    def download_files(self, paths: list[str]) -> list[FileDownloadResponse]:
        """Used by deepagents' memory middleware to load AGENTS.md at the start of every run."""
        out = []
        for p in paths:
            data = self.store.get(self._key(p))
            out.append(FileDownloadResponse(path=p, content=data) if data is not None
                       else FileDownloadResponse(path=p, error="file_not_found"))
        return out

    def upload_files(self, files: list[tuple[str, bytes]]) -> list[FileUploadResponse]:
        for p, data in files:
            self.store.put(self._key(p), data)
        return [FileUploadResponse(path=p) for p, _ in files]

    def ls(self, path: str) -> LsResult:
        folder, seen, entries = self._folder(path), set(), []
        for key in self.store.keys(folder):
            seg, _, rest = key[len(folder):].partition("/")
            if not seg:
                continue
            if rest:
                if seg not in seen:
                    seen.add(seg)
                    entries.append(FileInfo(path=f"/{seg}/", is_dir=True, size=0, modified_at=""))
            else:
                entries.append(FileInfo(path=f"/{seg}", is_dir=False, size=0, modified_at=""))
        return LsResult(entries=sorted(entries, key=lambda e: e["path"]))

    def read(self, file_path: str, offset: int = 0, limit: int = 2000) -> ReadResult:
        data = self.store.get(self._key(file_path))
        if data is None:
            return ReadResult(error=f"File '{file_path}' not found")
        content = data.decode("utf-8", errors="replace")
        if msg := check_empty_content(content):
            return ReadResult(file_data=FileData(content=msg, encoding="utf-8"))
        lines = content.splitlines(keepends=True)
        if offset >= len(lines):
            return ReadResult(error=f"Line offset {offset} exceeds file length ({len(lines)} lines)")
        return ReadResult(file_data=FileData(content="".join(lines[offset:offset + limit]), encoding="utf-8"))

    def write(self, file_path: str, content: str) -> WriteResult:
        self.store.put(self._key(file_path), content.encode("utf-8"))      # create OR overwrite
        return WriteResult(path=file_path)

    def edit(self, file_path: str, old_string: str, new_string: str, replace_all: bool = False) -> EditResult:
        data = self.store.get(self._key(file_path))
        if data is None:
            return EditResult(error=f"Error: File '{file_path}' not found")
        result = perform_string_replacement(data.decode("utf-8", errors="replace"), old_string, new_string, replace_all)
        if isinstance(result, str):
            return EditResult(error=result)
        new_content, n = result
        self.store.put(self._key(file_path), new_content.encode("utf-8"))
        return EditResult(path=file_path, occurrences=int(n))

    def glob(self, pattern: str, path: str | None = None) -> GlobResult:
        folder = self._folder(path or "/")
        rels = [k[len(folder):] for k in self.store.keys(folder)]
        return GlobResult(matches=[FileInfo(path=f"/{r}", is_dir=False) for r in sorted(rels) if fnmatch.fnmatch(r, pattern)])

    def grep(self, pattern: str, path: str | None = None, glob: str | None = None) -> GrepResult:
        folder, matches = self._folder(path or "/"), []
        for key in self.store.keys(folder):
            rel = key[len(folder):]
            if glob and not fnmatch.fnmatch(rel, glob):
                continue
            for n, line in enumerate((self.store.get(key) or b"").decode("utf-8", errors="replace").splitlines(), 1):
                if pattern in line:
                    matches.append({"path": f"/{rel}", "line": n, "text": line})
        return GrepResult(matches=matches)
