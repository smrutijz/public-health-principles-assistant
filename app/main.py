import logging

from fastapi import FastAPI

from app.api.v1 import delete, ingest, query, task_status

logging.basicConfig(level=logging.INFO)

app = FastAPI(title="Public Health Principles Assistant")
app.include_router(ingest.router, prefix="/api/v1")
app.include_router(delete.router, prefix="/api/v1")
app.include_router(query.router, prefix="/api/v1")
app.include_router(task_status.router, prefix="/api/v1")


@app.get("/health")
def health():
    return {"status": "ok"}
