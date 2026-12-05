import json
import unittest
from datetime import datetime, timedelta, timezone
from unittest.mock import patch

import jwt
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, inspect, select
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from backend.agents.memory import SharedMemory
from backend.api.chat import (
    ChatRequest,
    _stream_reply,
    post_chat,
    router as chat_router,
)
from backend.api.conversations import router as conversations_router
from backend.api.reviews import router as reviews_router
from backend.auth import JWT_ALGORITHM, JWT_ISSUER, get_current_user
from backend.config import settings
from backend.db.database import get_db
from backend.db.migrations.phase7c_email_review_context import upgrade
from backend.db.models import (
    AgentTrace,
    Base,
    Conversation,
    Customer,
    Feedback,
    Message,
    Outbox,
    ToolCall,
    User,
    utc_now,
)


class PhaseSevenReviewTests(unittest.TestCase):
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
        self.admin = self._add_user("admin-1", "admin")
        self.agent = self._add_user("agent-1", "agent")
        self.viewer = self._add_user("viewer-1", "viewer")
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
        self.app.include_router(reviews_router)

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
            email=f"{user_id}@example.test",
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

    def _add_pending_reply(
        self,
        message_id: str,
        *,
        channel: str = "web",
        delivery_context: dict[str, str] | None = None,
    ) -> tuple[Conversation, Message]:
        customer = Customer(
            id=f"customer-{message_id}",
            external_reference=f"CUS-{message_id}",
            email="customer@example.test",
            display_name="Test Customer",
        )
        conversation = Conversation(
            id=f"conversation-{message_id}",
            customer_id=customer.id,
            channel=channel,
            status="escalated",
            created_at=utc_now(),
            updated_at=utc_now(),
        )
        source = Message(
            id=f"source-{message_id}",
            conversation_id=conversation.id,
            role="customer",
            content="Please help.",
            channel=channel,
            idempotency_key=f"<incoming-{message_id}@example.test>",
            delivery_status="sent",
            created_at=utc_now(),
        )
        assistant = Message(
            id=message_id,
            conversation_id=conversation.id,
            role="assistant",
            content="I need a human to review this.",
            channel=channel,
            idempotency_key=f"assistant:{source.id}",
            delivery_status="pending",
            delivery_context_json=(
                json.dumps(delivery_context) if delivery_context else None
            ),
            created_at=utc_now(),
        )
        self.db.add_all([customer, conversation, source, assistant])
        self.db.commit()
        return conversation, assistant

    def _add_trace(
        self,
        conversation: Conversation,
        reply: Message,
        *,
        route: str,
        specialist: str,
        status: str,
        reason: str,
        citations_json: str | None = None,
    ) -> AgentTrace:
        source_id = reply.idempotency_key.split(":", 1)[1]
        trace = AgentTrace(
            id=f"trace-{reply.id}-{specialist}",
            conversation_id=conversation.id,
            message_id=source_id,
            router_agent="api-router-v1",
            route=route,
            specialist=specialist,
            route_confidence=0.93,
            status=status,
            citations_json=citations_json,
            started_at=utc_now(),
            finished_at=utc_now(),
            latency_ms=20,
            estimated_cost_minor=3,
            input_tokens=10,
            output_tokens=5,
            reason_summary=reason,
            created_at=utc_now(),
        )
        self.db.add(trace)
        self.db.commit()
        return trace

    def test_trace_and_review_routes_require_admin_or_agent(self):
        conversation, reply = self._add_pending_reply("message-auth")
        self._add_trace(
            conversation,
            reply,
            route="escalation",
            specialist="router",
            status="fallback",
            reason="Low confidence.",
        )
        trace_path = f"/api/v1/conversations/{conversation.id}/traces"
        review_path = f"/api/v1/messages/{reply.id}/approve"
        self.assertEqual(self.client.get(trace_path).status_code, 401)
        self.assertEqual(self.client.post(review_path, json={}).status_code, 401)

        for user in (self.agent, self.admin):
            self.assertEqual(
                self.client.get(trace_path, headers=self._headers(user)).status_code,
                200,
            )

        self.app.dependency_overrides[get_current_user] = lambda: self.viewer
        try:
            self.assertEqual(
                self.client.get(trace_path, headers={"Authorization": "Bearer ignored"}).status_code,
                403,
            )
            self.assertEqual(
                self.client.post(
                    review_path,
                    json={},
                    headers={"Authorization": "Bearer ignored"},
                ).status_code,
                403,
            )
        finally:
            self.app.dependency_overrides.pop(get_current_user, None)

    def test_trace_returns_paged_safe_summaries_and_aggregates(self):
        conversation, first_reply = self._add_pending_reply("message-trace-1")
        first_router = self._add_trace(
            conversation,
            first_reply,
            route="orders",
            specialist="router",
            status="success",
            reason="Selected orders.",
        )
        specialist = self._add_trace(
            conversation,
            first_reply,
            route="orders",
            specialist="orders",
            status="success",
            reason="Order lookup confirmed.",
            citations_json=json.dumps(
                [
                    {
                        "id": 1,
                        "title": "Order policy",
                        "source": "https://example.test/orders",
                        "page": 2,
                        "chunk_id": "orders-2",
                        "snippet": "private source snippet",
                    }
                ]
            ),
        )
        call = ToolCall(
            id="tool-call-1",
            agent_trace_id=specialist.id,
            tool_name="get_order_status",
            agent_name="orders",
            request_hash="a" * 64,
            idempotency_key="tool-idempotency-1",
            arguments_json=json.dumps(
                {"order_number": "PRIVATE-ORDER-123", "reason": "private reason"}
            ),
            result_json=json.dumps(
                {"order_number": "PRIVATE-ORDER-123", "status": "shipped"}
            ),
            status="success",
            result_summary="Order PRIVATE-ORDER-123 status: shipped.",
            started_at=utc_now(),
        )
        self.db.add(call)
        self.db.commit()

        second_reply = self._add_pending_reply("message-trace-2")[1]
        second_reply.conversation_id = conversation.id
        second_reply.idempotency_key = f"assistant:source-message-trace-2"
        source = self.db.get(Message, "source-message-trace-2")
        source.conversation_id = conversation.id
        self.db.add(
            AgentTrace(
                id="trace-second",
                conversation_id=conversation.id,
                message_id=source.id,
                router_agent="api-router-v1",
                route="support",
                specialist="router",
                status="success",
                started_at=utc_now(),
                created_at=utc_now(),
            )
        )
        self.db.commit()
        self.assertNotEqual(first_router.id, specialist.id)

        response = self.client.get(
            f"/api/v1/conversations/{conversation.id}/traces",
            params={"page": 2, "limit": 1},
            headers=self._headers(self.agent),
        )
        self.assertEqual(response.status_code, 200, response.text)
        body = response.json()
        self.assertEqual(body["total"], 2)
        self.assertEqual(body["page"], 2)
        self.assertEqual(len(body["items"]), 1)
        trace = next(
            item for item in body["items"] if item["reply"]["id"] == first_reply.id
        )
        self.assertEqual(trace["router"]["route"], "orders")
        self.assertEqual(trace["specialist"]["agent"], "orders")
        self.assertEqual(trace["latency_ms"], 40)
        self.assertEqual(trace["tokens"]["total"], 30)
        self.assertEqual(trace["estimated_cost_minor"], 6)
        self.assertEqual(trace["citations"][0]["source"], "https://example.test/orders")
        self.assertNotIn("snippet", trace["citations"][0])
        self.assertEqual(trace["tool_calls"][0]["name"], "get_order_status")
        self.assertEqual(
            trace["tool_calls"][0]["result_summary"],
            "Order lookup returned status: shipped.",
        )
        self.assertNotIn("PRIVATE-ORDER-123", json.dumps(trace))
        self.assertNotIn("private reason", json.dumps(trace))
        self.assertNotIn("private source snippet", json.dumps(trace))
        self.assertEqual(len(body["items"]), 1)

        next_page = self.client.get(
            f"/api/v1/conversations/{conversation.id}/traces",
            params={"page": 1, "limit": 1},
            headers=self._headers(self.agent),
        )
        self.assertEqual(next_page.status_code, 200)
        self.assertEqual(len(next_page.json()["items"]), 1)

    def test_web_approval_is_idempotent_and_records_feedback(self):
        conversation, reply = self._add_pending_reply("message-approve")
        _, other_reply = self._add_pending_reply("message-other")

        self.assertEqual(
            self.client.get(
                f"/api/v1/chat/{conversation.id}/replies"
            ).json()["items"],
            [],
        )
        self.client.post(
            f"/api/v1/messages/{other_reply.id}/approve",
            json={"reason": "Grounded response."},
            headers=self._headers(self.agent),
        )

        first = self.client.post(
            f"/api/v1/messages/{reply.id}/approve",
            json={"reason": "Grounded response."},
            headers=self._headers(self.agent),
        )
        second = self.client.post(
            f"/api/v1/messages/{reply.id}/approve",
            json={"reason": "Grounded response."},
            headers=self._headers(self.agent),
        )

        self.assertEqual(first.status_code, 200, first.text)
        self.assertEqual(second.status_code, 200, second.text)
        self.assertFalse(first.json()["idempotent"])
        self.assertTrue(second.json()["idempotent"])
        self.assertEqual(first.json()["feedback_id"], second.json()["feedback_id"])
        self.assertEqual(first.json()["reviewer_name"], "Agent")
        self.assertEqual(first.json()["delivery_status"], "queued")
        self.db.refresh(reply)
        self.db.refresh(conversation)
        self.assertEqual(reply.delivery_status, "queued")
        self.assertEqual(conversation.status, "open")
        feedback = self.db.scalar(select(Feedback).where(Feedback.message_id == reply.id))
        self.assertEqual(feedback.action, "approved")
        self.assertEqual(feedback.reviewer_id, self.agent.id)
        self.assertEqual(feedback.original_text, "I need a human to review this.")
        self.assertEqual(feedback.final_text, feedback.original_text)

        queued = self.client.get(f"/api/v1/chat/{conversation.id}/replies")
        self.assertEqual(queued.status_code, 200)
        self.assertEqual(
            [(item["id"], item["text"]) for item in queued.json()["items"]],
            [(reply.id, feedback.final_text)],
        )
        wrong_conversation_ack = self.client.post(
            f"/api/v1/chat/{conversation.id}/replies/{other_reply.id}/ack"
        )
        self.assertEqual(wrong_conversation_ack.status_code, 404)
        self.db.refresh(other_reply)
        self.assertEqual(other_reply.delivery_status, "queued")
        acknowledged = self.client.post(
            f"/api/v1/chat/{conversation.id}/replies/{reply.id}/ack"
        )
        repeated_acknowledgement = self.client.post(
            f"/api/v1/chat/{conversation.id}/replies/{reply.id}/ack"
        )
        self.assertEqual(acknowledged.json()["delivery_status"], "sent")
        self.assertFalse(acknowledged.json()["idempotent"])
        self.assertTrue(repeated_acknowledgement.json()["idempotent"])
        self.db.refresh(reply)
        self.assertEqual(reply.delivery_status, "sent")
        self.assertEqual(
            self.client.get(f"/api/v1/chat/{conversation.id}/replies").json()["items"],
            [],
        )

    def test_edit_preserves_original_and_final_text(self):
        conversation, reply = self._add_pending_reply("message-edit")

        response = self.client.post(
            f"/api/v1/messages/{reply.id}/edit",
            json={"text": "A corrected, source-grounded reply.", "reason": "Clarified."},
            headers=self._headers(self.admin),
        )

        self.assertEqual(response.status_code, 200, response.text)
        self.db.refresh(reply)
        self.assertEqual(reply.content, "A corrected, source-grounded reply.")
        self.assertEqual(reply.delivery_status, "queued")
        queued = self.client.get(f"/api/v1/chat/{conversation.id}/replies")
        self.assertEqual(
            queued.json()["items"][0]["text"],
            "A corrected, source-grounded reply.",
        )
        acknowledged = self.client.post(
            f"/api/v1/chat/{conversation.id}/replies/{reply.id}/ack"
        )
        self.assertEqual(acknowledged.json()["delivery_status"], "sent")
        feedback = self.db.scalar(select(Feedback).where(Feedback.message_id == reply.id))
        self.assertEqual(feedback.action, "edited")
        self.assertEqual(feedback.original_text, "I need a human to review this.")
        self.assertEqual(feedback.final_text, "A corrected, source-grounded reply.")
        self.assertEqual(feedback.reviewer_id, self.admin.id)
        self.assertIsNotNone(feedback.created_at)
        self.assertEqual(response.json()["original_text"], feedback.original_text)
        self.assertEqual(response.json()["final_text"], feedback.final_text)
        self.assertEqual(response.json()["reviewer_name"], "Admin")

    def test_email_approval_queues_once_without_sending_inline(self):
        context = {
            "sender": "customer@example.test",
            "subject": "Order question",
            "original_message_id": "<incoming-approval@example.test>",
        }
        reply = self._add_pending_reply(
            "message-email-approve",
            channel="email",
            delivery_context=context,
        )[1]
        payload = {
            "assistant_message_id": reply.id,
            "to": context["sender"],
            "body": "Approved reply",
        }

        with (
            patch(
                "backend.api.reviews.build_reply_payload",
                return_value=payload.copy(),
            ) as build_payload,
            patch("backend.outbox.send_email") as send_email,
        ):
            first = self.client.post(
                f"/api/v1/messages/{reply.id}/approve",
                json={},
                headers=self._headers(self.agent),
            )
            second = self.client.post(
                f"/api/v1/messages/{reply.id}/approve",
                json={},
                headers=self._headers(self.agent),
            )

        self.assertEqual(first.status_code, 200, first.text)
        self.assertEqual(second.status_code, 200, second.text)
        self.assertEqual(first.json()["delivery_status"], "queued")
        self.assertTrue(second.json()["idempotent"])
        build_payload.assert_called_once()
        send_email.assert_not_called()
        outbox = self.db.scalar(
            select(Outbox).where(Outbox.kind == "email_reply")
        )
        self.assertIsNotNone(outbox)
        self.assertEqual(outbox.status, "pending")
        self.assertEqual(outbox.destination, "customer@example.test")
        self.assertEqual(
            json.loads(outbox.payload_json)["to"],
            "customer@example.test",
        )
        self.db.refresh(reply)
        self.assertEqual(reply.delivery_status, "queued")
        self.assertIsNone(reply.delivery_context_json)

    def test_email_approval_without_saved_context_fails_without_transition(self):
        reply = self._add_pending_reply(
            "message-email-missing-context",
            channel="email",
        )[1]

        with patch("backend.api.reviews.enqueue_outbox") as enqueue:
            response = self.client.post(
                f"/api/v1/messages/{reply.id}/approve",
                json={},
                headers=self._headers(self.agent),
            )

        self.assertEqual(response.status_code, 409)
        self.assertEqual(
            response.json()["detail"],
            "Email delivery context is unavailable for this reply.",
        )
        self.db.refresh(reply)
        self.assertEqual(reply.delivery_status, "pending")
        self.assertIsNone(
            self.db.scalar(select(Feedback).where(Feedback.message_id == reply.id))
        )
        enqueue.assert_not_called()

    def test_reject_records_reason_and_never_queues_delivery(self):
        reply = self._add_pending_reply("message-reject")[1]

        with (
            patch("backend.api.reviews.enqueue_outbox") as enqueue,
            patch("backend.outbox.send_email") as send_email,
        ):
            response = self.client.post(
                f"/api/v1/messages/{reply.id}/reject",
                json={"reason": "Unsupported claim."},
                headers=self._headers(self.agent),
            )

        self.assertEqual(response.status_code, 200, response.text)
        self.assertEqual(response.json()["delivery_status"], "rejected")
        enqueue.assert_not_called()
        send_email.assert_not_called()
        feedback = self.db.scalar(select(Feedback).where(Feedback.message_id == reply.id))
        self.assertEqual(feedback.action, "rejected")
        self.assertEqual(feedback.reason, "Unsupported claim.")
        self.assertEqual(feedback.original_text, "I need a human to review this.")
        self.assertIsNone(feedback.final_text)
        self.assertEqual(
            self.client.post(
                f"/api/v1/messages/{reply.id}/edit",
                json={"text": "Trying a second action."},
                headers=self._headers(self.agent),
            ).status_code,
            409,
        )

    def test_sent_reply_edit_records_feedback_without_changing_or_resending_reply(self):
        conversation, reply = self._add_pending_reply(
            "message-sent-edit",
            channel="email",
        )
        trace = self._add_trace(
            conversation,
            reply,
            route="support",
            specialist="support",
            status="success",
            reason="Answered from policy.",
        )
        reply.delivery_status = "sent"
        conversation.status = "resolved"
        self.db.commit()

        with (
            patch("backend.api.reviews.enqueue_outbox") as enqueue,
            patch("backend.api.reviews.build_reply_payload") as build_payload,
        ):
            response = self.client.post(
                f"/api/v1/messages/{reply.id}/edit",
                json={
                    "text": "The corrected answer for future reference.",
                    "reason": "Corrected the policy detail.",
                },
                headers=self._headers(self.agent),
            )

        self.assertEqual(response.status_code, 200, response.text)
        self.assertEqual(response.json()["delivery_status"], "sent")
        self.db.refresh(reply)
        self.db.refresh(conversation)
        self.assertEqual(reply.content, "I need a human to review this.")
        self.assertEqual(reply.delivery_status, "sent")
        self.assertEqual(conversation.status, "resolved")

        feedback = self.db.scalar(
            select(Feedback).where(Feedback.message_id == reply.id)
        )
        self.assertEqual(feedback.action, "edited")
        self.assertEqual(feedback.agent_trace_id, trace.id)
        self.assertEqual(feedback.original_text, reply.content)
        self.assertEqual(
            feedback.final_text,
            "The corrected answer for future reference.",
        )
        self.assertEqual(feedback.reason, "Corrected the policy detail.")
        enqueue.assert_not_called()
        build_payload.assert_not_called()
        self.assertIsNone(self.db.scalar(select(Outbox)))

        conversation_response = self.client.get(
            f"/api/v1/conversations/{conversation.id}",
            headers=self._headers(self.agent),
        )
        self.assertEqual(conversation_response.status_code, 200)
        assistant_message = next(
            item
            for item in conversation_response.json()["messages"]
            if item["id"] == reply.id
        )
        self.assertEqual(assistant_message["content"], reply.content)
        self.assertEqual(assistant_message["review_action"], "edited")

    def test_sent_reply_approval_records_feedback_without_resending_reply(self):
        conversation, reply = self._add_pending_reply(
            "message-sent-approve",
            channel="email",
        )
        trace = self._add_trace(
            conversation,
            reply,
            route="support",
            specialist="support",
            status="success",
            reason="Answered from policy.",
        )
        reply.delivery_status = "sent"
        conversation.status = "resolved"
        self.db.commit()

        with (
            patch("backend.api.reviews.enqueue_outbox") as enqueue,
            patch("backend.api.reviews.build_reply_payload") as build_payload,
        ):
            response = self.client.post(
                f"/api/v1/messages/{reply.id}/approve",
                json={"reason": "Accurate and grounded."},
                headers=self._headers(self.agent),
            )

        self.assertEqual(response.status_code, 200, response.text)
        self.assertEqual(response.json()["delivery_status"], "sent")
        self.db.refresh(reply)
        self.db.refresh(conversation)
        self.assertEqual(reply.content, "I need a human to review this.")
        self.assertEqual(reply.delivery_status, "sent")
        self.assertEqual(conversation.status, "resolved")

        feedback = self.db.scalar(
            select(Feedback).where(Feedback.message_id == reply.id)
        )
        self.assertEqual(feedback.action, "approved")
        self.assertEqual(feedback.agent_trace_id, trace.id)
        self.assertEqual(feedback.original_text, reply.content)
        self.assertEqual(feedback.final_text, reply.content)
        self.assertEqual(feedback.reason, "Accurate and grounded.")
        enqueue.assert_not_called()
        build_payload.assert_not_called()
        self.assertIsNone(self.db.scalar(select(Outbox)))

    def test_sent_reply_rejection_records_feedback_without_resending(self):
        conversation, reply = self._add_pending_reply(
            "message-sent-reject",
            channel="web",
        )
        trace = self._add_trace(
            conversation,
            reply,
            route="orders",
            specialist="orders",
            status="success",
            reason="Checked order status.",
        )
        reply.delivery_status = "sent"
        conversation.status = "resolved"
        self.db.commit()

        with patch("backend.api.reviews.enqueue_outbox") as enqueue:
            response = self.client.post(
                f"/api/v1/messages/{reply.id}/reject",
                json={"reason": "The answer used an unsupported delivery date."},
                headers=self._headers(self.admin),
            )

        self.assertEqual(response.status_code, 200, response.text)
        self.assertEqual(response.json()["delivery_status"], "sent")
        self.db.refresh(reply)
        self.db.refresh(conversation)
        self.assertEqual(reply.content, "I need a human to review this.")
        self.assertEqual(reply.delivery_status, "sent")
        self.assertEqual(conversation.status, "resolved")

        feedback = self.db.scalar(
            select(Feedback).where(Feedback.message_id == reply.id)
        )
        self.assertEqual(feedback.action, "rejected")
        self.assertEqual(feedback.agent_trace_id, trace.id)
        self.assertEqual(
            feedback.reason,
            "The answer used an unsupported delivery date.",
        )
        self.assertIsNone(feedback.final_text)
        enqueue.assert_not_called()
        self.assertIsNone(self.db.scalar(select(Outbox)))

    def test_sent_reply_edit_requires_a_reason(self):
        _, reply = self._add_pending_reply("message-sent-edit-no-reason")
        reply.delivery_status = "sent"
        self.db.commit()

        response = self.client.post(
            f"/api/v1/messages/{reply.id}/edit",
            json={"text": "A corrected reply."},
            headers=self._headers(self.agent),
        )

        self.assertEqual(response.status_code, 422)
        self.assertEqual(
            response.json()["detail"],
            "A reason is required when correcting a sent reply.",
        )
        self.assertIsNone(
            self.db.scalar(select(Feedback).where(Feedback.message_id == reply.id))
        )

    def test_human_review_web_reply_is_persisted_pending(self):
        customer = Customer(
            id="customer-pending-web",
            external_reference="CUS-pending-web",
            display_name="Web Customer",
        )
        conversation = Conversation(
            id="conversation-pending-web",
            customer_id=customer.id,
            channel="web",
            status="open",
        )
        source = Message(
            id="source-pending-web",
            conversation_id=conversation.id,
            role="customer",
            content="Needs a human.",
            channel="web",
            delivery_status="sent",
        )
        self.db.add_all([customer, conversation, source])
        self.db.commit()

        assistant = SharedMemory(self.db).save_assistant_message(
            conversation=conversation,
            source_message=source,
            text="A reply requiring review.",
            status="needs_human",
        )

        self.assertEqual(assistant.delivery_status, "pending")

    def test_human_review_drafts_are_not_streamed_to_customer(self):
        for status in ("pending_review", "needs_human"):
            with self.subTest(status=status):
                events = "".join(
                    _stream_reply(
                        {
                            "conversation_id": "conversation-pending",
                            "message_id": "reply-pending",
                            "reply": {
                                "text": "Draft content that must not be sent.",
                                "status": status,
                                "citations": [],
                            },
                        }
                    )
                )

                self.assertNotIn("Draft content that must not be sent.", events)
                self.assertNotIn("event: token", events)
                self.assertIn('"status":"pending_review"', events)

    def test_human_review_draft_is_not_returned_by_chat_api(self):
        draft = "Draft content that must not be sent."
        result = {
            "conversation_id": "conversation-pending",
            "message_id": "reply-pending",
            "reply": {
                "text": draft,
                "status": "needs_human",
                "citations": [{"source": "internal"}],
            },
        }
        with patch("backend.api.chat.handle_message", return_value=result):
            response = post_chat(
                ChatRequest(channel="web", text="A customer question."),
                db=self.db,
            )

        self.assertNotIn(draft, response["reply"]["text"])
        self.assertEqual(response["reply"]["status"], "pending_review")
        self.assertEqual(response["reply"]["citations"], [])

    def test_email_review_context_migration_is_backward_compatible(self):
        legacy_engine = create_engine("sqlite://")
        try:
            with legacy_engine.begin() as connection:
                connection.exec_driver_sql(
                    "CREATE TABLE messages (id VARCHAR(36) PRIMARY KEY)"
                )
            upgrade(legacy_engine)
            columns = {
                column["name"] for column in inspect(legacy_engine).get_columns("messages")
            }
            self.assertIn("delivery_context_json", columns)
            upgrade(legacy_engine)
        finally:
            legacy_engine.dispose()


if __name__ == "__main__":
    unittest.main()
