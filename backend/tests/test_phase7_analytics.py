import unittest
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal
from unittest.mock import patch

from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from backend.api.analytics import router as analytics_router
from backend.auth import get_current_user
from backend.config import settings
from backend.db.database import get_db
from backend.db.models import (
    AgentTrace,
    Base,
    Conversation,
    Customer,
    Escalation,
    Feedback,
    Message,
    Order,
    Refund,
    ToolCall,
    User,
)


DAY_START = datetime(2026, 12, 1, tzinfo=timezone.utc)


class PhaseSevenAnalyticsTests(unittest.TestCase):
    def setUp(self):
        self.engine = create_engine(
            "sqlite://",
            connect_args={"check_same_thread": False},
            poolclass=StaticPool,
        )
        Base.metadata.create_all(self.engine)
        self.session_factory = sessionmaker(bind=self.engine, expire_on_commit=False)
        self.db = self.session_factory()
        self.admin = User(
            id="analytics-admin",
            email="admin@example.test",
            role="admin",
            display_name="Analytics Admin",
        )
        self.agent = User(
            id="analytics-agent",
            email="agent@example.test",
            role="agent",
            display_name="Analytics Agent",
        )
        self.db.add_all([self.admin, self.agent])
        self.db.commit()

        self.app = FastAPI()
        self.app.include_router(analytics_router)

        def override_db():
            db = self.session_factory()
            try:
                yield db
            finally:
                db.close()

        self.app.dependency_overrides[get_db] = override_db
        self.current_user = self.admin
        self.app.dependency_overrides[get_current_user] = lambda: self.current_user
        self.client = TestClient(self.app)
        self.settings_patch = patch.multiple(
            settings,
            groq_input_price_per_million_usd=Decimal("1"),
            groq_output_price_per_million_usd=Decimal("2"),
        )
        self.settings_patch.start()
        self.addCleanup(self.settings_patch.stop)

    def tearDown(self):
        self.client.close()
        self.db.close()
        Base.metadata.drop_all(self.engine)
        self.engine.dispose()

    def _add_conversation(
        self,
        suffix: str,
        *,
        channel: str,
        status: str,
        created_at: datetime,
        response_seconds: int,
        ai_reply: bool = True,
        reply_delivery_status: str = "sent",
        trace_status: str = "success",
    ) -> tuple[Conversation, Message, AgentTrace]:
        conversation = Conversation(
            id=f"conversation-{suffix}",
            customer_id=None,
            channel=channel,
            status=status,
            created_at=created_at,
            updated_at=created_at,
        )
        message = Message(
            id=f"message-{suffix}",
            conversation_id=conversation.id,
            role="customer",
            content="Seeded analytics request",
            channel=channel,
            delivery_status="sent",
            created_at=created_at,
        )
        trace = AgentTrace(
            id=f"trace-{suffix}",
            conversation_id=conversation.id,
            message_id=message.id,
            router_agent="analytics-test-router",
            route="support",
            specialist="router",
            status=trace_status,
            provider="groq",
            input_tokens=1000,
            output_tokens=100,
            started_at=created_at,
            finished_at=created_at + timedelta(seconds=response_seconds),
            created_at=created_at,
        )
        self.db.add_all([conversation, message, trace])
        if ai_reply:
            self.db.add(
                Message(
                    id=f"assistant-message-{suffix}",
                    conversation_id=conversation.id,
                    role="assistant",
                    content="Seeded assistant reply",
                    channel=channel,
                    delivery_status=reply_delivery_status,
                    created_at=created_at + timedelta(seconds=response_seconds),
                )
            )
        self.db.flush()
        return conversation, message, trace

    def test_summary_aggregates_seeded_metrics(self):
        conversation1, message1, trace1 = self._add_conversation(
            "web-auto",
            channel="webchat",
            status="resolved",
            created_at=DAY_START + timedelta(hours=1),
            response_seconds=1,
        )
        conversation2, message2, _ = self._add_conversation(
            "email-edited",
            channel="email",
            status="resolved",
            created_at=DAY_START + timedelta(hours=2),
            response_seconds=3,
        )
        conversation3, message3, _ = self._add_conversation(
            "web-escalated",
            channel="web",
            status="resolved",
            created_at=DAY_START + timedelta(hours=3),
            response_seconds=10,
        )
        self._add_conversation(
            "email-open",
            channel="email",
            status="open",
            created_at=DAY_START + timedelta(hours=4),
            response_seconds=2,
        )
        self.db.add(
            Escalation(
                id="analytics-escalation",
                conversation_id=conversation3.id,
                customer_id=None,
                reason="angry",
                summary="Seeded escalation",
                status="open",
                created_at=DAY_START + timedelta(hours=5),
            )
        )
        reviewer = self.db.get(User, self.admin.id)
        assert reviewer is not None
        self.db.add_all(
            [
                Feedback(
                    id=f"analytics-feedback-{index}",
                    message_id=message1.id if index < 4 else message2.id,
                    reviewer_id=reviewer.id,
                    action="approved" if index < 4 else "edited",
                    original_text="Seeded answer",
                    final_text="Seeded answer",
                    created_at=DAY_START + timedelta(hours=6, minutes=index),
                )
                for index in range(5)
            ]
            + [
                Feedback(
                    id="analytics-feedback-rejected",
                    message_id=message3.id,
                    reviewer_id=reviewer.id,
                    action="rejected",
                    original_text="Rejected answer",
                    final_text=None,
                    created_at=DAY_START + timedelta(hours=7),
                )
            ]
        )

        customer = Customer(
            id="analytics-customer",
            external_reference="CUS-ANALYTICS-1",
            display_name="Analytics Customer",
        )
        order = Order(
            id="analytics-order",
            order_number="CAD-ANALYTICS-1",
            customer_id=customer.id,
            status="delivered",
            subtotal_minor=2000,
            shipping_minor=0,
            refund_minor=1250,
            currency="GBP",
            payment_status="partially_refunded",
            created_at=DAY_START,
            updated_at=DAY_START,
        )
        tool_call = ToolCall(
            id="analytics-tool-call",
            agent_trace_id=trace1.id,
            tool_name="issue_refund",
            request_hash="a" * 64,
            idempotency_key="analytics-refund-key",
            status="success",
            started_at=DAY_START,
            finished_at=DAY_START + timedelta(seconds=1),
        )
        self.db.add_all([customer, order, tool_call])
        self.db.flush()
        self.db.add(
            Refund(
                id="analytics-refund",
                order_id=order.id,
                tool_call_id=tool_call.id,
                amount_minor=1250,
                currency="GBP",
                reason="Seeded refund",
                idempotency_key="analytics-refund",
                created_at=DAY_START + timedelta(hours=8),
            )
        )
        self.db.commit()

        response = self.client.get(
            "/api/v1/analytics/summary",
            params={"from": "2026-12-01", "to": "2026-12-01"},
        )

        self.assertEqual(response.status_code, 200, response.text)
        result = response.json()
        self.assertEqual(result["conversation_count"], 4)
        self.assertEqual(result["auto_resolution_percent"], 25.0)
        self.assertEqual(result["auto_resolution_status"], "available")
        self.assertEqual(result["average_response_time_ms"], 4000.0)
        self.assertEqual(result["p95_response_time_ms"], 10000.0)
        self.assertEqual(result["total_token_cost_usd"], 0.0048)
        self.assertEqual(result["cost_per_conversation_usd"], 0.0012)
        self.assertEqual(
            {row["channel"]: row["count"] for row in result["conversation_volume_by_channel"]},
            {"web": 2, "email": 2},
        )
        self.assertEqual(
            result["top_issues"],
            [{"issue": "support", "count": 4}],
        )
        self.assertEqual(result["escalation_count"], 1)
        self.assertEqual(result["refund_count"], 1)
        self.assertEqual(result["refund_total_gbp"], 12.5)
        self.assertEqual(result["ai_accuracy_percent"], 66.7)
        self.assertEqual(result["feedback_count"], 6)

    def test_timeseries_and_date_filtering(self):
        _, message, _ = self._add_conversation(
            "first-day",
            channel="web",
            status="resolved",
            created_at=DAY_START + timedelta(hours=1),
            response_seconds=4,
        )
        _, second_message, _ = self._add_conversation(
            "second-day",
            channel="email",
            status="open",
            created_at=DAY_START + timedelta(days=1, hours=1),
            response_seconds=6,
        )
        self.db.add_all(
            [
                Feedback(
                    id=f"timeseries-feedback-{index}",
                    message_id=message.id,
                    reviewer_id=self.admin.id,
                    action="approved",
                    original_text="Answer",
                    final_text="Answer",
                    created_at=DAY_START + timedelta(hours=8, minutes=index),
                )
                for index in range(5)
            ]
            + [
                Feedback(
                    id="timeseries-feedback-second-day",
                    message_id=second_message.id,
                    reviewer_id=self.admin.id,
                    action="approved",
                    original_text="Answer",
                    final_text="Answer",
                    created_at=DAY_START + timedelta(days=1, hours=8),
                )
            ]
        )
        self.db.commit()

        first_day = self.client.get(
            "/api/v1/analytics/summary",
            params={"from": "2026-12-01", "to": "2026-12-01"},
        )
        series = self.client.get(
            "/api/v1/analytics/timeseries",
            params={
                "from": "2026-12-01",
                "to": "2026-12-02",
                "bucket": "day",
            },
        )

        self.assertEqual(first_day.status_code, 200, first_day.text)
        self.assertEqual(first_day.json()["conversation_count"], 1)
        self.assertEqual(first_day.json()["feedback_count"], 5)
        self.assertEqual(series.status_code, 200, series.text)
        points = series.json()["items"]
        self.assertEqual(len(points), 2)
        self.assertEqual(points[0]["conversation_count"], 1)
        self.assertEqual(points[0]["auto_resolution_percent"], 0.0)
        self.assertEqual(points[0]["auto_resolution_status"], "available")
        self.assertEqual(points[0]["accuracy_percent"], 100.0)
        self.assertEqual(points[0]["average_response_time_ms"], 4000.0)
        self.assertIsNone(points[1]["accuracy_percent"])
        self.assertEqual(points[1]["accuracy_status"], "not enough feedback yet")
        self.assertEqual(points[1]["feedback_count"], 1)

    def test_empty_data_has_explicit_unavailable_metrics(self):
        summary = self.client.get(
            "/api/v1/analytics/summary",
            params={"from": "2026-12-01", "to": "2026-12-01"},
        )
        series = self.client.get(
            "/api/v1/analytics/timeseries",
            params={"from": "2026-12-01", "to": "2026-12-02"},
        )

        self.assertEqual(summary.status_code, 200, summary.text)
        result = summary.json()
        self.assertEqual(result["conversation_count"], 0)
        self.assertIsNone(result["auto_resolution_percent"])
        self.assertEqual(result["auto_resolution_status"], "no_conversations")
        self.assertIsNone(result["average_response_time_ms"])
        self.assertIsNone(result["p95_response_time_ms"])
        self.assertIsNone(result["total_token_cost_usd"])
        self.assertEqual(result["ai_accuracy_status"], "not enough feedback yet")
        self.assertEqual(series.status_code, 200, series.text)
        self.assertEqual([point["conversation_count"] for point in series.json()["items"]], [0, 0])
        self.assertEqual(
            [point["auto_resolution_status"] for point in series.json()["items"]],
            ["no_conversations", "no_conversations"],
        )
        self.assertIsNone(series.json()["items"][0]["total_token_cost_usd"])

    def test_auto_resolution_excludes_review_escalation_and_failures(self):
        self._add_conversation(
            "auto-eligible",
            channel="web",
            status="open",
            created_at=DAY_START,
            response_seconds=1,
        )
        self._add_conversation(
            "auto-no-reply",
            channel="web",
            status="open",
            created_at=DAY_START,
            response_seconds=1,
            ai_reply=False,
        )
        _, approved_message, _ = self._add_conversation(
            "auto-approved",
            channel="web",
            status="open",
            created_at=DAY_START,
            response_seconds=1,
        )
        _, rejected_message, _ = self._add_conversation(
            "auto-rejected",
            channel="web",
            status="open",
            created_at=DAY_START,
            response_seconds=1,
        )
        escalated, _, _ = self._add_conversation(
            "auto-escalated",
            channel="web",
            status="escalated",
            created_at=DAY_START,
            response_seconds=1,
        )
        self._add_conversation(
            "auto-failed-trace",
            channel="web",
            status="open",
            created_at=DAY_START,
            response_seconds=1,
            trace_status="failed",
        )
        self._add_conversation(
            "auto-failed-reply",
            channel="web",
            status="open",
            created_at=DAY_START,
            response_seconds=1,
            reply_delivery_status="failed",
        )
        self._add_conversation(
            "auto-failed-conversation",
            channel="web",
            status="failed",
            created_at=DAY_START,
            response_seconds=1,
        )
        _, _, failed_tool_trace = self._add_conversation(
            "auto-failed-tool",
            channel="web",
            status="open",
            created_at=DAY_START,
            response_seconds=1,
        )
        self.db.add_all(
            [
                Feedback(
                    id="auto-approved-feedback",
                    message_id=approved_message.id,
                    reviewer_id=self.admin.id,
                    action="approved",
                    original_text="Reviewed reply",
                    final_text="Reviewed reply",
                    created_at=DAY_START,
                ),
                Feedback(
                    id="auto-rejected-feedback",
                    message_id=rejected_message.id,
                    reviewer_id=self.admin.id,
                    action="rejected",
                    original_text="Rejected reply",
                    final_text=None,
                    created_at=DAY_START,
                ),
                Escalation(
                    id="auto-escalation-record",
                    conversation_id=escalated.id,
                    customer_id=None,
                    reason="requested_human",
                    summary="Seeded escalation",
                    status="open",
                    created_at=DAY_START,
                ),
                ToolCall(
                    id="auto-failed-tool-call",
                    agent_trace_id=failed_tool_trace.id,
                    tool_name="get_order_status",
                    request_hash="b" * 64,
                    idempotency_key="auto-failed-tool-key",
                    arguments_json="{}",
                    status="failed",
                    started_at=DAY_START,
                ),
            ]
        )
        self.db.commit()

        response = self.client.get(
            "/api/v1/analytics/summary",
            params={"from": "2026-12-01", "to": "2026-12-01"},
        )

        self.assertEqual(response.status_code, 200, response.text)
        result = response.json()
        self.assertEqual(result["conversation_count"], 9)
        self.assertEqual(result["auto_resolution_percent"], 11.1)
        self.assertEqual(result["auto_resolution_status"], "available")
    def test_admin_role_required_and_invalid_date_range_rejected(self):
        self.current_user = self.agent
        forbidden = self.client.get(
            "/api/v1/analytics/summary",
            params={"from": "2026-12-01", "to": "2026-12-01"},
        )
        self.current_user = self.admin
        invalid_range = self.client.get(
            "/api/v1/analytics/summary",
            params={"from": "2026-12-02", "to": "2026-12-01"},
        )
        self.app.dependency_overrides.pop(get_current_user)
        unauthorized = self.client.get(
            "/api/v1/analytics/timeseries",
            params={"from": "2026-12-01", "to": "2026-12-01"},
        )

        self.assertEqual(forbidden.status_code, 403, forbidden.text)
        self.assertEqual(unauthorized.status_code, 401, unauthorized.text)
        self.assertEqual(invalid_range.status_code, 422, invalid_range.text)


if __name__ == "__main__":
    unittest.main()
