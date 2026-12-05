"""Cooperative cancel for async jobs: the API sets a flag in Redis, the worker
checks it between OCR batches and stops cleanly (so it can mark the document
failed and delete the uploaded file -- a hard kill can't do either)."""

import os

import redis

_client = None


class IngestCancelled(Exception):
    pass


def _redis() -> redis.Redis:
    global _client
    if _client is None:
        url = os.getenv("REDIS_BACKEND", "").strip() or "redis://localhost:6379/1"
        _client = redis.Redis.from_url(url)
    return _client


def request_cancel(task_id: str) -> None:
    _redis().set(f"cancel:{task_id}", 1, ex=3600)


def is_cancelled(task_id: str) -> bool:
    return bool(_redis().exists(f"cancel:{task_id}"))
