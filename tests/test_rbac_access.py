"""Role × department: capability then scope; explicit 403 (never empty 200)."""

from __future__ import annotations

import os
import sys
import types
from datetime import datetime, timezone
from unittest.mock import MagicMock

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

os.environ.setdefault("SECRET_KEY", "rbac-access-test-secret")

if "pywintypes" not in sys.modules:
    sys.modules["pywintypes"] = types.SimpleNamespace()
sys.modules.setdefault("langchain_mcp_adapters", MagicMock())
sys.modules.setdefault("langchain_mcp_adapters.client", MagicMock())

from services.app.core import deps  # noqa: E402
from services.app.core.access import (  # noqa: E402
    AccessModule,
    department_allows,
    role_at_least,
)
from services.app.core.rate_limit import RateLimitDecision  # noqa: E402
from services.app.models.incident import IncidentSummary  # noqa: E402
from services.app.models.user import Department, UserPublic, UserRole  # noqa: E402
from services.app.routers import agent as agent_module  # noqa: E402
from services.app.routers import incidents as incidents_module  # noqa: E402
from services.app.routers import inventory as inventory_module  # noqa: E402
from services.app.routers import suppliers as suppliers_module  # noqa: E402
from services.app.routers import telemetry as telemetry_module  # noqa: E402


def _user(
    *,
    role: UserRole,
    department: Department | None = None,
    user_id: int = 1,
    email: str = "rbac@healthcore.example",
) -> UserPublic:
    return UserPublic(
        id=user_id,
        email=email,
        role=role,
        department=department,
        is_active=True,
        created_at=datetime(2026, 1, 1, tzinfo=timezone.utc),
    )


def test_role_hierarchy_ranks() -> None:
    emp = _user(role=UserRole.EMPLOYEE)
    sup = _user(role=UserRole.SUPERVISOR)
    adm = _user(role=UserRole.ADMIN)
    assert role_at_least(emp, UserRole.EMPLOYEE)
    assert not role_at_least(emp, UserRole.SUPERVISOR)
    assert role_at_least(sup, UserRole.SUPERVISOR)
    assert role_at_least(adm, UserRole.ADMIN)


def test_department_independent_of_role() -> None:
    """Changing department alone never grants Admin capabilities."""
    finance_sup = _user(
        role=UserRole.SUPERVISOR,
        department=Department.REVENUE_FINANCE,
    )
    assert department_allows(finance_sup, AccessModule.INVENTORY)
    assert not department_allows(finance_sup, AccessModule.INCIDENTS)
    assert not role_at_least(finance_sup, UserRole.ADMIN)


def test_employee_telemetry_forbidden() -> None:
    application = FastAPI()
    application.include_router(telemetry_module.router)

    def _fake_db():
        yield MagicMock()

    application.dependency_overrides[telemetry_module.get_telemetry_db] = _fake_db
    application.dependency_overrides[deps.get_current_user] = lambda: _user(
        role=UserRole.EMPLOYEE,
        department=Department.TECHNOLOGY,
    )
    with TestClient(application) as client:
        response = client.get("/telemetry/report")
    assert response.status_code == 403
    assert "permissions" in response.json()["detail"].lower()


def test_admin_telemetry_allowed(monkeypatch) -> None:
    application = FastAPI()
    application.include_router(telemetry_module.router)

    def _fake_db():
        yield MagicMock()

    application.dependency_overrides[telemetry_module.get_telemetry_db] = _fake_db
    application.dependency_overrides[deps.get_current_user] = lambda: _user(
        role=UserRole.ADMIN,
    )

    cached = {
        "period": {"from": "2026-01-01T00:00:00+00:00", "to": "2026-01-08T00:00:00+00:00"},
        "metrics": {
            "events_per_day": [],
            "error_rate_by_type": [],
            "avg_latency_by_path": [],
            "auth_failure_rate": [],
        },
    }
    monkeypatch.setattr(
        telemetry_module.telemetry_report_cache,
        "get",
        lambda _key: cached,
    )
    with TestClient(application) as client:
        response = client.get("/telemetry/report")
    assert response.status_code == 200


def test_employee_inventory_detail_forbidden() -> None:
    application = FastAPI()
    application.include_router(inventory_module.router)
    application.dependency_overrides[deps.get_current_user] = lambda: _user(
        role=UserRole.EMPLOYEE,
        department=Department.CLINICAL_OPERATIONS,
    )

    def _fake_db():
        yield MagicMock()

    application.dependency_overrides[inventory_module.get_db] = _fake_db
    with TestClient(application) as client:
        response = client.get("/inventory/orders")
    assert response.status_code == 403
    assert response.json()["detail"] == "Not enough permissions"


def test_revenue_supervisor_inventory_ok_incidents_forbidden(monkeypatch) -> None:
    finance = _user(
        role=UserRole.SUPERVISOR,
        department=Department.REVENUE_FINANCE,
    )
    application = FastAPI()
    application.include_router(inventory_module.router)
    application.include_router(incidents_module.router)
    application.dependency_overrides[deps.get_current_user] = lambda: finance

    def _fake_db():
        yield MagicMock()

    application.dependency_overrides[inventory_module.get_db] = _fake_db
    monkeypatch.setattr(
        "services.app.domain.inventory_service.list_orders",
        lambda _session: [],
    )

    with TestClient(application) as client:
        inv = client.get("/inventory/orders")
        assert inv.status_code == 200
        assert inv.json() == []

        summary = client.get("/api/incidents/summary")
        assert summary.status_code == 403
        assert "department" in summary.json()["detail"].lower()


def test_clinical_supervisor_incidents_ok_suppliers_forbidden(monkeypatch) -> None:
    clinical = _user(
        role=UserRole.SUPERVISOR,
        department=Department.CLINICAL_OPERATIONS,
    )
    application = FastAPI()
    application.include_router(incidents_module.router)
    application.include_router(suppliers_module.router)
    application.dependency_overrides[deps.get_current_user] = lambda: clinical

    monkeypatch.setattr(
        "services.app.domain.incident_manager_service.get_incident_summary",
        lambda: IncidentSummary(
            total=0,
            by_status={},
            by_category={},
            by_origin={},
            by_branch={},
        ),
    )
    with TestClient(application) as client:
        ok = client.get("/api/incidents/summary")
        assert ok.status_code == 200
        denied = client.get("/suppliers")
        assert denied.status_code == 403
        assert "department" in denied.json()["detail"].lower()


def test_any_role_may_call_agent_query(monkeypatch) -> None:
    application = FastAPI()
    application.include_router(agent_module.router)
    application.dependency_overrides[deps.get_current_user] = lambda: _user(
        role=UserRole.EMPLOYEE,
        department=Department.PEOPLE,
    )

    monkeypatch.setattr(
        agent_module,
        "run_agent",
        lambda question, session_id=None: {
            "answer": "ok",
            "memory_proposal_pending": False,
        },
    )
    monkeypatch.setattr(
        agent_module,
        "check_agent_query_rate",
        lambda _key: RateLimitDecision(
            allowed=True,
            limit=20,
            window_seconds=60,
            retry_after_seconds=0,
        ),
    )

    with TestClient(application) as client:
        response = client.post("/agent/query", json={"question": "hello"})
    assert response.status_code == 200
    assert response.json()["answer"] == "ok"
