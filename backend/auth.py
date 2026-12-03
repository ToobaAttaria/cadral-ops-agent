import uuid
from datetime import datetime, timedelta, timezone

import bcrypt
import jwt
from fastapi import Depends, HTTPException, Request, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy import func, select
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from backend.config import settings
from backend.db.database import SessionLocal, get_db
from backend.db.models import User, utc_now


JWT_ALGORITHM = "HS256"
JWT_ISSUER = "cadral-ops-agent"
AUTH_COOKIE_NAME = "cadral_access_token"
bearer_scheme = HTTPBearer(auto_error=False)
class AuthenticationConfigurationError(RuntimeError):
    pass


def seed_operator_users(session_factory=SessionLocal) -> int:
    configured = (
        ("admin", settings.admin_email, settings.admin_password, "Cadral Admin"),
        ("agent", settings.agent_email, settings.agent_password, "Cadral Agent"),
    )
    normalized_emails = [
        email.strip().lower()
        for email, password in (
            (settings.admin_email, settings.admin_password),
            (settings.agent_email, settings.agent_password),
        )
        if email.strip() and password
    ]
    if len(set(normalized_emails)) != len(normalized_emails):
        raise ValueError("Admin and agent accounts must use distinct email addresses.")

    db = session_factory()
    created = 0
    try:
        for role, configured_email, password, display_name in configured:
            email = configured_email.strip().lower()
            if not email and not password:
                continue
            if not email or not password:
                raise ValueError(
                    f"Both {role.upper()}_EMAIL and {role.upper()}_PASSWORD must be configured."
                )
            encoded_password = password.encode("utf-8")
            if len(encoded_password) > 72:
                raise ValueError(
                    f"{role.upper()}_PASSWORD must not exceed 72 UTF-8 bytes."
                )

            user = db.scalar(
                select(User).where(func.lower(User.email) == email)
            )
            now = utc_now()
            if user is None:
                user = User(
                    id=str(uuid.uuid4()),
                    email=email,
                    password_hash="",
                    role=role,
                    display_name=display_name,
                    is_active=True,
                    created_at=now,
                    updated_at=now,
                )
                db.add(user)
                created += 1
            user.email = email
            user.password_hash = bcrypt.hashpw(
                encoded_password,
                bcrypt.gensalt(),
            ).decode("ascii")
            user.role = role
            user.display_name = display_name
            user.is_active = True
            user.updated_at = now
        db.commit()
        return created
    except (SQLAlchemyError, ValueError):
        db.rollback()
        raise
    finally:
        db.close()


def create_access_token(
    user: User,
    *,
    now: datetime | None = None,
    lifetime: timedelta | None = None,
) -> tuple[str, datetime]:
    secret = settings.jwt_secret
    if not secret or len(secret.encode("utf-8")) < 32:
        raise AuthenticationConfigurationError(
            "JWT_SECRET must be configured with at least 32 bytes."
        )
    if settings.jwt_access_token_minutes <= 0:
        raise AuthenticationConfigurationError(
            "JWT_ACCESS_TOKEN_MINUTES must be positive."
        )
    if settings.auth_cookie_samesite == "none" and not settings.auth_cookie_secure:
        raise AuthenticationConfigurationError(
            "AUTH_COOKIE_SECURE must be true when AUTH_COOKIE_SAMESITE is none."
        )

    issued_at = now or datetime.now(timezone.utc)
    if issued_at.tzinfo is None:
        issued_at = issued_at.replace(tzinfo=timezone.utc)
    expires_at = issued_at + (
        lifetime or timedelta(minutes=settings.jwt_access_token_minutes)
    )
    token = jwt.encode(
        {
            "sub": user.id,
            "role": user.role,
            "iat": issued_at,
            "exp": expires_at,
            "iss": JWT_ISSUER,
        },
        secret,
        algorithm=JWT_ALGORITHM,
    )
    return token, expires_at


def get_current_user(
    request: Request,
    credentials: HTTPAuthorizationCredentials | None = Depends(bearer_scheme),
    db: Session = Depends(get_db),
) -> User:
    token = (
        credentials.credentials
        if credentials is not None
        else request.cookies.get(AUTH_COOKIE_NAME)
    )
    if not token:
        raise _unauthorized()
    if not settings.jwt_secret or len(settings.jwt_secret.encode("utf-8")) < 32:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Authentication is not configured.",
        )
    try:
        claims = jwt.decode(
            token,
            settings.jwt_secret,
            algorithms=[JWT_ALGORITHM],
            issuer=JWT_ISSUER,
            options={"require": ["exp", "iat", "sub", "role"]},
        )
    except jwt.InvalidTokenError as error:
        raise _unauthorized() from error

    user_id = claims.get("sub")
    token_role = claims.get("role")
    if not isinstance(user_id, str) or token_role not in {"admin", "agent"}:
        raise _unauthorized()
    user = db.get(User, user_id)
    if user is None or not user.is_active or user.role != token_role:
        raise _unauthorized()
    return user


def require_roles(*allowed_roles: str):
    if not allowed_roles or any(role not in {"admin", "agent"} for role in allowed_roles):
        raise ValueError("Role dependencies must allow admin and/or agent.")

    def role_dependency(
        user: User = Depends(get_current_user),
    ) -> User:
        if user.role not in allowed_roles:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="You do not have permission to access this resource.",
            )
        return user

    return role_dependency


def _unauthorized() -> HTTPException:
    return HTTPException(
        status_code=status.HTTP_401_UNAUTHORIZED,
        detail="Invalid or expired authentication credentials.",
        headers={"WWW-Authenticate": "Bearer"},
    )
