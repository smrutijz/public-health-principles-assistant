FROM python:3.12-slim

COPY --from=ghcr.io/astral-sh/uv:latest /uv /usr/local/bin/uv

WORKDIR /app

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    UV_LINK_MODE=copy \
    PATH="/app/.venv/bin:$PATH"

RUN apt-get update && apt-get install -y --no-install-recommends curl \
    && rm -rf /var/lib/apt/lists/*

# Dependencies first, so code changes don't reinstall them.
COPY pyproject.toml uv.lock ./
RUN uv sync --frozen --no-dev

COPY app ./app
COPY start.sh ./start.sh

# /data/uploads and /data/ocr_cache are volumes shared by the API and the worker.
RUN useradd --create-home --uid 1000 appuser \
    && mkdir -p /data/uploads /data/ocr_cache \
    && sed -i 's/\r$//' /app/start.sh && chmod +x /app/start.sh \
    && chown -R appuser:appuser /app /data
USER appuser

EXPOSE 8000

# API + Celery worker in one container (Redis = sidecar). Local compose uses Dockerfile.dev instead.
CMD ["bash", "/app/start.sh"]
