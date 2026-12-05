"""
Key/value cache for OCR batch results.

Backend is chosen from env vars (same names as extraction-deepagent):
  * AZURE_STORAGE_ACCOUNT + AZURE_STORAGE_KEY (+ AZURE_STORAGE_CONTAINER) -> Azure Blob
  * otherwise -> local folder OCR_CACHE_DIR (default outputs/ocr_cache)

Blob is the better choice once deployed: the cache survives container/VM
rebuilds and is shared by the API and every worker.
"""

from __future__ import annotations

import os
from pathlib import Path

from dotenv import load_dotenv

load_dotenv()

BLOB_PREFIX = "ocr_cache/"


class LocalCache:
    def __init__(self, folder: str):
        self.folder = Path(folder)

    def get(self, key: str) -> str | None:
        f = self.folder / f"{key}.json"
        return f.read_text(encoding="utf-8") if f.exists() else None

    def put(self, key: str, text: str) -> None:
        self.folder.mkdir(parents=True, exist_ok=True)
        tmp = self.folder / f"{key}.tmp"
        tmp.write_text(text, encoding="utf-8")
        tmp.replace(self.folder / f"{key}.json")


class BlobCache:
    def __init__(self, account: str, key: str, container: str):
        from azure.storage.blob import BlobServiceClient
        conn = (f"DefaultEndpointsProtocol=https;AccountName={account};"
                f"AccountKey={key};EndpointSuffix=core.windows.net")
        self.container = BlobServiceClient.from_connection_string(conn).get_container_client(container)

    def get(self, key: str) -> str | None:
        from azure.core.exceptions import ResourceNotFoundError
        try:
            return self.container.download_blob(f"{BLOB_PREFIX}{key}.json").readall().decode("utf-8")
        except ResourceNotFoundError:
            return None

    def put(self, key: str, text: str) -> None:
        self.container.upload_blob(f"{BLOB_PREFIX}{key}.json", text.encode("utf-8"), overwrite=True)


def get_cache() -> LocalCache | BlobCache:
    account = os.getenv("AZURE_STORAGE_ACCOUNT", "").strip()
    key = os.getenv("AZURE_STORAGE_KEY", "").strip()
    if account and key:
        return BlobCache(account, key, os.getenv("AZURE_STORAGE_CONTAINER", "").strip() or "public-health-principles-assistant")
    return LocalCache(os.getenv("OCR_CACHE_DIR", "").strip() or "outputs/ocr_cache")
