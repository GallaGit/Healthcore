"""Admin-only role × department catalog and independent assignment."""

from __future__ import annotations

import os
from datetime import datetime, timezone

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

os.environ.setdefault("SECRET_KEY", "admin-access-test-secret")

from services.app.core import deps  # noqa: E402
from services.app.core.access import DEPARTMENT_LABELS, ROLE_LABELS  # noqa: E402
from services.app.domain.user_service import UserNotFoundError  # noqa: E402
from services.app.models.user import Department, UserPublic, UserRole  # noqa: E402
from services.app.routers import admin_access as admin_module  # noqa: E402


def _user(
    *,
    role: UserRole,
    department: Department | None = None,
    user_id: int = 1,
    email: str = "admin@healthcore.example",
) -> UserPublic:
    return UserPublic(
        id=user_id,
        email=email,
        role=role,
        department=department,
        is_active=True,
        created_at=datetime(2026, 1, 1, tzinfo=timezone.utc),
    )


@pytest.fixture
def admin_app():
    application = FastAPI()
    application.include_router(admin_module.router)
    return application


def test_supervisor_cannot_list_roles(admin_app: FastAPI) -> None:
    admin_app.dependency_overrides[deps.get_current_user] = lambda: _user(
        role=UserRole.SUPERVISOR,
        department=Department.CLINICAL_OPERATIONS,
    )
    with TestClient(admin_app) as client:
        response = client.get("/admin/access/roles")
    assert response.status_code == 403


def test_admin_lists_briefing_roles_and_departments(admin_app: FastAPI) -> None:
    admin_app.dependency_overrides[deps.get_current_user] = lambda: _user(
        role=UserRole.ADMIN,
    )
    with TestClient(admin_app) as client:
        roles = client.get("/admin/access/roles")
        depts = client.get("/admin/access/departments")
    assert roles.status_code == 200
    labels = {row["label"] for row in roles.json()}
    assert labels == {"Empleado", "Supervisor", "Admin"}
    assert depts.status_code == 200
    dept_labels = {row["label"] for row in depts.json()}
    assert DEPARTMENT_LABELS[Department.CLINICAL_OPERATIONS] in dept_labels
    assert DEPARTMENT_LABELS[Department.REVENUE_FINANCE] in dept_labels
    assert ROLE_LABELS[UserRole.EMPLOYEE] == "Empleado"


def test_assign_role_without_changing_department(
    admin_app: FastAPI, monkeypatch
) -> None:
    target = _user(
        role=UserRole.EMPLOYEE,
        department=Department.PEOPLE,
        user_id=9,
        email="diane@healthcore.example",
    )
    stored = {9: target}

    def _get(user_id: int) -> UserPublic:
        if user_id not in stored:
            raise UserNotFoundError(f"User {user_id} not found")
        return stored[user_id]

    def _update(user_id: int, payload):
        current = stored[user_id]
        data = payload.model_dump(exclude_unset=True)
        role = data.get("role", current.role)
        department = (
            data["department"] if "department" in data else current.department
        )
        updated = current.model_copy(update={"role": role, "department": department})
        stored[user_id] = updated
        return updated

    monkeypatch.setattr(admin_module, "get_user_by_id", _get)
    monkeypatch.setattr(admin_module, "update_user", _update)

    admin_app.dependency_overrides[deps.get_current_user] = lambda: _user(
        role=UserRole.ADMIN,
    )
    with TestClient(admin_app) as client:
        response = client.put(
            "/admin/access/users/9",
            json={"role": "supervisor"},
        )
    assert response.status_code == 200
    body = response.json()
    assert body["role"] == "supervisor"
    assert body["department"] == "people"


def test_assign_department_without_changing_role(
    admin_app: FastAPI, monkeypatch
) -> None:
    target = _user(
        role=UserRole.SUPERVISOR,
        department=Department.CLINICAL_OPERATIONS,
        user_id=4,
        email="ops@healthcore.example",
    )
    stored = {4: target}

    def _get(user_id: int) -> UserPublic:
        return stored[user_id]

    def _update(user_id: int, payload):
        current = stored[user_id]
        data = payload.model_dump(exclude_unset=True)
        role = data.get("role", current.role)
        department = (
            data["department"] if "department" in data else current.department
        )
        updated = current.model_copy(update={"role": role, "department": department})
        stored[user_id] = updated
        return updated

    monkeypatch.setattr(admin_module, "get_user_by_id", _get)
    monkeypatch.setattr(admin_module, "update_user", _update)

    admin_app.dependency_overrides[deps.get_current_user] = lambda: _user(
        role=UserRole.ADMIN,
    )
    with TestClient(admin_app) as client:
        response = client.put(
            "/admin/access/users/4",
            json={"department": "revenue_finance"},
        )
    assert response.status_code == 200
    body = response.json()
    assert body["role"] == "supervisor"
    assert body["department"] == "revenue_finance"
