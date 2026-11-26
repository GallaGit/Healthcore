from datetime import datetime, timezone
from tinydb import Query

from services.app.core.database import users_table, profiles_table
from services.app.core.security import hash_password
from services.app.models.user import (
    Department,
    UserCreate,
    UserPublic,
    UserRole,
    UserUpdate,
    normalize_role,
)
from services.app.core.security import verify_password, create_access_token


def _parse_department(raw: object) -> Department | None:
    if raw is None or raw == "":
        return None
    value = getattr(raw, "value", raw)
    return Department(str(value))


def create_user(payload: UserCreate) -> UserPublic:
    User = Query()
    if users_table.search(User.email == str(payload.email)):
        raise ValueError("Email already registered")
    user_doc = {
        "email": str(payload.email),
        "hashed_password": hash_password(payload.password),
        "is_active": True,
        "role": UserRole.EMPLOYEE.value,
        "department": None,
        "created_at": datetime.now(timezone.utc).isoformat(),
    }
    user_id = users_table.insert(user_doc)

    profiles_table.insert({
        "user_id": user_id,
        "name": payload.name,
        "phone": payload.phone,
        "address": payload.address,
    })

    stored = users_table.get(doc_id=user_id)
    return UserPublic(
        id=user_id,
        email=stored["email"],
        is_active=stored["is_active"],
        role=normalize_role(stored["role"]),
        department=_parse_department(stored.get("department")),
        created_at=stored["created_at"],
    )


class UserNotFoundError(LookupError):
    """Raised when a user id/email does not exist in TinyDB."""


def _doc_to_public(doc) -> UserPublic:
    return UserPublic(
        id=doc.doc_id,
        email=doc["email"],
        is_active=doc["is_active"],
        role=normalize_role(doc["role"]),
        department=_parse_department(doc.get("department")),
        created_at=doc["created_at"],
    )


def get_user_by_id(user_id: int) -> UserPublic:
    doc = users_table.get(doc_id=user_id)
    if doc is None:
        raise UserNotFoundError(f"User {user_id} not found")
    return _doc_to_public(doc)


def get_user_by_email(email: str) -> dict | None:
    """Returns the raw TinyDB doc (includes hashed_password) or None.
    Login needs the hash; public endpoints should use UserPublic helpers.
    """
    User = Query()
    rows = users_table.search(User.email == email)
    return rows[0] if rows else None


def list_users() -> list[UserPublic]:
    """Return all users without password hashes."""
    return [_doc_to_public(doc) for doc in users_table.all()]


def update_user(user_id: int, payload: UserUpdate) -> UserPublic:
    doc = users_table.get(doc_id=user_id)
    if doc is None:
        raise UserNotFoundError(f"User {user_id} not found")
    changes = payload.model_dump(exclude_unset=True)
    if "password" in changes:
        plain = changes.pop("password")
        if plain is not None:
            changes["hashed_password"] = hash_password(plain)
    if "email" in changes and changes["email"] is not None:
        changes["email"] = str(changes["email"])
        User = Query()
        clashes = users_table.search(User.email == changes["email"])
        if any(row.doc_id != user_id for row in clashes):
            raise ValueError("Email already registered")
    if "role" in changes and changes["role"] is not None:
        role = changes["role"]
        changes["role"] = role.value if hasattr(role, "value") else role
    if "department" in changes and changes["department"] is not None:
        dept = changes["department"]
        changes["department"] = dept.value if hasattr(dept, "value") else dept
    if changes:
        users_table.update(changes, doc_ids=[user_id])
    updated = users_table.get(doc_id=user_id)
    return _doc_to_public(updated)


def delete_user(user_id: int) -> None:
    doc = users_table.get(doc_id=user_id)
    if doc is None:
        raise UserNotFoundError(f"User {user_id} not found")

    Profile = Query()
    profiles_table.remove(Profile.user_id == user_id)
    users_table.remove(doc_ids=[user_id])


class InvalidCredentialsError(Exception):
    """Raised when login email/password are invalid."""


def authenticate_user(email: str, password: str) -> str:
    """Return a JWT access token or raise InvalidCredentialsError."""
    doc = get_user_by_email(email)
    if doc is None:
        raise InvalidCredentialsError("Invalid email or password")

    if not verify_password(password, doc["hashed_password"]):
        raise InvalidCredentialsError("Invalid email or password")

    if not doc.get("is_active", True):
        raise InvalidCredentialsError("Invalid email or password")

    return create_access_token(doc.doc_id)
