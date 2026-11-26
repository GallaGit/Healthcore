"""Admin-only catalog and user assignment for role × department axes."""

from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import BaseModel, Field

from services.app.core.access import department_catalog, role_catalog
from services.app.core.database import users_table
from services.app.core.deps import require_roles
from services.app.domain.user_service import (
    UserNotFoundError,
    get_user_by_id,
    list_users,
    update_user,
)
from services.app.models.user import Department, UserPublic, UserRole, UserUpdate

router = APIRouter(prefix="/admin/access", tags=["admin-access"])

_admin = require_roles(UserRole.ADMIN)


class RoleDepartmentAssignment(BaseModel):
    """Independent axes: either field may be omitted without touching the other."""

    role: UserRole | None = None
    department: Department | None = Field(
        default=None,
        description="Set to assign a department; omit to leave unchanged.",
    )
    clear_department: bool = False


@router.get("/roles")
def list_roles(
    _admin_user: UserPublic = Depends(_admin),
) -> list[dict[str, object]]:
    """Capability hierarchy catalog (Admin only)."""
    return role_catalog()


@router.get("/departments")
def list_departments(
    _admin_user: UserPublic = Depends(_admin),
) -> list[dict[str, object]]:
    """Department catalog with module ownership (Admin only)."""
    return department_catalog()


@router.get("/users", response_model=list[UserPublic])
def list_users_for_admin(
    _admin_user: UserPublic = Depends(_admin),
) -> list[UserPublic]:
    """All users with role and department for the admin assignment UI."""
    return list_users()


@router.put("/users/{user_id}", response_model=UserPublic)
def assign_role_and_department(
    user_id: int,
    payload: RoleDepartmentAssignment,
    _admin_user: UserPublic = Depends(_admin),
) -> UserPublic:
    """Update role and/or department independently (Admin only).

    Sending only ``role`` leaves department untouched; sending only
    ``department`` leaves role untouched. ``clear_department=true`` sets
    department to null without changing role.
    """
    try:
        get_user_by_id(user_id)
    except UserNotFoundError:
        raise HTTPException(status_code=404, detail="User not found")

    if (
        payload.role is None
        and payload.department is None
        and not payload.clear_department
    ):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Provide role, department, and/or clear_department",
        )

    try:
        if payload.clear_department:
            users_table.update({"department": None}, doc_ids=[user_id])

        update_kwargs: dict = {}
        if payload.role is not None:
            update_kwargs["role"] = payload.role
        if payload.department is not None and not payload.clear_department:
            update_kwargs["department"] = payload.department

        if update_kwargs:
            return update_user(user_id, UserUpdate(**update_kwargs))
        return get_user_by_id(user_id)
    except UserNotFoundError:
        raise HTTPException(status_code=404, detail="User not found")
    except ValueError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
