import unittest
from decimal import Decimal
from unittest.mock import Mock, patch

from sqlalchemy import create_engine, inspect, select
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from backend.agents.orchestrator import AgentOrchestrator
from backend.agents.router import RouteDecision, RouterResult
from backend.config import settings
from backend.db.models import AgentTrace, Base
from backend.db.migrations.phase9_trace_cost_availability import (
    upgrade as upgrade_cost_availability,
)
from backend.llm.client import LLMResponse, TokenUsage
from backend.reports.metrics import estimate_token_cost_minor


class PhaseNineTelemetryTests(unittest.TestCase):
    def setUp(self) -> None:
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
        self.price_settings = patch.multiple(
            settings,
            groq_input_price_per_million_usd=Decimal("1"),
            groq_output_price_per_million_usd=Decimal("2"),
        )
        self.price_settings.start()
        self.addCleanup(self.price_settings.stop)

    def tearDown(self) -> None:
        self.db.close()
        Base.metadata.drop_all(self.engine)
        self.engine.dispose()

    def test_completed_request_persists_step_latency_tokens_and_cost(self) -> None:
        llm_response = LLMResponse(
            text='{"intent":"support","confidence":0.99,"reason":"Policy question."}',
            tokens=TokenUsage(1000, 2000, 3000),
            latency_ms=125,
            tool_calls=[],
            model="fixture-model",
            provider="groq",
        )
        router = Mock()
        router.route.return_value = RouterResult(
            decision=RouteDecision(
                intent="support",
                confidence=0.99,
                reason="Policy question.",
            ),
            response=llm_response,
        )
        support = Mock()
        support.reply.return_value = {
            "answer": "The return policy allows 30 days [1].",
            "citations": [{"source": "returns.md", "page": 1}],
            "confidence": 0.9,
            "status": "success",
            "reason": "Grounded response.",
            "tokens": {"prompt": 1000, "completion": 2000},
            "latency_ms": 234,
            "provider": "groq",
            "model": "fixture-model",
        }

        result = AgentOrchestrator(
            self.db,
            router=router,
            support=support,
        ).handle_message(
            channel="web",
            customer_email_or_id=None,
            text="What is the synthetic return policy?",
        )
        traces = list(
            self.db.scalars(
                select(AgentTrace).where(
                    AgentTrace.message_id
                    == self.db.get(
                        AgentTrace,
                        result["trace"]["steps"][0]["id"],
                    ).message_id
                )
            )
        )

        self.assertEqual(len(traces), 2)
        self.assertEqual(
            {
                trace.specialist: (
                    trace.latency_ms,
                    trace.input_tokens,
                    trace.output_tokens,
                    trace.estimated_cost_minor,
                )
                for trace in traces
            },
            {
                "router": (125, 1000, 2000, 1),
                "support": (234, 1000, 2000, 1),
            },
        )
        self.assertEqual(result["trace"]["tokens"]["total"], 6000)

    def test_unpriced_requests_remain_unavailable_instead_of_costing_zero(self) -> None:
        self.assertIsNone(estimate_token_cost_minor("gemini", 100, 200))
        with patch.object(
            settings,
            "groq_input_price_per_million_usd",
            Decimal("0"),
        ), patch.object(
            settings,
            "groq_output_price_per_million_usd",
            Decimal("0"),
        ):
            self.assertIsNone(estimate_token_cost_minor("groq", 100, 200))
        self.assertIsNone(estimate_token_cost_minor(None, None, None))
        self.assertEqual(estimate_token_cost_minor("rules", None, None), 0)

    def test_configured_gemini_prices_are_used_for_estimates(self) -> None:
        with patch.object(
            settings,
            "gemini_input_price_per_million_usd",
            Decimal("1"),
        ), patch.object(
            settings,
            "gemini_output_price_per_million_usd",
            Decimal("2"),
        ):
            self.assertEqual(
                estimate_token_cost_minor("gemini", 100_000, 200_000),
                50,
            )

    def test_cost_availability_migration_is_safe_for_existing_rows(self) -> None:
        engine = create_engine("sqlite://")
        self.addCleanup(engine.dispose)
        with engine.begin() as connection:
            connection.exec_driver_sql(
                "CREATE TABLE agent_traces ("
                "id VARCHAR(36) PRIMARY KEY, "
                "estimated_cost_minor INTEGER NOT NULL DEFAULT 0)"
            )
            connection.exec_driver_sql(
                "INSERT INTO agent_traces (id) VALUES ('legacy-trace')"
            )

        upgrade_cost_availability(engine)
        upgrade_cost_availability(engine)

        columns = {
            column["name"]
            for column in inspect(engine).get_columns("agent_traces")
        }
        with engine.connect() as connection:
            available = connection.exec_driver_sql(
                "SELECT estimated_cost_available "
                "FROM agent_traces WHERE id = 'legacy-trace'"
            ).scalar_one()
        self.assertIn("estimated_cost_available", columns)
        self.assertFalse(available)


if __name__ == "__main__":
    unittest.main()
