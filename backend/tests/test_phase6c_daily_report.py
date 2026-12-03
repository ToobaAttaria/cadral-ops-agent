import contextlib
import io
import json
import unittest
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal
from unittest.mock import Mock, patch

from sqlalchemy import create_engine, func, select
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from backend.channels.email_delivery import EmailDeliveryError, send_email
from backend.config import settings
from backend.db.models import (
    AgentTrace,
    Base,
    Conversation,
    Customer,
    Escalation,
    Feedback,
    Message,
    Order,
    Outbox,
    Refund,
    ToolCall,
    User,
    utc_now,
)
from backend.reports import daily
from backend.outbox import process_outbox_item


REPORT_DATE = date(2026, 12, 2)
DAY_START = datetime(2026, 12, 2, tzinfo=timezone.utc)


class PhaseSixCDailyReportTests(unittest.TestCase):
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
            report_recipient="manager@example.test",
            report_hour_utc=8,
            email_address="support@example.test",
            email_app_password="test-only-password",
            groq_input_price_per_million_usd=Decimal("1"),
            groq_output_price_per_million_usd=Decimal("2"),
            outbox_max_attempts=3,
        )
        self.settings_patch.start()
        self.addCleanup(self.settings_patch.stop)

    def tearDown(self):
        self.db.close()
        Base.metadata.drop_all(self.engine)
        self.engine.dispose()

    def _add_message_with_traces(
        self,
        *,
        suffix: str,
        channel: str,
        route: str,
        hour: int,
        response_seconds: int,
        tokens: tuple[tuple[int, int], tuple[int, int]],
        report_date: date = REPORT_DATE,
    ) -> tuple[Conversation, Message]:
        customer = Customer(
            id=f"customer-{suffix}",
            external_reference=f"CUS-TEST-{suffix}",
            email=f"{suffix}@example.test",
            display_name="Test Customer",
        )
        conversation_id = f"conversation-{suffix}"
        conversation = Conversation(
            id=conversation_id,
            customer_id=customer.id,
            channel=channel,
            status="open",
            created_at=datetime(
                report_date.year,
                report_date.month,
                report_date.day,
                hour,
                tzinfo=timezone.utc,
            ),
        )
        message = Message(
            id=f"message-{suffix}",
            conversation_id=conversation_id,
            role="customer",
            content="Test question",
            channel=channel,
            created_at=conversation.created_at,
        )
        self.db.add_all([customer, conversation, message])
        first_started = conversation.created_at
        last_finished = first_started + timedelta(seconds=response_seconds)
        for specialist, token_counts, started_at, finished_at in (
            (
                "router",
                tokens[0],
                first_started,
                first_started + timedelta(seconds=1),
            ),
            (
                route,
                tokens[1],
                first_started + timedelta(seconds=1),
                last_finished,
            ),
        ):
            self.db.add(
                AgentTrace(
                    id=f"trace-{suffix}-{specialist}",
                    conversation_id=conversation_id,
                    message_id=message.id,
                    router_agent="api-router-v1",
                    route=route,
                    specialist=specialist,
                    status="success",
                    provider="groq",
                    input_tokens=token_counts[0],
                    output_tokens=token_counts[1],
                    started_at=started_at,
                    finished_at=finished_at,
                    created_at=started_at,
                )
            )
        return conversation, message

    def test_report_aggregates_daily_operations_and_feedback(self):
        _, message = self._add_message_with_traces(
            suffix="web",
            channel="web",
            route="support",
            hour=10,
            response_seconds=3,
            tokens=((1000, 100), (2000, 300)),
        )
        _, second_message = self._add_message_with_traces(
            suffix="email",
            channel="email",
            route="orders",
            hour=12,
            response_seconds=5,
            tokens=((2000, 500), (1000, 100)),
        )
        customer = self.db.get(Customer, "customer-web")
        order = Order(
            id="order-report",
            order_number="CAD-REPORT-1",
            customer_id=customer.id,
            status="delivered",
            subtotal_minor=10000,
            shipping_minor=0,
            refund_minor=1250,
            currency="GBP",
            payment_status="partially_refunded",
            created_at=DAY_START,
        )
        self.db.add(order)
        order_trace = self.db.get(AgentTrace, "trace-web-support")
        tool_call = ToolCall(
            id="tool-report-refund",
            agent_trace_id=order_trace.id,
            tool_name="issue_refund",
            request_hash="a" * 64,
            idempotency_key="report-refund-key",
            status="success",
            started_at=DAY_START,
            finished_at=DAY_START + timedelta(seconds=1),
        )
        self.db.add(tool_call)
        self.db.flush()
        self.db.add(
            Refund(
                id="refund-report",
                order_id=order.id,
                tool_call_id=tool_call.id,
                amount_minor=1250,
                currency="GBP",
                reason="Test refund",
                idempotency_key="refund-report-key",
                created_at=DAY_START + timedelta(hours=13),
            )
        )
        self.db.add(
            Escalation(
                id="escalation-report",
                conversation_id="conversation-web",
                customer_id=customer.id,
                reason="angry",
                summary="Test escalation",
                status="open",
                created_at=DAY_START + timedelta(hours=14),
            )
        )
        reviewer = User(
            id="reviewer-report",
            email="reviewer@example.test",
            role="agent",
            display_name="Reviewer",
        )
        self.db.add(reviewer)
        for index, (action, reviewed_message) in enumerate(
            (
                ("approved", message),
                ("edited", second_message),
                ("rejected", message),
            )
        ):
            self.db.add(
                Feedback(
                    id=f"feedback-report-{index}",
                    message_id=reviewed_message.id,
                    reviewer_id=reviewer.id,
                    action=action,
                    original_text="Answer",
                    created_at=DAY_START + timedelta(hours=15 + index),
                )
            )
        self.db.commit()

        report = daily.build_daily_report(self.db, REPORT_DATE)

        self.assertEqual(report.conversation_count, 2)
        self.assertEqual(dict(report.conversation_volume), {"web": 1, "email": 1})
        self.assertEqual(dict(report.top_intents), {"support": 1, "orders": 1})
        self.assertEqual(report.refund_count, 1)
        self.assertEqual(report.refund_total_gbp, Decimal("12.50"))
        self.assertEqual(report.escalation_count, 1)
        self.assertEqual(report.ai_accuracy_percent, Decimal("33.3"))
        self.assertEqual(report.average_response_seconds, Decimal("4.00"))
        self.assertEqual(report.input_tokens, 6000)
        self.assertEqual(report.output_tokens, 1000)
        self.assertEqual(report.token_cost_usd, Decimal("0.008000"))

    def test_missing_feedback_and_unpriced_provider_are_reported_honestly(self):
        self._add_message_with_traces(
            suffix="gemini",
            channel="web",
            route="support",
            hour=9,
            response_seconds=2,
            tokens=((5, 2), (7, 3)),
        )
        for trace in self.db.scalars(select(AgentTrace)):
            trace.provider = "gemini"
        self.db.commit()

        report = daily.build_daily_report(self.db, REPORT_DATE)
        text = daily.render_text_report(report)

        self.assertIsNone(report.ai_accuracy_percent)
        self.assertIn("not enough feedback yet", text)
        self.assertIsNone(report.token_cost_usd)
        self.assertEqual(report.unpriced_providers, ("gemini",))
        self.assertIn("pricing not configured for gemini", text)

    def test_report_email_is_html_plain_text_and_idempotent_per_date(self):
        report = daily.build_daily_report(self.db, REPORT_DATE)
        with patch("backend.outbox.send_email") as send_email:
            first_id, first_status = daily.queue_report_email(
                report,
                session_factory=self.session_factory,
            )
            second_id, second_status = daily.queue_report_email(
                report,
                session_factory=self.session_factory,
            )

        self.assertEqual(first_id, second_id)
        self.assertEqual((first_status, second_status), ("sent", "sent"))
        send_email.assert_called_once()
        payload = send_email.call_args.args[0]
        self.assertEqual(payload["to"], "manager@example.test")
        self.assertIn("not enough feedback yet", payload["body"])
        self.assertIn("<html", payload["html_body"])
        self.assertTrue(payload["message_id"].startswith("<cadral-daily-2026-12-02@"))
        item = self.db.get(Outbox, first_id)
        self.assertEqual(item.kind, "email")
        self.assertEqual(item.idempotency_key, "daily-management-report:2026-12-02")
        self.assertEqual(
            self.db.scalar(select(func.count(Outbox.id))),
            1,
        )
        self.assertEqual(json.loads(item.payload_json)["to"], "manager@example.test")

    def test_generic_email_delivery_has_plain_and_html_mime_parts(self):
        smtp_client = Mock()
        payload = {
            "from": "support@example.test",
            "to": "manager@example.test",
            "subject": "Daily report",
            "message_id": "<daily@example.test>",
            "body": "Plain-text report",
            "html_body": "<html><body>HTML report</body></html>",
        }

        with patch(
            "backend.channels.email_delivery.smtplib.SMTP_SSL",
            return_value=smtp_client,
        ):
            send_email(payload)

        message = smtp_client.send_message.call_args.args[0]
        self.assertEqual(message.get_content_type(), "multipart/alternative")
        self.assertEqual(
            [part.get_content_type() for part in message.iter_parts()],
            ["text/plain", "text/html"],
        )

    def test_report_email_uses_outbox_retry_after_transient_smtp_failure(self):
        report = daily.build_daily_report(self.db, REPORT_DATE)
        with (
            patch("backend.outbox.send_alert"),
            patch(
                "backend.outbox.send_email",
                side_effect=[
                    EmailDeliveryError("smtp_connection_failed", retryable=True),
                    None,
                ],
            ) as send_email,
        ):
            item_id, status = daily.queue_report_email(
                report,
                session_factory=self.session_factory,
            )
            self.assertEqual(status, "pending")
            item = self.db.get(Outbox, item_id)
            item.next_attempt_at = utc_now() - timedelta(seconds=1)
            self.db.commit()

            delivered = process_outbox_item(
                item_id,
                session_factory=self.session_factory,
            )

        self.assertTrue(delivered)
        self.assertEqual(send_email.call_count, 2)
        self.db.expire_all()
        self.assertEqual(self.db.get(Outbox, item_id).status, "sent")

    def test_html_report_escapes_dynamic_labels(self):
        report = daily.DailyReport(
            report_date=REPORT_DATE,
            conversation_count=1,
            conversation_volume=(("<script>alert(1)</script>", 1),),
            top_intents=(("support", 1),),
            refund_count=0,
            refund_total_gbp=Decimal("0.00"),
            escalation_count=0,
            feedback_counts=(("approved", 0), ("edited", 0), ("rejected", 0)),
            ai_accuracy_percent=None,
            average_response_seconds=None,
            input_tokens=0,
            output_tokens=0,
            token_cost_usd=Decimal("0"),
            unpriced_providers=(),
        )

        rendered = daily.render_html_report(report)

        self.assertNotIn("<script>alert(1)</script>", rendered)
        self.assertIn("&lt;script&gt;alert(1)&lt;/script&gt;", rendered)

    def test_dry_run_prints_report_without_queuing_email(self):
        output = io.StringIO()
        with (
            patch.object(daily, "initialize_database"),
            patch.object(daily, "SessionLocal", self.session_factory),
            patch.object(daily, "queue_report_email") as queue_email,
            contextlib.redirect_stdout(output),
        ):
            exit_code = daily.main(["--date", "2026-12-02", "--dry-run"])

        self.assertEqual(exit_code, 0)
        self.assertIn("not enough feedback yet", output.getvalue())
        self.assertIn("£0.00", output.getvalue())
        queue_email.assert_not_called()

    def test_scheduler_chooses_next_utc_run_and_previous_report_day(self):
        before_hour = datetime(2026, 12, 3, 7, 0, tzinfo=timezone.utc)
        after_hour = datetime(2026, 12, 3, 9, 0, tzinfo=timezone.utc)

        self.assertEqual(
            daily._next_run_at(before_hour, 8),
            datetime(2026, 12, 3, 8, 0, tzinfo=timezone.utc),
        )
        self.assertEqual(
            daily._next_run_at(after_hour, 8),
            datetime(2026, 12, 4, 8, 0, tzinfo=timezone.utc),
        )
        with self.assertRaisesRegex(ValueError, "REPORT_HOUR_UTC"):
            daily._next_run_at(before_hour, 24)


if __name__ == "__main__":
    unittest.main()
