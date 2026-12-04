import json
import unittest
from datetime import timedelta
from email.message import EmailMessage
from unittest.mock import Mock, patch

from fastapi.testclient import TestClient
from sqlalchemy import create_engine, func, select
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from backend.agents.memory import SharedMemory
from backend.agents.orchestrator import AgentOrchestrator
from backend.agents.router import RouteDecision, RouterResult
from backend.channels import email_poll
from backend.channels.email_delivery import EmailDeliveryError
from backend.config import settings
from backend.db.database import get_db
from backend.db.models import Base, Conversation, Message, Outbox, utc_now
from backend.llm.client import LLMResponse, TokenUsage
from backend.main import app
from backend.outbox import run_outbox_once


class PhaseSixEmailTests(unittest.TestCase):
    def setUp(self):
        self.engine = create_engine(
            "sqlite://",
            connect_args={"check_same_thread": False},
            poolclass=StaticPool,
        )
        Base.metadata.create_all(self.engine)
        self.session_factory = sessionmaker(bind=self.engine, expire_on_commit=False)
        self.db = self.session_factory()
        self.settings_patch = patch.multiple(
            settings,
            email_address="support@example.test",
            email_app_password="test-only-password",
            slack_webhook_url="",
        )
        self.settings_patch.start()
        self.addCleanup(self.settings_patch.stop)

    def tearDown(self):
        self.db.close()
        Base.metadata.drop_all(self.engine)
        self.engine.dispose()

    def _raw_email(self, message_id: str = "<incoming-1@example.test>") -> bytes:
        message = EmailMessage()
        message["From"] = "Customer Example <customer@example.test>"
        message["To"] = "support@example.test"
        message["Message-ID"] = message_id
        message["Subject"] = "Return question"
        message.set_content("What is your return policy?")
        return message.as_bytes()

    def _imap_client(self, raw_message: bytes) -> Mock:
        client = Mock()
        client.login.return_value = (b"OK", [b""])
        client.select.return_value = (b"OK", [b"1"])
        client.uid.side_effect = [
            (b"OK", [b"41"]),
            (b"OK", [(b"41 (BODY[])", raw_message)]),
            (b"OK", [b"41 (FLAGS (\\Seen))"]),
        ]
        return client

    def _chat_handler(self, *, status: str = "success"):
        calls = []

        def handle(**kwargs):
            calls.append(kwargs)
            incoming = SharedMemory(self.db).begin_message(
                channel=kwargs["channel"],
                customer_email_or_id=kwargs["customer_email_or_id"],
                text=kwargs["text"],
                idempotency_key=kwargs["idempotency_key"],
            )
            if incoming.prior_reply is not None:
                reply_message = incoming.prior_reply
            else:
                reply_message = SharedMemory(self.db).save_assistant_message(
                    conversation=incoming.conversation,
                    source_message=incoming.message,
                    text="You can return an item within 30 days [1].",
                    status=status,
                )
            return {
                "message_id": reply_message.id,
                "reply": {
                    "text": reply_message.content,
                    "citations": [
                        {
                            "id": 1,
                            "source": "https://example.test/returns",
                            "page": 2,
                        }
                    ],
                    "status": status,
                },
            }

        return handle, calls

    def test_email_is_processed_and_reply_is_sent_with_idempotency(self):
        raw_message = self._raw_email()
        imap_client = self._imap_client(raw_message)
        handler, calls = self._chat_handler()

        with patch("backend.outbox.send_email") as send_email:
            summary = email_poll.poll_once(
                chat_handler=handler,
                session_factory=self.session_factory,
                imap_factory=Mock(return_value=imap_client),
                sleep=lambda _delay: None,
            )

            self.assertEqual(summary.received, 1)
            self.assertEqual(summary.sent, 1, summary)
            self.assertEqual(calls[0]["channel"], "email")
            self.assertEqual(calls[0]["idempotency_key"], "<incoming-1@example.test>")
            payload = send_email.call_args.args[0]
            self.assertEqual(payload["to"], "customer@example.test")
            self.assertIn("https://example.test/returns, page 2", payload["body"])
            assistant = self.db.scalar(
                select(Message).where(Message.role == "assistant")
            )
            self.assertEqual(assistant.delivery_status, "sent")
            customer = self.db.scalar(
                select(Message).where(Message.role == "customer")
            )
            self.assertEqual(customer.delivery_status, "sent")

            repeated_imap = self._imap_client(raw_message)
            repeated_summary = email_poll.poll_once(
                chat_handler=handler,
                session_factory=self.session_factory,
                imap_factory=Mock(return_value=repeated_imap),
                sleep=lambda _delay: None,
            )
            self.assertEqual(repeated_summary.received, 1)
            self.assertEqual(repeated_summary.sent, 0)
            self.assertEqual(len(calls), 2)
            send_email.assert_called_once()
        self.assertEqual(
            self.db.scalar(select(func.count()).select_from(Message).where(Message.role == "customer")),
            1,
        )

    def test_human_review_reply_is_persisted_pending_without_smtp(self):
        imap_client = self._imap_client(self._raw_email())
        handler, _calls = self._chat_handler(status="needs_human")

        with patch("backend.outbox.send_email") as send_email:
            summary = email_poll.poll_once(
                chat_handler=handler,
                session_factory=self.session_factory,
                imap_factory=Mock(return_value=imap_client),
                sleep=lambda _delay: None,
            )

        self.assertEqual(summary.pending_human, 1)
        send_email.assert_not_called()
        self.assertIsNone(self.db.scalar(select(Outbox)))
        assistant = self.db.scalar(
            select(Message).where(Message.role == "assistant")
        )
        self.assertEqual(assistant.delivery_status, "pending")
        self.assertEqual(
            json.loads(assistant.delivery_context_json),
            {
                "sender": "customer@example.test",
                "subject": "Return question",
                "original_message_id": "<incoming-1@example.test>",
            },
        )
        imap_client.uid.assert_called_with("store", "41", "+FLAGS", "(\\Seen)")

    def test_automated_and_bulk_emails_are_skipped_and_marked_seen(self):
        filtered_messages = (
            ("noreply@example.test", {}),
            ("news@example.test", {"Precedence": "bulk"}),
            ("news@example.test", {"List-Unsubscribe": "<mailto:leave@example.test>"}),
        )
        handler, calls = self._chat_handler()

        with patch("backend.outbox.send_email") as send_email:
            for index, (sender, headers) in enumerate(filtered_messages, start=1):
                with self.subTest(sender=sender, headers=headers):
                    message = EmailMessage()
                    message["From"] = sender
                    message["To"] = "support@example.test"
                    message["Message-ID"] = f"<filtered-{index}@example.test>"
                    message["Subject"] = "Automated message"
                    for header, value in headers.items():
                        message[header] = value
                    message.set_content("This message must be ignored.")
                    imap_client = self._imap_client(message.as_bytes())

                    summary = email_poll.poll_once(
                        chat_handler=handler,
                        session_factory=self.session_factory,
                        imap_factory=Mock(return_value=imap_client),
                        sleep=lambda _delay: None,
                    )

                    self.assertEqual(summary.skipped, 1)
                    self.assertEqual(summary.received, 1)
                    imap_client.uid.assert_called_with(
                        "store",
                        "41",
                        "+FLAGS",
                        "(\\Seen)",
                    )

        self.assertEqual(calls, [])
        send_email.assert_not_called()
        self.assertEqual(
            self.db.scalar(
                select(func.count())
                .select_from(Message)
                .where(Message.role == "customer")
            ),
            0,
        )

    def test_application_lifespan_initializes_database_and_operator_users(self):
        with (
            patch("backend.main.initialize_database") as initialize_database,
            patch("backend.main.seed_operator_users") as seed_operator_users,
        ):
            with TestClient(app):
                initialize_database.assert_called_once_with()
                seed_operator_users.assert_called_once_with()

    def test_transient_smtp_failure_is_queued_and_worker_retries(self):
        imap_client = self._imap_client(self._raw_email())
        handler, _calls = self._chat_handler()

        with (
            patch(
                "backend.outbox.send_email",
                side_effect=[
                    EmailDeliveryError("smtp_connection_failed", retryable=True),
                    None,
                ],
            ) as send_email,
            patch("backend.outbox.send_alert"),
        ):
            summary = email_poll.poll_once(
                chat_handler=handler,
                session_factory=self.session_factory,
                imap_factory=Mock(return_value=imap_client),
                sleep=lambda _delay: None,
            )
            self.assertEqual(summary.queued, 1, summary)
            assistant = self.db.scalar(
                select(Message).where(Message.role == "assistant")
            )
            self.assertEqual(assistant.delivery_status, "queued")
            self.assertIn(
                ("store", "41", "+FLAGS", "(\\Seen)"),
                [call.args for call in imap_client.uid.call_args_list],
            )

            outbox_item = self.db.scalar(select(Outbox))
            outbox_item.next_attempt_at = utc_now() - timedelta(seconds=1)
            self.db.commit()
            retry_summary = run_outbox_once(session_factory=self.session_factory)
            self.assertEqual(retry_summary["sent"], 1)
            self.assertEqual(send_email.call_count, 2)
            self.db.refresh(assistant)
            self.assertEqual(assistant.delivery_status, "sent")

    def test_permanent_smtp_failure_is_failed_without_logging_provider_text(self):
        imap_client = self._imap_client(self._raw_email())
        handler, _calls = self._chat_handler()

        with (
            self.assertLogs("backend.outbox", level="WARNING") as captured,
            patch(
                "backend.outbox.send_email",
                side_effect=EmailDeliveryError(
                    "smtp_permanent_rejection",
                    retryable=False,
                ),
            ) as send_email,
            patch("backend.outbox.send_alert"),
        ):
            summary = email_poll.poll_once(
                chat_handler=handler,
                session_factory=self.session_factory,
                imap_factory=Mock(return_value=imap_client),
                sleep=lambda _delay: None,
            )

        self.assertEqual(summary.failed, 1)
        self.assertEqual(send_email.call_count, 1)
        self.assertNotIn("provider-response", "\n".join(captured.output))
        assistant = self.db.scalar(
            select(Message).where(Message.role == "assistant")
        )
        self.assertEqual(assistant.delivery_status, "failed")
        self.assertIn(
            ("store", "41", "+FLAGS", "(\\Seen)"),
            [call.args for call in imap_client.uid.call_args_list],
        )

    def test_post_chat_accepts_web_and_runs_the_orchestrator(self):
        router = Mock()
        router.route.return_value = RouterResult(
            decision=RouteDecision(
                intent="support",
                confidence=0.95,
                reason="General support question",
            ),
            response=LLMResponse(
                text='{"intent":"support"}',
                tokens=TokenUsage(2, 2, 4),
                latency_ms=3,
                tool_calls=[],
                model="mock-model",
                provider="groq",
            ),
        )
        support = Mock()
        support.reply.return_value = {
            "answer": "I can help with that.",
            "citations": [],
            "confidence": 0.9,
            "status": "success",
            "tokens": {"prompt": 2, "completion": 2, "total": 4},
            "latency_ms": 3,
            "provider": "groq",
            "model": "mock-model",
        }
        orchestrator = AgentOrchestrator(
            self.db,
            router=router,
            support=support,
        )

        def override_db():
            yield self.db

        previous_override = app.dependency_overrides.get(get_db)
        app.dependency_overrides[get_db] = override_db
        try:
            with TestClient(app) as client:
                with patch(
                    "backend.agents.orchestrator.AgentOrchestrator",
                    return_value=orchestrator,
                ):
                    response = client.post(
                        "/chat",
                        json={"channel": "web", "text": "Can you help me?"},
                    )
        finally:
            if previous_override is None:
                app.dependency_overrides.pop(get_db, None)
            else:
                app.dependency_overrides[get_db] = previous_override

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["route"], "support")
        self.assertEqual(response.json()["reply"]["text"], "I can help with that.")
        router.route.assert_called_once()
        support.reply.assert_called_once()
        conversation = self.db.scalar(select(Conversation))
        self.assertEqual(conversation.channel, "web")
