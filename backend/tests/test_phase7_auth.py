import unittest
from datetime import datetime, timedelta, timezone
from unittest.mock import patch

import bcrypt
import jwt
from fastapi import APIRouter, Depends, FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, func, select
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from backend.api.auth import router as auth_router
from backend.auth import (
    JWT_ALGORITHM,
    JWT_ISSUER,
    require_roles,
    seed_operator_users,
)
from backend.config import settings
from backend.db.database import get_db
from backend.db.models import Base, User


class PhaseSevenAuthTests(unittest.TestCase):
    def setUp(self):
        self.engine = create_engine(
            "sqlite://",
            connect_args={"check_same_thread": False},
            poolclass=StaticPool,
        )
        Base.metadata.create_all(self.engine)
        self.session_factory = sessionmaker(bind=self.engine, expire_on_commit=False)
        self.db = self.session_factory()
        self.admin = self._add_user(
            "admin-1",
            "admin@example.test",
            "admin",
            "Admin User",
            "admin-test-password",
        )
        self.agent = self._add_user(
            "agent-1",
            "agent@example.test",
            "agent",
            "Agent User",
            "agent-test-password",
        )
        self.settings_patch = patch.multiple(
            settings,
            jwt_secret="test-only-jwt-secret-with-at-least-thirty-two-bytes",
            jwt_access_token_minutes=30,
            auth_cookie_secure=False,
            auth_cookie_samesite="lax",
            admin_email="",
            admin_password="",
            agent_email="",
            agent_password="",
        )
        self.settings_patch.start()
        self.addCleanup(self.settings_patch.stop)

        self.app = FastAPI()
        self.app.include_router(auth_router)
        protected = APIRouter()

        @protected.get("/admin-only")
        def admin_only(user: User = Depends(require_roles("admin"))):
            return {"scope": "admin", "user_id": user.id}

        @protected.get("/team-only")
        def team_only(
            user: User = Depends(require_roles("admin", "agent")),
        ):
            return {"scope": "team", "user_id": user.id}

        self.app.include_router(protected)

        def override_db():
            yield self.db

        self.app.dependency_overrides[get_db] = override_db
        self.client = TestClient(self.app)

    def tearDown(self):
        self.client.close()
        self.db.close()
        Base.metadata.drop_all(self.engine)
        self.engine.dispose()

    def _add_user(
        self,
        user_id: str,
        email: str,
        role: str,
        display_name: str,
        password: str,
    ) -> User:
        user = User(
            id=user_id,
            email=email,
            password_hash=bcrypt.hashpw(
                password.encode("utf-8"),
                bcrypt.gensalt(),
            ).decode("ascii"),
            role=role,
            display_name=display_name,
            is_active=True,
        )
        self.db.add(user)
        self.db.commit()
        return user

    def _token(self, *, role: str = "agent", expires_at: datetime | None = None) -> str:
        now = datetime.now(timezone.utc)
        return jwt.encode(
            {
                "sub": "agent-1",
                "role": role,
                "iat": now - timedelta(minutes=2),
                "exp": expires_at or now + timedelta(minutes=10),
                "iss": JWT_ISSUER,
            },
            settings.jwt_secret,
            algorithm=JWT_ALGORITHM,
        )

    def test_login_returns_short_lived_jwt_and_http_only_cookie(self):
        response = self.client.post(
            "/api/v1/auth/login",
            json={
                "email": "ADMIN@example.test",
                "password": "admin-test-password",
            },
        )

        self.assertEqual(response.status_code, 200)
        body = response.json()
        self.assertEqual(body["token_type"], "bearer")
        self.assertEqual(body["user"]["role"], "admin")
        self.assertNotIn("password_hash", body["user"])
        decoded = jwt.decode(
            body["access_token"],
            settings.jwt_secret,
            algorithms=[JWT_ALGORITHM],
            issuer=JWT_ISSUER,
        )
        self.assertEqual(decoded["sub"], self.admin.id)
        self.assertEqual(decoded["role"], "admin")
        cookie = response.cookies.get("cadral_access_token")
        self.assertEqual(cookie, body["access_token"])
        set_cookie = response.headers["set-cookie"].lower()
        self.assertIn("httponly", set_cookie)
        self.assertIn("samesite=lax", set_cookie)

    def test_login_rejects_unknown_and_incorrect_credentials(self):
        for credentials in (
            {"email": "agent@example.test", "password": "incorrect"},
            {"email": "nobody@example.test", "password": "incorrect"},
        ):
            response = self.client.post("/api/v1/auth/login", json=credentials)
            self.assertEqual(response.status_code, 401)
            self.assertEqual(response.json()["detail"], "Invalid email or password.")

    def test_me_accepts_bearer_and_http_only_cookie(self):
        login = self.client.post(
            "/api/v1/auth/login",
            json={
                "email": "agent@example.test",
                "password": "agent-test-password",
            },
        )
        self.assertEqual(login.status_code, 200)

        cookie_response = self.client.get("/api/v1/auth/me")
        bearer_response = self.client.get(
            "/api/v1/auth/me",
            headers={"Authorization": f"Bearer {login.json()['access_token']}"},
        )

        for response in (cookie_response, bearer_response):
            self.assertEqual(response.status_code, 200)
            self.assertEqual(response.json()["role"], "agent")
            self.assertNotIn("password_hash", response.json())

    def test_me_rejects_missing_invalid_and_expired_tokens(self):
        missing = self.client.get("/api/v1/auth/me")
        invalid = self.client.get(
            "/api/v1/auth/me",
            headers={"Authorization": "Bearer not-a-jwt"},
        )
        expired_token = self._token(
            expires_at=datetime.now(timezone.utc) - timedelta(seconds=1)
        )
        expired = self.client.get(
            "/api/v1/auth/me",
            headers={"Authorization": f"Bearer {expired_token}"},
        )

        for response in (missing, invalid, expired):
            self.assertEqual(response.status_code, 401)
        self.assertEqual(
            invalid.json()["detail"],
            "Invalid or expired authentication credentials.",
        )

    def test_role_dependency_returns_403_for_agent_and_allows_admin(self):
        agent_login = self.client.post(
            "/api/v1/auth/login",
            json={
                "email": "agent@example.test",
                "password": "agent-test-password",
            },
        )
        agent_token = agent_login.json()["access_token"]
        forbidden = self.client.get(
            "/admin-only",
            headers={"Authorization": f"Bearer {agent_token}"},
        )
        team_allowed = self.client.get(
            "/team-only",
            headers={"Authorization": f"Bearer {agent_token}"},
        )
        self.assertEqual(forbidden.status_code, 403)
        self.assertEqual(team_allowed.status_code, 200)

        admin_login = self.client.post(
            "/api/v1/auth/login",
            json={
                "email": "admin@example.test",
                "password": "admin-test-password",
            },
        )
        admin_allowed = self.client.get(
            "/admin-only",
            headers={
                "Authorization": f"Bearer {admin_login.json()['access_token']}"
            },
        )
        self.assertEqual(admin_allowed.status_code, 200)

    def test_user_role_change_invalidates_existing_token(self):
        token = self._token(role="agent")
        self.agent.role = "admin"
        self.db.commit()

        response = self.client.get(
            "/api/v1/auth/me",
            headers={"Authorization": f"Bearer {token}"},
        )

        self.assertEqual(response.status_code, 401)

    def test_operator_seed_is_hashed_and_idempotent(self):
        with patch.multiple(
            settings,
            admin_email="configured-admin@example.test",
            admin_password="configured-admin-password",
            agent_email="configured-agent@example.test",
            agent_password="configured-agent-password",
        ):
            created = seed_operator_users(self.session_factory)
            repeated = seed_operator_users(self.session_factory)

        users = list(
            self.db.scalars(
                select(User).where(
                    User.email.in_(
                        (
                            "configured-admin@example.test",
                            "configured-agent@example.test",
                        )
                    )
                )
            )
        )
        self.assertEqual(created, 2)
        self.assertEqual(repeated, 0)
        self.assertEqual(
            {user.role for user in users},
            {"admin", "agent"},
        )
        for user in users:
            self.assertFalse(user.password_hash.startswith(user.email))
            self.assertNotIn("configured-", user.password_hash)
        self.assertEqual(
            self.db.scalar(
                select(func.count(User.id)).where(
                    User.email.like("configured-%@example.test")
                )
            ),
            2,
        )

    def test_login_configuration_requires_secret(self):
        settings.jwt_secret = ""

        response = self.client.post(
            "/api/v1/auth/login",
            json={
                "email": "agent@example.test",
                "password": "agent-test-password",
            },
        )

        self.assertEqual(response.status_code, 503)
        self.assertIn("JWT_SECRET", response.json()["detail"])

    def test_cross_site_cookie_requires_secure_setting(self):
        settings.auth_cookie_samesite = "none"
        settings.auth_cookie_secure = False

        response = self.client.post(
            "/api/v1/auth/login",
            json={
                "email": "agent@example.test",
                "password": "agent-test-password",
            },
        )

        self.assertEqual(response.status_code, 503)
        self.assertIn("AUTH_COOKIE_SECURE", response.json()["detail"])

    def test_logout_clears_session_cookie(self):
        login = self.client.post(
            "/api/v1/auth/login",
            json={
                "email": "agent@example.test",
                "password": "agent-test-password",
            },
        )
        self.assertEqual(login.status_code, 200)

        response = self.client.post("/api/v1/auth/logout")

        self.assertEqual(response.status_code, 204)
        self.assertIn("cadral_access_token=", response.headers["set-cookie"])
        self.assertIn("max-age=0", response.headers["set-cookie"].lower())


if __name__ == "__main__":
    unittest.main()
