"""CORS configuration read from the environment.

Defaults keep the local Docker Compose / dev setup unchanged (the two UIs on
``localhost``/``127.0.0.1`` ports 3000 and 3001). Production deployments set:

* ``CORS_ORIGINS`` — comma-separated exact origins, e.g.
  ``https://healthcore.vercel.app,https://app.example.com``. When set it
  *replaces* the localhost defaults.
* ``CORS_ORIGIN_REGEX`` — optional full-match regex for dynamic origins such as
  Vercel preview URLs, e.g. ``https://healthcore-[a-z0-9-]+\\.vercel\\.app``.

A bare ``*`` is ignored on purpose: the API uses credentials, and a wildcard
origin would defeat the browser's same-origin protection (OWASP A05).
"""

from __future__ import annotations

import logging
import os
import re

logger = logging.getLogger(__name__)

DEFAULT_CORS_ORIGINS: tuple[str, ...] = (
    "http://localhost:3000",
    "http://127.0.0.1:3000",
    "http://localhost:3001",
    "http://127.0.0.1:3001",
)


def cors_allow_origins() -> list[str]:
    """Exact allowed origins: ``CORS_ORIGINS`` if set, else the local defaults."""
    raw = os.getenv("CORS_ORIGINS", "").strip()
    if not raw:
        return list(DEFAULT_CORS_ORIGINS)
    origins: list[str] = []
    for item in raw.split(","):
        origin = item.strip().rstrip("/")
        if not origin:
            continue
        if origin == "*":
            logger.warning("CORS_ORIGINS contains '*': ignored (credentials in use)")
            continue
        if origin not in origins:
            origins.append(origin)
    if not origins:
        logger.warning("CORS_ORIGINS had no usable origin; using local defaults")
        return list(DEFAULT_CORS_ORIGINS)
    return origins


def cors_allow_origin_regex() -> str | None:
    """Optional regex for dynamic origins (Vercel previews); invalid = ignored."""
    raw = os.getenv("CORS_ORIGIN_REGEX", "").strip()
    if not raw:
        return None
    try:
        re.compile(raw)
    except re.error:
        logger.warning("CORS_ORIGIN_REGEX is not a valid regex: ignored")
        return None
    return raw
