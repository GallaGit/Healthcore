"""Celery application shared by the API, workers, and Flower."""

from __future__ import annotations

import os

from celery import Celery


def _celery_redis_url(url: str) -> str:
    """Make a ``rediss://`` (TLS, e.g. Upstash) URL acceptable to Celery.

    Celery refuses a ``rediss://`` result backend without ``ssl_cert_reqs`` and
    the broker would silently fall back to ``CERT_NONE``. Default to
    ``CERT_REQUIRED`` (full certificate validation) unless the URL already
    carries its own value. ``redis://`` URLs are returned untouched. The plain
    ``REDIS_URL`` stays as-is for redis-py consumers (agent memory, SSE).
    """
    if not url.lower().startswith("rediss://"):
        return url
    if "ssl_cert_reqs" in url:
        return url
    separator = "&" if "?" in url else "?"
    return f"{url}{separator}ssl_cert_reqs=CERT_REQUIRED"


def _broker_transport_options() -> dict:
    options: dict = {"visibility_timeout": 3600}
    # Optional: seconds an idle worker blocks per BRPOP (kombu >= 5.6). The
    # default (1 s) means ~2.6M commands/month while idle, far above Upstash's
    # free 500K. A blocking pop still wakes instantly when a task arrives, so a
    # larger value only reduces idle polling, not task latency.
    raw = os.getenv("CELERY_BROKER_POLLING_INTERVAL", "").strip()
    if raw:
        try:
            interval = float(raw)
        except ValueError:
            interval = 0.0
        if interval > 0:
            options["polling_interval"] = interval
    return options


redis_url = _celery_redis_url(os.getenv("REDIS_URL", "redis://redis:6379/0"))

celery_app = Celery(
    "healthcore",
    broker=redis_url,
    backend=redis_url,
    include=[
        "services.app.tasks.reporting",
        "services.app.tasks.rfp_intake",
        "services.app.tasks.rfp_drafting",
        "services.app.tasks.rfp_approval",
    ],
)
celery_app.conf.update(
    task_track_started=True,
    task_serializer="json",
    result_serializer="json",
    accept_content=["json"],
    result_expires=86400,
    timezone="UTC",
    enable_utc=True,
    task_acks_late=True,
    task_reject_on_worker_lost=True,
    worker_prefetch_multiplier=1,
    broker_transport_options=_broker_transport_options(),
    task_soft_time_limit=900,
    task_time_limit=960,
)
