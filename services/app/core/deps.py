import os

from fastapi import Depends, HTTPException, Request, status
from fastapi.security import OAuth2PasswordBearer
from jose import JWTError

from services.app.core.access import (
    AccessModule,
    department_allows,
    role_at_least,
)
from services.app.core.security import decode_token_claims
from services.app.core.service_identity import (
    ServicePrincipal,
    ServiceTokenError,
    is_service_claims,
    service_principal_from_claims,
)
from services.app.domain.user_service import get_user_by_id, UserNotFoundError
from services.app.models.user import UserPublic, UserRole

# Le dice a /docs dónde está el login (para el botón Authorize)
oauth2_scheme = OAuth2PasswordBearer(tokenUrl="/auth/login")

_STAFF_ROLES = frozenset({UserRole.ADMIN, UserRole.SUPERVISOR})


def public_registration_allowed() -> bool:
    """Open signup is allowed unless explicitly disabled (prod should disable)."""
    return os.getenv("ALLOW_PUBLIC_REGISTRATION", "true").strip().lower() in {
        "1",
        "true",
        "yes",
    }


def get_current_user(
    request: Request,
    token: str = Depends(oauth2_scheme),
) -> UserPublic:
    credentials_exception = HTTPException(
        status_code=status.HTTP_401_UNAUTHORIZED,
        detail="Could not validate credentials",
        headers={"WWW-Authenticate": "Bearer"},
    )
    try:
        claims = decode_token_claims(token)
        if is_service_claims(claims):
            # Fail closed: service tokens are only accepted by the scoped
            # read-only tool routes (get_reader_principal / require_scope).
            raise credentials_exception
        user_id = int(claims.get("sub") or "")
    except (JWTError, ValueError, TypeError):
        raise credentials_exception

    try:
        user = get_user_by_id(user_id)
    except UserNotFoundError:
        raise credentials_exception

    # Audit attribution: human principal in the api.timing log line.
    request.state.principal = f"user:{user.id}"
    return user


def require_capability(minimum: UserRole):
    """Dependency factory: caller's role must meet the capability hierarchy."""

    def _dependency(
        current_user: UserPublic = Depends(get_current_user),
    ) -> UserPublic:
        if not role_at_least(current_user, minimum):
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Not enough permissions",
            )
        return current_user

    return _dependency


def require_department_scope(module: AccessModule):
    """Dependency factory: caller's department must own ``module`` data.

    Admins bypass. Capability is *not* checked here — compose with
    ``require_capability`` or ``require_module_access``.
    """

    def _dependency(
        current_user: UserPublic = Depends(get_current_user),
    ) -> UserPublic:
        if not department_allows(current_user, module):
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Not authorized for this department data",
            )
        return current_user

    return _dependency


def require_human_module_access(
    module: AccessModule,
    *,
    min_role: UserRole = UserRole.SUPERVISOR,
):
    """Human-only: capability then department (explicit 403 on either failure)."""

    def _dependency(
        current_user: UserPublic = Depends(get_current_user),
    ) -> UserPublic:
        if not role_at_least(current_user, min_role):
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Not enough permissions",
            )
        if not department_allows(current_user, module):
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Not authorized for this department data",
            )
        return current_user

    return _dependency


def require_module_access(
    module: AccessModule,
    *,
    min_role: UserRole = UserRole.SUPERVISOR,
    service_scope: str | None = None,
):
    """Capability then department for humans; optional scope for services.

    Evaluation order for humans: authenticate → role → department.
    Failures are explicit 403s (never empty 200 payloads).
    """

    def _dependency(
        request: Request,
        token: str = Depends(oauth2_scheme),
    ) -> UserPublic | ServicePrincipal:
        credentials_exception = HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Could not validate credentials",
            headers={"WWW-Authenticate": "Bearer"},
        )
        try:
            claims = decode_token_claims(token)
        except JWTError:
            raise credentials_exception

        if is_service_claims(claims):
            if service_scope is None:
                raise credentials_exception
            try:
                principal = service_principal_from_claims(claims)
            except ServiceTokenError:
                raise credentials_exception
            if service_scope not in principal.scopes:
                raise HTTPException(
                    status_code=status.HTTP_403_FORBIDDEN,
                    detail="Insufficient scope",
                )
            request.state.principal = principal.name
            return principal

        try:
            user_id = int(claims.get("sub") or "")
        except (TypeError, ValueError):
            raise credentials_exception
        try:
            user = get_user_by_id(user_id)
        except UserNotFoundError:
            raise credentials_exception

        request.state.principal = f"user:{user.id}"
        if not role_at_least(user, min_role):
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Not enough permissions",
            )
        if not department_allows(user, module):
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Not authorized for this department data",
            )
        return user

    return _dependency


def require_roles(*roles: UserRole):
    """Dependency factory: caller must have one of ``roles``."""

    allowed = frozenset(roles)

    def _dependency(
        current_user: UserPublic = Depends(get_current_user),
    ) -> UserPublic:
        if current_user.role not in allowed:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Not enough permissions",
            )
        return current_user

    return _dependency


def require_staff_user(
    current_user: UserPublic = Depends(get_current_user),
) -> UserPublic:
    """Supervisors and admins only (staff-facing surfaces)."""
    if current_user.role not in _STAFF_ROLES:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Staff role required",
        )
    return current_user


def get_reader_principal(
    request: Request,
    token: str = Depends(oauth2_scheme),
) -> UserPublic | ServicePrincipal:
    """Authenticated reader for tool routes: human user or service principal."""
    credentials_exception = HTTPException(
        status_code=status.HTTP_401_UNAUTHORIZED,
        detail="Could not validate credentials",
        headers={"WWW-Authenticate": "Bearer"},
    )
    try:
        claims = decode_token_claims(token)
    except JWTError:
        raise credentials_exception

    if is_service_claims(claims):
        try:
            principal = service_principal_from_claims(claims)
        except ServiceTokenError:
            raise credentials_exception
        request.state.principal = principal.name
        return principal

    try:
        user_id = int(claims.get("sub") or "")
    except (TypeError, ValueError):
        raise credentials_exception
    try:
        user = get_user_by_id(user_id)
    except UserNotFoundError:
        raise credentials_exception

    request.state.principal = f"user:{user.id}"
    return user


def require_scope(scope: str):
    """Dependency factory for routes readable by humans always, services by scope.

    Service principals need ``scope`` in their grant (e.g. ``incidents:read``);
    human users keep their existing access unchanged at this layer — compose
    with ``require_module_access`` when role×department must apply.
    """

    def _dependency(
        principal: UserPublic | ServicePrincipal = Depends(get_reader_principal),
    ) -> UserPublic | ServicePrincipal:
        if isinstance(principal, ServicePrincipal) and scope not in principal.scopes:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Insufficient scope",
            )
        return principal

    return _dependency


def require_self_or_admin(current_user: UserPublic, user_id: int) -> None:
    """Raise 403 unless the caller is the target user or an admin."""
    if current_user.id != user_id and current_user.role != UserRole.ADMIN:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Not enough permissions",
        )
