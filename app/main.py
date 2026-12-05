import logging

from fastapi import FastAPI

from app.api.v1 import delete, ingest, query, task_status

logging.basicConfig(level=logging.INFO)

app = FastAPI(
    title="Public Health Principles Assistant",
    version="1.0.0",
    description="\n\n".join([
        "Grounded Q&A over the book *Principles of Public Health* (OCR, hybrid retrieval, deepagents).",
        "**Author:** Smruti (Sam) Satpathy · [smrutijz@hotmail.com](mailto:smrutijz@hotmail.com)",
        "**Source:** [github.com/smrutijz/public-health-principles-assistant]"
        "(https://github.com/smrutijz/public-health-principles-assistant)",
        "**Docker images:**\n"
        "\n- API: [smrutijz/public-health-principles-assistant]"
        "(https://hub.docker.com/r/smrutijz/public-health-principles-assistant)"
        "\n- UI: [smrutijz/public-health-principles-assistant-ui]"
        "(https://hub.docker.com/r/smrutijz/public-health-principles-assistant-ui)",
    ]),
    contact={"name": "Smruti (Sam) Satpathy", "email": "smrutijz@hotmail.com"},
)
app.include_router(ingest.router, prefix="/api/v1")
app.include_router(delete.router, prefix="/api/v1")
app.include_router(query.router, prefix="/api/v1")
app.include_router(task_status.router, prefix="/api/v1")


@app.get("/", tags=["Info"])
def root():
    return {
        "service": "Public Health Principles Assistant API",
        "status": "running",
        "endpoints": {"health": "/health", "docs": "/docs", "query-sync": "/api/v1/query-sync",
                      "query-stream": "/api/v1/query-stream", "query (async)": "/api/v1/query"},
        "contact": {"name": "Smruti (Sam) Satpathy", "email": "smrutijz@hotmail.com"},
        "github": "https://github.com/smrutijz/public-health-principles-assistant",
        "docker": {"api": "smrutijz/public-health-principles-assistant",
                   "ui": "smrutijz/public-health-principles-assistant-ui"},
    }


@app.get("/health")
def health():
    return {"status": "ok"}
