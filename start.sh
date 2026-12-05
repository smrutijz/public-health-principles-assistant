#!/bin/bash
# Production entrypoint: Celery worker (background) + FastAPI (foreground) in ONE container.
# Redis is NOT started here -- it is a sidecar (REDIS_BROKER/REDIS_BACKEND -> localhost:6379).
# If either process exits, the container exits so Azure App Service restarts it.
set -u

celery -A app.celery_app worker -l info --concurrency=2 &
WORKER=$!
uvicorn app.main:app --host 0.0.0.0 --port "${PORT:-8000}" &
API=$!

trap 'kill "$WORKER" "$API" 2>/dev/null; wait' TERM INT
wait -n
CODE=$?
echo "A process exited (code $CODE); stopping container." >&2
kill "$WORKER" "$API" 2>/dev/null
wait
exit "$CODE"
