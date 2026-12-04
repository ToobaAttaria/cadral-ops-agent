import imaplib
import json
import logging
import smtplib
import unittest
from datetime import timedelta, timezone
from unittest.mock import Mock, patch

import httpx
from fastapi import HTTPException
from sqlalchemy import create_engine, inspect
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from backend.agents.escalation import EscalationAgent
from backend.agents.memory import SharedMemory
from backend.channels.email_delivery import (
    EmailDeliveryError,
    build_reply_payload,
    send_email,
)
from backend.channels import email_poll
from backend.api.chat import ChatRequest, post_chat
from backend.config import settings
from backend.db.models import Base, Customer, Outbox, utc_now
from backend.db.migrations.phase6_outbox_delivery import upgrade
from backend.llm.client import (
    LLMClient,
    LLMClientError,
    LLMResponse,
    TokenUsage,
    _RetryableProviderError,
)
from backend.outbox import (
    enqueue_outbox,
    process_outbox_item,
    run_outbox_once,
    send_alert,
)


class PhaseSixBOutboxTests(unittest.TestCase):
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
            slack_webhook_url="",
            email_address="support@example.test",
            email_app_password="test-only-password",
            groq_api_key="test-only-key",
            llm_api_key="",
            gemini_api_key="",
            llm_fallback_provider="",
            llm_min_request_interval_seconds=0.0,
            outbox_max_attempts=3,
            outbox_base_delay_seconds=1.0,
            outbox_max_delay_seconds=30.0,
        )
        self.settings_patch.start()
        self.addCleanup(self.settings_patch.stop)

    def tearDown(self):
        self.db.close()
        Base.metadata.drop_all(self.engine)
        self.engine.dispose()

    def _enqueue_slack_alert(self) -> str:
        item_id = send_alert(
            "escalation",
            {
                "customer": "customer@example.test",
                "channel": "web",
                "summary": "A customer requested human assistance.",
                "conversation_id": "conversation-1",
            },
            idempotency_key="test-escalation-1",
            session=self.db,
            deliver=False,
        )
        self.db.commit()
        self.assertIsNotNone(item_id)
        return str(item_id)

    def test_escalation_is_durably_queued_with_required_slack_details(self):
        customer = Customer(
            id="customer-1",
            external_reference="CUS-UK-TEST1",
            email="customer@example.test",
            display_name="Test Customer",
        )
        self.db.add(customer)
        self.db.commit()
        incoming = SharedMemory(self.db).begin_message(
            channel="web",
            customer_email_or_id=customer.email,
            text="Please let a person help me.",
        )

        result, escalation = EscalationAgent(self.db).reply(
            text="Please let a person help me.",
            memory=incoming.memory,
            conversation=incoming.conversation,
        )
        self.db.commit()

        item = self.db.get(Outbox, result["alert_outbox_id"])
        payload = json.loads(item.payload_json)
        self.assertEqual(item.status, "pending")
        self.assertEqual(item.idempotency_key, f"escalation:{escalation.id}")
        self.assertIn("customer@example.test", payload["text"])
        self.assertIn("Channel: web", payload["text"])
        self.assertIn("Summary:", payload["text"])
        self.assertIn(f"Conversation: {incoming.conversation.id}", payload["text"])

    def test_missing_slack_webhook_warns_and_keeps_alert_pending(self):
        item_id = self._enqueue_slack_alert()

        with (
            self.assertLogs("backend.outbox", level="WARNING") as captured,
            patch("backend.outbox.httpx.post") as post,
        ):
            sent = process_outbox_item(
                item_id,
                session_factory=self.session_factory,
            )

        self.assertFalse(sent)
        post.assert_not_called()
        self.db.expire_all()
        item = self.db.get(Outbox, item_id)
        self.assertEqual(item.status, "pending")
        self.assertEqual(item.attempt_count, 0)
        self.assertEqual(item.last_error, "slack_webhook_not_configured")
        self.assertIn("slack_webhook_not_configured", "\n".join(captured.output))

    def test_slack_failure_is_retried_without_logging_webhook(self):
        settings.slack_webhook_url = "https://hooks.slack.invalid/test-secret"
        request = httpx.Request("POST", settings.slack_webhook_url)
        with (
            self.assertLogs("backend.outbox", level="WARNING") as captured,
            patch(
                "backend.outbox.httpx.post",
                side_effect=httpx.ConnectError("simulated network error", request=request),
            ) as post,
        ):
            item_id = send_alert(
                "system_error",
                {"component": "llm", "error_type": "TimeoutError"},
                idempotency_key="test-system-error",
                session=self.db,
                session_factory=self.session_factory,
            )

        self.assertIsNotNone(item_id)
        post.assert_called_once()
        self.assertEqual(post.call_args.kwargs["timeout"], 4.0)
        self.db.expire_all()
        item = self.db.get(Outbox, str(item_id))
        self.assertEqual(item.status, "pending")
        self.assertEqual(item.attempt_count, 1)
        self.assertEqual(item.last_error, "slack_connection_failed")
        next_attempt = item.next_attempt_at.replace(tzinfo=timezone.utc)
        self.assertGreater(next_attempt, utc_now() - timedelta(seconds=1))
        self.assertNotIn(settings.slack_webhook_url, "\n".join(captured.output))

    def test_httpx_request_log_redacts_the_slack_webhook(self):
        settings.slack_webhook_url = "https://hooks.slack.invalid/private-value"
        with self.assertLogs("httpx", level="INFO") as captured:
            logging.getLogger("httpx").info(
                "HTTP Request: POST %s",
                settings.slack_webhook_url,
            )
        self.assertNotIn(settings.slack_webhook_url, "\n".join(captured.output))
        self.assertIn("[redacted Slack webhook]", "\n".join(captured.output))

    def test_slack_alert_success_sends_formatted_message(self):
        settings.slack_webhook_url = "https://hooks.slack.invalid/test"
        item_id = self._enqueue_slack_alert()
        response = Mock(status_code=200, is_success=True)

        with patch("backend.outbox.httpx.post", return_value=response) as post:
            sent = process_outbox_item(
                item_id,
                session_factory=self.session_factory,
            )

        self.assertTrue(sent)
        self.db.expire_all()
        item = self.db.get(Outbox, item_id)
        self.assertEqual(item.status, "sent")
        self.assertIsNone(item.last_error)
        self.assertEqual(post.call_args.kwargs["json"]["text"].splitlines()[0], "Cadral escalation")

    def test_invalid_slack_webhook_is_failed_without_crashing(self):
        settings.slack_webhook_url = "not-a-valid-url"
        with patch(
            "backend.outbox.httpx.post",
            side_effect=httpx.InvalidURL("simulated invalid URL"),
        ):
            item_id = send_alert(
                "system_error",
                {"component": "api", "error_type": "ConnectionError"},
                idempotency_key="invalid-slack-hook",
                session=self.db,
                session_factory=self.session_factory,
            )
        self.assertIsNotNone(item_id)
        self.db.expire_all()
        item = self.db.get(Outbox, str(item_id))
        self.assertEqual(item.status, "failed")
        self.assertEqual(item.last_error, "slack_invalid_webhook")

    def test_expired_item_at_attempt_limit_is_marked_failed(self):
        item_id = self._enqueue_slack_alert()
        item = self.db.get(Outbox, item_id)
        item.attempt_count = item.max_attempts
        item.lease_until = utc_now() - timedelta(seconds=1)
        self.db.commit()

        summary = run_outbox_once(session_factory=self.session_factory)

        self.assertEqual(summary["processed"], 1)
        self.assertEqual(summary["failed"], 1)
        self.db.expire_all()
        item = self.db.get(Outbox, item_id)
        self.assertEqual(item.status, "failed")
        self.assertEqual(item.last_error, "max_attempts_exhausted")

    def test_email_sender_uses_mock_smtp_and_sanitizes_provider_errors(self):
        payload = build_reply_payload(
            sender="customer@example.test",
            subject="Return question",
            original_message_id="<message@example.test>",
            assistant_message_id="assistant-1",
            reply={
                "text": "You can return the item within 30 days [1].",
                "citations": [{"id": 1, "source": "https://example.test/returns", "page": 2}],
            },
        )
        smtp_client = Mock()
        with patch(
            "backend.channels.email_delivery.smtplib.SMTP_SSL",
            return_value=smtp_client,
        ) as smtp_factory:
            send_email(payload)
        smtp_factory.assert_called_once()
        sent_message = smtp_client.send_message.call_args.args[0]
        self.assertEqual(sent_message["To"], "customer@example.test")
        self.assertIn("https://example.test/returns, page 2", sent_message.get_content())

        smtp_client.login.side_effect = smtplib.SMTPAuthenticationError(
            535,
            b"private provider response",
        )
        with (
            patch(
                "backend.channels.email_delivery.smtplib.SMTP_SSL",
                return_value=smtp_client,
            ),
            self.assertRaises(EmailDeliveryError) as captured,
        ):
            send_email(payload)
        self.assertEqual(str(captured.exception), "smtp_permanent_rejection")
        self.assertFalse(captured.exception.retryable)
        self.assertNotIn("private provider response", str(captured.exception))

    def test_worker_stores_successful_llm_retry_result(self):
        item = enqueue_outbox(
            self.db,
            kind="llm_retry",
            destination="groq",
            idempotency_key="llm-retry:test",
            payload={
                "provider": "groq",
                "model": "test-model",
                "messages": [{"role": "user", "content": "test prompt"}],
            },
        )
        self.db.commit()
        response = LLMResponse(
            text="recovered answer",
            tokens=TokenUsage(2, 3, 5),
            latency_ms=7,
            tool_calls=[],
            model="test-model",
            provider="groq",
        )

        with patch("backend.llm.client.LLMClient") as llm:
            llm.return_value.generate.return_value = response
            sent = process_outbox_item(
                item.id,
                session_factory=self.session_factory,
            )

        self.assertTrue(sent)
        llm.assert_called_once_with(
            provider="groq",
            model="test-model",
            queue_failed_calls=False,
            max_retries=0,
        )
        self.db.expire_all()
        item = self.db.get(Outbox, item.id)
        self.assertEqual(item.status, "sent")
        self.assertEqual(json.loads(item.result_json)["text"], "recovered answer")

    def test_exhausted_llm_call_is_queued_and_alerted(self):
        client = LLMClient(
            provider="groq",
            model="test-model",
            api_key="unit-test-key",
        )
        messages = [{"role": "user", "content": "test prompt"}]
        with (
            patch.object(
                client,
                "_generate_groq",
                side_effect=_RetryableProviderError("simulated provider outage"),
            ),
            patch("backend.llm.client.time.sleep"),
            patch(
                "backend.outbox.queue_failed_llm_call",
                return_value="retry-job-1",
            ) as queue_call,
            patch("backend.outbox.send_alert") as alert,
            self.assertRaises(LLMClientError),
        ):
            client.generate(messages)

        queue_call.assert_called_once()
        self.assertEqual(queue_call.call_args.kwargs["messages"], messages)
        alert.assert_called_once()
        self.assertEqual(alert.call_args.args[0], "llm_failure")
        self.assertEqual(alert.call_args.kwargs["idempotency_key"], "llm-failure:retry-job-1")

    def test_missing_llm_credentials_emit_a_safe_alert(self):
        settings.groq_api_key = ""
        settings.llm_api_key = ""
        with (
            patch("backend.outbox.send_alert") as alert,
            self.assertRaises(LLMClientError),
        ):
            LLMClient(provider="groq", model="test-model")
        alert.assert_called_once()
        self.assertEqual(alert.call_args.args[0], "llm_failure")
        self.assertEqual(
            alert.call_args.args[1]["error_type"],
            "missing_credentials",
        )

    def test_imap_failure_queues_system_alert_without_provider_details(self):
        imap_client = Mock()
        imap_client.login.side_effect = imaplib.IMAP4.error(
            "private provider diagnostic"
        )
        with patch("backend.channels.email_poll.send_alert") as alert:
            with self.assertRaises(email_poll.EmailPollError):
                email_poll.poll_once(
                    session_factory=self.session_factory,
                    imap_factory=Mock(return_value=imap_client),
                    sleep=Mock(),
                )
        alert.assert_called_once()
        self.assertEqual(alert.call_args.args[0], "imap_failure")
        self.assertNotIn(
            "private provider diagnostic",
            repr(alert.call_args),
        )

    def test_chat_api_failure_queues_safe_system_alert(self):
        with (
            patch(
                "backend.api.chat.handle_message",
                side_effect=RuntimeError("private API diagnostic"),
            ),
            patch("backend.api.chat.send_alert") as alert,
            self.assertRaises(HTTPException) as captured,
        ):
            post_chat(ChatRequest(channel="web", text="Hello"), self.db)

        self.assertEqual(captured.exception.status_code, 500)
        alert.assert_called_once()
        self.assertEqual(alert.call_args.args[0], "api_failure")
        self.assertNotIn("private API diagnostic", repr(alert.call_args))

    def test_outbox_migration_adds_retry_fields_and_normalizes_statuses(self):
        legacy_engine = create_engine("sqlite://")
        try:
            with legacy_engine.begin() as connection:
                connection.exec_driver_sql(
                    "CREATE TABLE outbox ("
                    "id VARCHAR(36) PRIMARY KEY, "
                    "kind VARCHAR(50) NOT NULL, "
                    "destination VARCHAR(255), "
                    "payload_json TEXT, "
                    "status VARCHAR(20) NOT NULL, "
                    "attempt_count INTEGER NOT NULL DEFAULT 0, "
                    "next_attempt_at TIMESTAMP, "
                    "created_at TIMESTAMP NOT NULL, "
                    "updated_at TIMESTAMP NOT NULL)"
                )
                connection.exec_driver_sql(
                    "INSERT INTO outbox (id, kind, status, created_at, updated_at) "
                    "VALUES ('old-pending', 'email', 'retrying', CURRENT_TIMESTAMP, CURRENT_TIMESTAMP), "
                    "('old-sent', 'slack', 'success', CURRENT_TIMESTAMP, CURRENT_TIMESTAMP), "
                    "('old-failed', 'email', 'dead_letter', CURRENT_TIMESTAMP, CURRENT_TIMESTAMP)"
                )

            upgrade(legacy_engine)

            columns = {
                column["name"]
                for column in inspect(legacy_engine).get_columns("outbox")
            }
            self.assertTrue(
                {
                    "max_attempts",
                    "idempotency_key",
                    "lease_until",
                    "last_error",
                    "result_json",
                }.issubset(columns)
            )
            with legacy_engine.connect() as connection:
                statuses = dict(
                    connection.exec_driver_sql(
                        "SELECT id, status FROM outbox"
                    ).fetchall()
                )
            self.assertEqual(
                statuses,
                {
                    "old-pending": "pending",
                    "old-sent": "sent",
                    "old-failed": "failed",
                },
            )
        finally:
            legacy_engine.dispose()


if __name__ == "__main__":
    unittest.main()
