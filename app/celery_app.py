import os

from celery import Celery
from dotenv import load_dotenv

load_dotenv()

celery_main = Celery(
    "public-health-assistant",
    broker=os.getenv("REDIS_BROKER", "redis://localhost:6379/0"),
    backend=os.getenv("REDIS_BACKEND", "redis://localhost:6379/1"),
    include=["app.services.ingest", "app.services.delete", "app.services.harness"],
)

celery_main.conf.task_track_started = True
