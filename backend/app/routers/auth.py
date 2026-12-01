"""Authentication & RBAC verification endpoints (/api/auth/*)."""

from fastapi import APIRouter, Depends, HTTPException, Request, status
from fastapi.security import OAuth2PasswordRequestForm
from sqlalchemy.orm import Session

from app.config import is_demo_mode_enabled
from app.core.dependencies import (
    get_current_user,
    oauth2_scheme,
    require_permission,
)
from app.database import get_db
from app.models.user import User
from app.schemas.auth import (
    AuthModeResponse,
    DemoSessionRequest,
    LoginRequest,
    LogoutResponse,
    RegisterRequest,
    TokenResponse,
    UserProfile,
)
from app.services.auth_service import (
    authenticate_user,
    build_user_profile,
    issue_demo_session,
    logout_user,
    register_user,
)

router = APIRouter(prefix="/api/auth", tags=["Authentication"])


@router.post(
    "/register",
    response_model=UserProfile,
    status_code=status.HTTP_201_CREATED,
    summary="Register a new Data Analyst or Call Agent account",
)
def register(
    payload: RegisterRequest,
    request: Request,
    db: Session = Depends(get_db),
) -> UserProfile:
    """Create a new user account with bcrypt-hashed password (non-admin roles only)."""
    client_ip = request.client.host if request.client else None
    try:
        user = register_user(
            db=db,
            full_name=payload.full_name,
            email=payload.email,
            password=payload.password,
            role_name=payload.role_name,
            ip_address=client_ip,
        )
        return UserProfile(**build_user_profile(user))
    except ValueError as exc:
        msg = str(exc)
        code = status.HTTP_409_CONFLICT if "already registered" in msg else status.HTTP_403_FORBIDDEN
        raise HTTPException(status_code=code, detail=msg) from exc


@router.post(
    "/login",
    response_model=TokenResponse,
    summary="Authenticate with email & password to receive a JWT access token",
)
def login(
    payload: LoginRequest,
    request: Request,
    db: Session = Depends(get_db),
) -> TokenResponse:
    """Validate credentials and return a signed JWT access token."""
    client_ip = request.client.host if request.client else None
    try:
        result = authenticate_user(
            db=db,
            email=payload.email,
            password=payload.password,
            ip_address=client_ip,
        )
        return TokenResponse(**result)
    except PermissionError as exc:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail=str(exc),
            headers={"WWW-Authenticate": "Bearer"},
        ) from exc
    except ValueError as exc:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail=str(exc),
        ) from exc


@router.post(
    "/token",
    response_model=TokenResponse,
    summary="OAuth2 password flow login for Swagger UI Authorize",
)
def login_oauth2_form(
    request: Request,
    form_data: OAuth2PasswordRequestForm = Depends(),
    db: Session = Depends(get_db),
) -> TokenResponse:
    """OAuth2 form-compatible login endpoint (username = email)."""
    client_ip = request.client.host if request.client else None
    try:
        result = authenticate_user(
            db=db,
            email=form_data.username,
            password=form_data.password,
            ip_address=client_ip,
        )
        return TokenResponse(**result)
    except PermissionError as exc:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail=str(exc),
            headers={"WWW-Authenticate": "Bearer"},
        ) from exc
    except ValueError as exc:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail=str(exc),
        ) from exc


@router.get(
    "/me",
    response_model=UserProfile,
    summary="Get current authenticated user profile and permissions",
)
def get_me(current_user: User = Depends(get_current_user)) -> UserProfile:
    """Return the authenticated user's profile, role, and granted permissions."""
    return UserProfile(**build_user_profile(current_user))


@router.post(
    "/logout",
    response_model=LogoutResponse,
    summary="Logout and revoke current JWT access token",
)
def logout(
    request: Request,
    token: str = Depends(oauth2_scheme),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> LogoutResponse:
    """Invalidate the active JWT token and log the logout event."""
    client_ip = request.client.host if request.client else None
    logout_user(db=db, token=token, user=current_user, ip_address=client_ip)
    return LogoutResponse(message="Logged out successfully.")


@router.get(
    "/rbac/analyst-check",
    summary="Verify Data Analyst / Analytics permission",
)
def check_analyst_access(
    current_user: User = Depends(require_permission("analytics.read")),
):
    """Protected endpoint requiring 'analytics.read' permission."""
    return {"status": "success", "role": current_user.role.name, "permission": "analytics.read"}


@router.get(
    "/rbac/admin-check",
    summary="Verify System Administrator permission",
)
def check_admin_access(
    current_user: User = Depends(require_permission("users.create")),
):
    """Protected endpoint requiring 'users.create' permission."""
    return {"status": "success", "role": current_user.role.name, "permission": "users.create"}


@router.get(
    "/rbac/agent-check",
    summary="Verify Call Agent permission",
)
def check_agent_access(
    current_user: User = Depends(require_permission("calls.create_note")),
):
    """Protected endpoint requiring 'calls.create_note' permission."""
    return {"status": "success", "role": current_user.role.name, "permission": "calls.create_note"}


@router.get(
    "/mode",
    response_model=AuthModeResponse,
    summary="Check whether controlled academic demo mode is enabled",
)
def get_auth_mode() -> AuthModeResponse:
    """Expose whether DEMO_MODE is active without leaking any secrets or credentials."""
    return AuthModeResponse(demo_mode=is_demo_mode_enabled())


@router.post(
    "/demo-session",
    response_model=TokenResponse,
    summary="Issue a role-scoped JWT for academic demo workspace switching (requires DEMO_MODE=true)",
)
def start_demo_session(
    payload: DemoSessionRequest,
    request: Request,
    db: Session = Depends(get_db),
) -> TokenResponse:
    """Mint a short-lived JWT for a seeded demo stakeholder when DEMO_MODE=true."""
    client_ip = request.client.host if request.client else None
    try:
        result = issue_demo_session(db=db, role_name=payload.role_name, ip_address=client_ip)
        return TokenResponse(**result)
    except PermissionError as exc:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc
