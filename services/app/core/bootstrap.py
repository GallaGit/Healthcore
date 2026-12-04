"""Opt-in, env-driven startup seeding for hosts with an ephemeral disk.

The auth store (users, profiles, service clients), the supplier directory and
the incident manager live in TinyDB files under ``data/process/`` (see
``core/database.py``). On free hosts (Render, Hugging Face Spaces, ...) that
disk is wiped on every restart/sleep, so nothing created at runtime survives.
These helpers recreate the minimum needed to log in again. Everything is
**off unless the variables are set** and no credential is ever hard-coded:

* ``BOOTSTRAP_ADMIN_EMAIL`` + ``BOOTSTRAP_ADMIN_PASSWORD`` (min 8 chars) —
  create (or re-promote) this user as ``admin``. An existing user keeps the
  password it already has; only role/active flag are enforced. Optional
  ``BOOTSTRAP_ADMIN_NAME``.
* ``BOOTSTRAP_SEED_DEMO_DATA=true`` — re-seed the supplier directory and the
  historical incidents (both idempotent; same data as ``seed`` /
  ``seed-incidents``).

Service clients (agent / MCP identities) are handled separately by
``SERVICE_CLIENTS_FROM_ENV`` in ``core/service_identity.py``.
"""

from __future__ import annotations

import logging
import os

from pydantic import ValidationError

logger = logging.getLogger(__name__)

MIN_PASSWORD_LENGTH = 8


def _truthy(name: str) -> bool:
    return os.getenv(name, "").strip().lower() in {"1", "true", "yes"}


def bootstrap_admin_from_env() -> str | None:
    """Ensure the env-defined admin exists. Returns the action taken, if any.

    Returns ``"created"``, ``"updated"`` (role/active fixed), ``"unchanged"``
    or ``None`` when the feature is not configured / the config is invalid.
    The password is never logged.
    """
    email = os.getenv("BOOTSTRAP_ADMIN_EMAIL", "").strip()
    password = os.getenv("BOOTSTRAP_ADMIN_PASSWORD", "")
    if not email and not password:
        return None
    if not email or not password:
        logger.warning(
            "Admin bootstrap skipped: set both BOOTSTRAP_ADMIN_EMAIL and "
            "BOOTSTRAP_ADMIN_PASSWORD"
        )
        return None
    if len(password) < MIN_PASSWORD_LENGTH:
        logger.warning(
            "Admin bootstrap skipped: BOOTSTRAP_ADMIN_PASSWORD must have at "
            "least %d characters",
            MIN_PASSWORD_LENGTH,
        )
        return None

    from services.app.domain import user_service
    from services.app.models.user import UserCreate, UserRole, UserUpdate

    existing = user_service.get_user_by_email(email)
    if existing is None:
        try:
            payload = UserCreate(
                email=email,
                password=password,
                name=os.getenv("BOOTSTRAP_ADMIN_NAME", "").strip() or None,
            )
        except ValidationError:
            logger.warning("Admin bootstrap skipped: BOOTSTRAP_ADMIN_EMAIL is invalid")
            return None
        created = user_service.create_user(payload)
        user_service.update_user(created.id, UserUpdate(role=UserRole.ADMIN))
        logger.info("Bootstrap admin created (id=%s)", created.id)
        return "created"

    changes: dict = {}
    if existing.get("role") != UserRole.ADMIN.value:
        changes["role"] = UserRole.ADMIN
    if existing.get("is_active") is False:
        changes["is_active"] = True
    if not changes:
        return "unchanged"
    user_service.update_user(existing.doc_id, UserUpdate(**changes))
    logger.info("Bootstrap admin updated (id=%s)", existing.doc_id)
    return "updated"


def bootstrap_demo_data_from_env() -> bool:
    """Seed suppliers + incidents when ``BOOTSTRAP_SEED_DEMO_DATA`` is true."""
    if not _truthy("BOOTSTRAP_SEED_DEMO_DATA"):
        return False
    from scripts.seed_incidents import run_seed as seed_incidents
    from services.app.core.seed import run_seed as seed_suppliers

    seed_suppliers()
    seed_incidents()
    return True


def run_bootstrap_from_env() -> None:
    """Run every opt-in bootstrap step; one failure never blocks the others."""
    for step in (bootstrap_admin_from_env, bootstrap_demo_data_from_env):
        try:
            step()
        except Exception:
            logger.exception("Bootstrap step %s failed", step.__name__)
