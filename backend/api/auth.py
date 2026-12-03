from datetime import timezone
from typing import Literal

import bcrypt
from fastapi import APIRouter, Depends, HTTPException, Response, status
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from backend.auth import (
    AUTH_COOKIE_NAME,
    AuthenticationConfigurationError,
    create_access_token,
    get_current_user,
)
from backend.config import settings
from backend.db.database import get_db
from backend.db.models import User, utc_now


router = APIRouter(prefix="/api/v1/auth", tags=["authentication"])
_DUMMY_PASSWORD_HASH = bcrypt.hashpw(
    b"cadral-invalid-login-placeholder",
    bcrypt.gensalt(),
)


class LoginRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    email: str = Field(min_length=3, max_length=255)
    password: str = Field(min_length=1, max_length=1024)


class PublicUser(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    email: str
    display_name: str
    role: Literal["admin", "agent"]
    is_active: bool


class LoginResponse(BaseModel):
    access_token: str
    token_type: str = "bearer"
    expires_at: str
    user: PublicUser


@router.post("/login", response_model=LoginResponse)
def login(payload: LoginRequest, response: Response, db: Session = Depends(get_db)):
    user = db.scalar(
        select(User).where(func.lower(User.email) == payload.email.strip().lower())
    )
    encoded_password = payload.password.encode("utf-8")
    password_hash = (
        user.password_hash.encode("ascii")
        if user is not None and user.password_hash
        else _DUMMY_PASSWORD_HASH
    )
    password_matches = (
        len(encoded_password) <= 72
        and _password_matches(encoded_password, password_hash)
    )
    if (
        user is None
        or not user.is_active
        or user.role not in {"admin", "agent"}
        or not password_matches
    ):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid email or password.",
        )

    try:
        token, expires_at = create_access_token(user)
    except AuthenticationConfigurationError as error:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail=str(error),
        ) from error
    user.last_login_at = utc_now()
    db.commit()
    response.set_cookie(
        key=AUTH_COOKIE_NAME,
        value=token,
        max_age=max(1, int((expires_at - utc_now()).total_seconds())),
        expires=expires_at.astimezone(timezone.utc),
        httponly=True,
        secure=settings.auth_cookie_secure,
        samesite=settings.auth_cookie_samesite,
        path="/",
    )
    return LoginResponse(
        access_token=token,
        expires_at=expires_at.astimezone(timezone.utc).isoformat(),
        user=PublicUser.model_validate(user),
    )


def _password_matches(password: bytes, password_hash: bytes) -> bool:
    try:
        return bcrypt.checkpw(password, password_hash)
    except ValueError:
        return False


@router.get("/me", response_model=PublicUser)
def me(user: User = Depends(get_current_user)) -> PublicUser:
    return PublicUser.model_validate(user)


@router.post("/logout", status_code=status.HTTP_204_NO_CONTENT)
def logout(response: Response) -> Response:
    response.delete_cookie(
        key=AUTH_COOKIE_NAME,
        path="/",
        httponly=True,
        secure=settings.auth_cookie_secure,
        samesite=settings.auth_cookie_samesite,
    )
    response.status_code = status.HTTP_204_NO_CONTENT
    return response
