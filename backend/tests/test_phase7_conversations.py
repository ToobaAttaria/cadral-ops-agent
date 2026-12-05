import json
import unittest
from datetime import datetime, timedelta, timezone
from unittest.mock import patch

import jwt
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from backend.api.chat import router as chat_router
from backend.api.conversations import (
    _stream_conversation,
    router as conversations_router,
    stream_conversation,
)
from backend.auth import JWT_ALGORITHM, JWT_ISSUER, get_current_user
from backend.config import settings
from backend.db.database import get_db
from backend.db.models import Base, Conversation, Customer, Message, User


class PhaseSevenConversationTests(unittest.TestCase):
    def setUp(self):
        self.engine = create_engine(
            "sqlite://",
            connect_args={"check_same_thread": False},
            poolclass=StaticPool,
        )
        Base.metadata.create_all(self.engine)
        self.session_factory = sessionmaker(
            bind=self.engine,
            expire_on_commit=False,
        )
        self.db = self.session_factory()
        self.now = datetime(2026, 12, 3, 12, 30, tzinfo=timezone.utc)
        self.admin = self._add_user("admin-1", "admin")
        self.agent = self._add_user("agent-1", "agent")
        self.settings_patch = patch.multiple(
            settings,
            jwt_secret="test-only-jwt-secret-with-at-least-thirty-two-bytes",
            jwt_access_token_minutes=30,
            auth_cookie_secure=False,
            auth_cookie_samesite="lax",
        )
        self.settings_patch.start()
        self.addCleanup(self.settings_patch.stop)

        self.app = FastAPI()
        self.app.include_router(chat_router)
        self.app.include_router(conversations_router)

        def override_db():
            yield self.db

        self.app.dependency_overrides[get_db] = override_db
        self.client = TestClient(self.app)

    def tearDown(self):
        self.client.close()
        self.db.close()
        Base.metadata.drop_all(self.engine)
        self.engine.dispose()

    def _add_user(self, user_id: str, role: str) -> User:
        user = User(
            id=user_id,
            email=f"{role}@example.test",
            password_hash="not-used",
            role=role,
            display_name=role.title(),
            is_active=True,
        )
        self.db.add(user)
        self.db.commit()
        return user

    def _token(self, user: User) -> str:
        now = datetime.now(timezone.utc)
        return jwt.encode(
            {
                "sub": user.id,
                "role": user.role,
                "iat": now,
                "exp": now + timedelta(minutes=10),
                "iss": JWT_ISSUER,
            },
            settings.jwt_secret,
            algorithm=JWT_ALGORITHM,
        )

    def _headers(self, user: User) -> dict[str, str]:
        return {"Authorization": f"Bearer {self._token(user)}"}

    def _add_conversation(
        self,
        conversation_id: str,
        *,
        channel: str,
        status: str,
        updated_at: datetime,
        message_text: str,
        assigned_user_id: str | None = None,
    ) -> Conversation:
        customer = Customer(
            id=f"customer-{conversation_id}",
            external_reference=f"CUS-{conversation_id}",
            email=f"{conversation_id}@example.test",
            display_name=f"Customer {conversation_id}",
        )
        conversation = Conversation(
            id=conversation_id,
            customer_id=customer.id,
            channel=channel,
            status=status,
            assigned_user_id=assigned_user_id,
            created_at=updated_at - timedelta(minutes=2),
            updated_at=updated_at,
            last_message_at=updated_at,
        )
        message = Message(
            id=f"message-{conversation_id}",
            conversation_id=conversation_id,
            role="customer",
            content=message_text,
            channel=channel,
            delivery_status="sent",
            created_at=updated_at - timedelta(minutes=1),
        )
        self.db.add_all([customer, conversation, message])
        self.db.commit()
        return conversation

    def test_list_and_detail_require_admin_or_agent_role(self):
        conversation = self._add_conversation(
            "conversation-1",
            channel="web",
            status="open",
            updated_at=self.now,
            message_text="Hello",
        )
        for path in (
            "/api/v1/conversations",
            f"/api/v1/conversations/{conversation.id}",
        ):
            self.assertEqual(self.client.get(path).status_code, 401)
            for user in (self.agent, self.admin):
                response = self.client.get(path, headers=self._headers(user))
                self.assertEqual(response.status_code, 200)

        viewer = User(
            id="viewer-1",
            email="viewer@example.test",
            password_hash="not-used",
            role="viewer",
            display_name="Viewer",
            is_active=True,
        )
        self.app.dependency_overrides[get_current_user] = lambda: viewer
        try:
            for path in (
                "/api/v1/conversations",
                f"/api/v1/conversations/{conversation.id}",
            ):
                self.assertEqual(self.client.get(path).status_code, 403)
        finally:
            self.app.dependency_overrides.pop(get_current_user, None)

    def test_list_filters_and_paginates_with_latest_message_summary(self):
        self._add_conversation(
            "conversation-web",
            channel="webchat",
            status="open",
            updated_at=self.now,
            message_text="Web question",
            assigned_user_id=self.agent.id,
        )
        self._add_conversation(
            "conversation-email",
            channel="email",
            status="resolved",
            updated_at=self.now + timedelta(minutes=1),
            message_text="Email question",
        )
        self._add_conversation(
            "conversation-review",
            channel="web",
            status="pending_review",
            updated_at=self.now + timedelta(minutes=2),
            message_text="Needs approval",
        )

        first_page = self.client.get(
            "/api/v1/conversations",
            params={"channel": "web", "status": "open,pending_review", "page": 1, "limit": 1},
            headers=self._headers(self.agent),
        )
        second_page = self.client.get(
            "/api/v1/conversations",
            params={"channel": "web", "status": "open,pending_review", "page": 2, "limit": 1},
            headers=self._headers(self.agent),
        )

        self.assertEqual(first_page.status_code, 200)
        self.assertEqual(first_page.json()["total"], 2)
        self.assertEqual(first_page.json()["items"][0]["id"], "conversation-review")
        self.assertEqual(second_page.json()["items"][0]["id"], "conversation-web")
        self.assertEqual(second_page.json()["items"][0]["channel"], "web")
        self.assertEqual(
            second_page.json()["items"][0]["last_message_preview"],
            "Web question",
        )
        assigned_search = self.client.get(
            "/api/v1/conversations",
            params={
                "assigned_to": self.agent.id,
                "search": "Web question",
                "limit": 5,
            },
            headers=self._headers(self.agent),
        )
        self.assertEqual(assigned_search.json()["total"], 1)
        self.assertEqual(
            assigned_search.json()["items"][0]["id"],
            "conversation-web",
        )

    def test_conversation_stream_emits_snapshots_and_disables_buffering(self):
        conversation = self._add_conversation(
            "conversation-stream",
            channel="web",
            status="open",
            updated_at=self.now,
            message_text="Where is my order?",
        )

        with patch(
            "backend.api.conversations.SessionLocal",
            self.session_factory,
        ):
            stream = _stream_conversation(conversation.id)
            try:
                event = next(stream)
            finally:
                stream.close()

        response = stream_conversation(conversation.id, self.db)
        payload = json.loads(event.split("data:", 1)[1])
        self.assertEqual(payload["id"], conversation.id)
        self.assertEqual(payload["messages"][0]["content"], "Where is my order?")
        self.assertEqual(response.media_type, "text/event-stream")
        self.assertEqual(response.headers["x-accel-buffering"], "no")

    def test_detail_returns_ordered_messages_with_sender_status_and_timestamps(self):
        conversation = self._add_conversation(
            "conversation-detail",
            channel="web",
            status="open",
            updated_at=self.now,
            message_text="Question",
        )
        assistant = Message(
            id="message-assistant",
            conversation_id=conversation.id,
            role="assistant",
            content="I don't know",
            channel="web",
            delivery_status="sent",
            created_at=self.now,
        )
        self.db.add(assistant)
        self.db.commit()

        response = self.client.get(
            f"/api/v1/conversations/{conversation.id}",
            headers=self._headers(self.agent),
        )

        self.assertEqual(response.status_code, 200)
        body = response.json()
        self.assertEqual(body["messages"][0]["sender"], "customer")
        self.assertEqual(body["messages"][0]["status"], "sent")
        self.assertTrue(body["messages"][0]["created_at"].endswith("+00:00"))
        self.assertEqual(body["messages"][1]["sender"], "assistant")
        self.assertNotIn("email", body["customer"])

    def test_list_rejects_unknown_status_and_detail_returns_404(self):
        headers = self._headers(self.agent)
        invalid = self.client.get(
            "/api/v1/conversations",
            params={"status": "not-a-status"},
            headers=headers,
        )
        missing = self.client.get(
            "/api/v1/conversations/missing",
            headers=headers,
        )

        self.assertEqual(invalid.status_code, 422)
        self.assertEqual(missing.status_code, 404)

    def test_public_stream_endpoint_emits_token_and_done_events(self):
        generated = {
            "conversation_id": "conversation-stream",
            "message_id": "assistant-stream",
            "reply": {
                "text": "Hello, UK!",
                "citations": [{"source": "returns.md", "page": 1}],
                "status": "success",
            },
        }
        with patch("backend.api.chat.handle_message", return_value=generated) as handle:
            response = self.client.post(
                "/api/v1/chat/stream",
                json={"channel": "web", "text": "Hello"},
            )

        self.assertEqual(response.status_code, 200)
        self.assertIn("text/event-stream", response.headers["content-type"])
        self.assertIn('event: token\ndata: {"token":"Hello, "}', response.text)
        self.assertIn('event: token\ndata: {"token":"UK!"}', response.text)
        self.assertIn("event: done\n", response.text)
        done_data = response.text.split("event: done\ndata: ", 1)[1].split("\n", 1)[0]
        self.assertEqual(json.loads(done_data)["message_id"], "assistant-stream")
        self.assertEqual(
            json.loads(done_data)["citations"],
            [{"source": "returns.md", "page": 1}],
        )
        self.assertEqual(handle.call_args.kwargs["channel"], "web")


if __name__ == "__main__":
    unittest.main()
