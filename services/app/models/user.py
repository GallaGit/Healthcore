from enum import Enum
from datetime import datetime
from typing import Literal

from pydantic import BaseModel, EmailStr, Field

from services.app.models.profile import ProfilePublic


class UserRole(str, Enum):
    """Capability axis — what the person may do in the system."""

    EMPLOYEE = "employee"
    SUPERVISOR = "supervisor"
    ADMIN = "admin"


class Department(str, Enum):
    """Data-scope axis — which information concerns the person."""

    CLINICAL_OPERATIONS = "clinical_operations"
    PATIENT_ACCESS = "patient_access"
    REVENUE_FINANCE = "revenue_finance"
    COMPLIANCE = "compliance"
    PEOPLE = "people"
    TECHNOLOGY = "technology"
    EXECUTIVE = "executive"


# Legacy TinyDB / JWT-era role strings → current UserRole values.
LEGACY_ROLE_MAP: dict[str, UserRole] = {
    "user": UserRole.EMPLOYEE,
    "manager": UserRole.SUPERVISOR,
    "employee": UserRole.EMPLOYEE,
    "supervisor": UserRole.SUPERVISOR,
    "admin": UserRole.ADMIN,
}


def normalize_role(raw: object) -> UserRole:
    """Map stored role strings (including legacy) to ``UserRole``."""
    value = getattr(raw, "value", raw)
    key = str(value or "").strip().lower()
    if key in LEGACY_ROLE_MAP:
        return LEGACY_ROLE_MAP[key]
    return UserRole(key)


class UserCreate(BaseModel):
    """Public registration payload. Role/department are never accepted from the client."""

    email: EmailStr
    password: str = Field(min_length=8)
    name: str | None = None
    phone: str | None = None
    address: str | None = None


class UserUpdate(BaseModel):
    email: EmailStr | None = None
    password: str | None = Field(default=None, min_length=8)
    role: UserRole | None = None
    department: Department | None = None
    is_active: bool | None = None


class UserPublic(BaseModel):
    id: int
    email: EmailStr
    is_active: bool
    role: UserRole
    department: Department | None = None
    created_at: datetime


class RegisterResponse(BaseModel):
    """Safe registration confirmation — no email or credentials in the body."""

    id: int
    is_active: bool
    role: UserRole
    department: Department | None = None
    created_at: datetime


class LoginRequest(BaseModel):
    username: EmailStr
    password: str
    grant_type: str = "password"


class TokenResponse(BaseModel):
    access_token: str
    token_type: str = "bearer"


class ClientCredentialsRequest(BaseModel):
    """Service-token grant payload (machine callers only, never humans)."""

    grant_type: Literal["client_credentials"] = "client_credentials"
    client_id: str = Field(min_length=1)
    client_secret: str = Field(min_length=1)
    # RFC 8707 resource indicator; defaults to the API issuer when omitted.
    # The agent passes the MCP resource URL so MCP Auth can enforce `aud`.
    audience: str | None = Field(default=None, max_length=500)


class ServiceTokenResponse(BaseModel):
    """Short-lived service JWT plus its renewal metadata."""

    access_token: str
    token_type: str = "bearer"
    expires_in: int
    scope: str


class AuthMeResponse(BaseModel):
    """Safe session projection for GET /auth/me."""

    email: EmailStr
    role: UserRole
    department: Department | None = None
    profile: ProfilePublic | None = None


class MessageResponse(BaseModel):
    """Generic confirmation body (password flows)."""

    message: str


class DetailResponse(BaseModel):
    """Generic confirmation body (deletes)."""

    detail: str


class ForgotPasswordRequest(BaseModel):
    email: EmailStr


class ResetPasswordRequest(BaseModel):
    token: str
    new_password: str = Field(min_length=8)


class ChangePasswordRequest(BaseModel):
    current_password: str
    new_password: str = Field(min_length=8)
