"""Password hashing (bcrypt) and JWT token creation/validation."""

import os
import uuid
from datetime import datetime, timedelta, timezone
from typing import Any, Dict, Optional, Set

import bcrypt
from jose import JWTError, jwt

# Environment-driven security settings (never hardcode production secrets)
SECRET_KEY = os.getenv("SECRET_KEY", "dev-only-insecure-secret-change-in-env")
JWT_ALGORITHM = os.getenv("JWT_ALGORITHM", "HS256")
ACCESS_TOKEN_EXPIRE_MINUTES = int(os.getenv("ACCESS_TOKEN_EXPIRE_MINUTES", "60"))

# In-memory token revocation set (stores JWT 'jti' values on logout)
_REVOKED_JTIS: Set[str] = set()


def hash_password(plain_password: str) -> str:
    """Hash a plain-text password using bcrypt with a generated salt."""
    password_bytes = plain_password.encode("utf-8")
    salt = bcrypt.gensalt()
    return bcrypt.hashpw(password_bytes, salt).decode("utf-8")


def verify_password(plain_password: str, hashed_password: str) -> bool:
    """Verify a plain-text password against a stored bcrypt hash."""
    if not plain_password or not hashed_password:
        return False
    return bcrypt.checkpw(
        plain_password.encode("utf-8"),
        hashed_password.encode("utf-8"),
    )


def create_access_token(
    subject: str,
    role_name: str,
    expires_delta: Optional[timedelta] = None,
) -> str:
    """Create a signed JWT access token with expiration and unique jti."""
    now = datetime.now(timezone.utc)
    expire = now + (expires_delta or timedelta(minutes=ACCESS_TOKEN_EXPIRE_MINUTES))
    payload: Dict[str, Any] = {
        "sub": subject,
        "role": role_name,
        "jti": str(uuid.uuid4()),
        "iat": now,
        "exp": expire,
    }
    return jwt.encode(payload, SECRET_KEY, algorithm=JWT_ALGORITHM)


def decode_access_token(token: str) -> Dict[str, Any]:
    """Decode and validate a JWT access token, checking signature, expiry, and revocation."""
    try:
        payload = jwt.decode(token, SECRET_KEY, algorithms=[JWT_ALGORITHM])
    except JWTError as exc:
        raise ValueError(f"Invalid or expired token: {str(exc)}") from exc

    jti = payload.get("jti")
    if jti and jti in _REVOKED_JTIS:
        raise ValueError("Token has been revoked (user logged out).")

    return payload


def revoke_access_token(token: str) -> None:
    """Revoke a valid JWT access token by recording its jti."""
    try:
        payload = jwt.decode(token, SECRET_KEY, algorithms=[JWT_ALGORITHM])
        jti = payload.get("jti")
        if jti:
            _REVOKED_JTIS.add(jti)
    except JWTError:
        pass
