import smtplib
import unittest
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
from backend.config import settings
from backend.db.database import get_db
from backend.db.models import Base, Conversation, Message
from backend.llm.client import LLMResponse, TokenUsage
from backend.main import app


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
        smtp_client = Mock()
        handler, calls = self._chat_handler()

        summary = email_poll.poll_once(
            chat_handler=handler,
            session_factory=self.session_factory,
            imap_factory=Mock(return_value=imap_client),
            smtp_factory=Mock(return_value=smtp_client),
            sleep=lambda _delay: None,
        )

        self.assertEqual(summary.received, 1)
        self.assertEqual(summary.sent, 1, summary)
        self.assertEqual(calls[0]["channel"], "email")
        self.assertEqual(calls[0]["idempotency_key"], "<incoming-1@example.test>")
        outbound = smtp_client.send_message.call_args.args[0]
        self.assertEqual(outbound["To"], "customer@example.test")
        self.assertIn("https://example.test/returns, page 2", outbound.get_content())
        assistant = self.db.scalar(
            select(Message).where(Message.role == "assistant")
        )
        self.assertEqual(assistant.delivery_status, "sent")
        customer = self.db.scalar(
            select(Message).where(Message.role == "customer")
        )
        self.assertEqual(customer.delivery_status, "sent")

        repeated_imap = self._imap_client(raw_message)
        repeated_smtp = Mock()
        repeated_summary = email_poll.poll_once(
            chat_handler=handler,
            session_factory=self.session_factory,
            imap_factory=Mock(return_value=repeated_imap),
            smtp_factory=Mock(return_value=repeated_smtp),
            sleep=lambda _delay: None,
        )
        self.assertEqual(repeated_summary.received, 1)
        self.assertEqual(repeated_summary.sent, 0)
        self.assertEqual(len(calls), 2)
        repeated_smtp.send_message.assert_not_called()
        self.assertEqual(
            self.db.scalar(select(func.count()).select_from(Message).where(Message.role == "customer")),
            1,
        )

    def test_human_review_reply_is_persisted_pending_without_smtp(self):
        imap_client = self._imap_client(self._raw_email())
        handler, _calls = self._chat_handler(status="needs_human")
        smtp_factory = Mock(side_effect=AssertionError("SMTP must not be used"))

        summary = email_poll.poll_once(
            chat_handler=handler,
            session_factory=self.session_factory,
            imap_factory=Mock(return_value=imap_client),
            smtp_factory=smtp_factory,
            sleep=lambda _delay: None,
        )

        self.assertEqual(summary.pending_human, 1)
        smtp_factory.assert_not_called()
        assistant = self.db.scalar(
            select(Message).where(Message.role == "assistant")
        )
        self.assertEqual(assistant.delivery_status, "pending")
        imap_client.uid.assert_called_with("store", "41", "+FLAGS", "(\\Seen)")

    def test_transient_smtp_failure_is_retried(self):
        imap_client = self._imap_client(self._raw_email())
        smtp_client = Mock()
        smtp_client.send_message.side_effect = [
            smtplib.SMTPServerDisconnected("private diagnostic"),
            {},
        ]
        handler, _calls = self._chat_handler()

        summary = email_poll.poll_once(
            chat_handler=handler,
            session_factory=self.session_factory,
            imap_factory=Mock(return_value=imap_client),
            smtp_factory=Mock(return_value=smtp_client),
            sleep=lambda _delay: None,
        )

        self.assertEqual(summary.sent, 1, summary)
        self.assertEqual(smtp_client.send_message.call_count, 2)

    def test_permanent_smtp_failure_keeps_reply_pending_and_message_unread(self):
        imap_client = self._imap_client(self._raw_email())
        smtp_client = Mock()
        smtp_client.send_message.side_effect = smtplib.SMTPAuthenticationError(
            535,
            b"do-not-log-this-provider-response",
        )
        handler, _calls = self._chat_handler()

        with self.assertLogs(email_poll.LOGGER, level="ERROR") as captured:
            summary = email_poll.poll_once(
                chat_handler=handler,
                session_factory=self.session_factory,
                imap_factory=Mock(return_value=imap_client),
                smtp_factory=Mock(return_value=smtp_client),
                sleep=lambda _delay: None,
            )

        self.assertEqual(summary.failed, 1)
        self.assertEqual(smtp_client.send_message.call_count, 1)
        self.assertNotIn("do-not-log-this-provider-response", "\n".join(captured.output))
        assistant = self.db.scalar(
            select(Message).where(Message.role == "assistant")
        )
        self.assertEqual(assistant.delivery_status, "pending")
        self.assertNotIn("store", [call.args[0] for call in imap_client.uid.call_args_list])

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
