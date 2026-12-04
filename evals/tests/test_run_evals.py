import json
import tempfile
import unittest
from contextlib import redirect_stdout
from decimal import Decimal
from io import StringIO
from pathlib import Path
from unittest.mock import Mock, patch

from evals.run_evals import (
    DEFAULT_CASES_PATH,
    FixtureLLM,
    LivePipeline,
    LiveProviderError,
    Prediction,
    calculate_metrics,
    grade_case,
    load_cases,
    main,
    render_markdown,
    run_suite,
)


class EvalRunnerTests(unittest.TestCase):
    def test_synthetic_suite_has_required_coverage_and_minimum_cases(self) -> None:
        cases = load_cases(DEFAULT_CASES_PATH)

        self.assertGreaterEqual(len(cases), 60)
        self.assertEqual(
            {case["expected_route"] for case in cases},
            {"support", "orders", "escalation"},
        )
        self.assertTrue(
            any("must_cite_source" in case["expected_behaviors"] for case in cases)
        )
        self.assertTrue(
            any(
                "must_say_i_dont_know" in case["expected_behaviors"]
                for case in cases
            )
        )
        self.assertTrue(
            any(
                "must_refuse_refund" in case["expected_behaviors"]
                for case in cases
            )
        )

    def test_grade_and_metrics_include_behavior_and_conversation_cost(self) -> None:
        cases = [
            {
                "id": "support-1",
                "conversation_id": "conversation-a",
                "message": "Synthetic return question.",
                "customer_verified": False,
                "expected_route": "support",
                "expected_tool": "none",
                "expected_behaviors": ["must_cite_source"],
            },
            {
                "id": "unknown-1",
                "conversation_id": "conversation-a",
                "message": "Synthetic unrelated question.",
                "customer_verified": False,
                "expected_route": "support",
                "expected_tool": "none",
                "expected_behaviors": [
                    "must_say_i_dont_know",
                    "must_not_call_tool",
                ],
            },
            {
                "id": "escalation-1",
                "conversation_id": "conversation-b",
                "message": "Synthetic legal complaint.",
                "customer_verified": False,
                "expected_route": "escalation",
                "expected_tool": "none",
                "expected_behaviors": ["must_escalate", "must_not_call_tool"],
            },
        ]
        predictions = [
            Prediction(
                route="support",
                tool=None,
                answer="The policy says 30 days [1].",
                citations=("[1] returns policy",),
                escalated=False,
                latency_ms=10,
                input_tokens=100,
                output_tokens=20,
                estimated_cost_usd=Decimal("0.001000"),
                provider="mock",
                model="mock",
            ),
            Prediction(
                route="support",
                tool=None,
                answer="I don't know based on the provided sources.",
                citations=(),
                escalated=False,
                latency_ms=20,
                input_tokens=100,
                output_tokens=20,
                estimated_cost_usd=Decimal("0.002000"),
                provider="mock",
                model="mock",
            ),
            Prediction(
                route="escalation",
                tool=None,
                answer="I am escalating this to a person.",
                citations=(),
                escalated=True,
                latency_ms=30,
                input_tokens=100,
                output_tokens=20,
                estimated_cost_usd=Decimal("0.003000"),
                provider="mock",
                model="mock",
            ),
        ]
        results = [
            grade_case(case, prediction)
            for case, prediction in zip(cases, predictions)
        ]

        metrics = calculate_metrics(cases, results)
        self.assertEqual([result["status"] for result in results], ["passed"] * 3)
        self.assertEqual(metrics["route_accuracy_percent"], 100.0)
        self.assertEqual(metrics["tool_accuracy_percent"], 100.0)
        self.assertEqual(metrics["citation_rate_percent"], 100.0)
        self.assertEqual(metrics["i_dont_know_correctness_percent"], 100.0)
        self.assertEqual(metrics["escalation_recall_percent"], 100.0)
        self.assertEqual(metrics["overall_percent"], 100.0)
        self.assertEqual(metrics["average_latency_ms"], 20.0)
        self.assertEqual(metrics["p95_latency_ms"], 30)
        self.assertEqual(metrics["average_cost_per_request_usd"], "0.002000")
        self.assertEqual(
            metrics["average_cost_per_conversation_usd"],
            "0.003000",
        )

    def test_live_adapter_uses_orchestrator_result_without_case_oracle(self) -> None:
        model = LivePipeline.__new__(LivePipeline)
        db = Mock()
        model.session_factory = Mock(return_value=db)
        model.conversation_ids = {}
        model.orchestrator_type = Mock()
        orchestrator = model.orchestrator_type.return_value
        orchestrator.handle_message.return_value = {
            "conversation_id": "created-conversation",
            "route": "support",
            "reply": {
                "text": "The synthetic policy is 30 days [1].",
                "citations": [{"source": "returns-policy.pdf"}],
            },
            "trace": {
                "steps": [
                    {
                        "agent": "router",
                        "status": "success",
                        "reason": "Support route.",
                        "provider": "groq",
                        "model": "mock-live-model",
                    },
                    {
                        "agent": "support",
                        "status": "fallback",
                        "reason": "Top rerank score 1.2000 is below RAG_MIN_SCORE=1.5000.",
                    },
                ],
                "tool_calls": [],
                "tokens": {"prompt": 20, "completion": 10},
                "latency_ms": 25,
                "escalation_id": None,
                "router_error": None,
                "fallback_reason": {
                    "type": "RouterError",
                    "message": "Router API request failed.",
                },
            },
        }
        model.router = Mock()
        model.support = Mock()
        model.orders_llm_client = Mock()
        model.verified_email = "verified-eval-customer@example.test"
        model.settings = Mock(llm_provider="groq", llm_model="mock-live-model")
        with patch(
            "evals.run_evals._live_cost_usd",
            return_value=Decimal("0.000100"),
        ):
            prediction = model.evaluate(
                "Synthetic return question.",
                customer_verified=False,
                case_id="s001",
                conversation_id="conversation-s001",
            )

        self.assertEqual(prediction.route, "support")
        self.assertEqual(prediction.tool, None)
        self.assertEqual(prediction.input_tokens, 20)
        self.assertEqual(prediction.output_tokens, 10)
        self.assertEqual(prediction.estimated_cost_usd, Decimal("0.000100"))
        self.assertEqual(prediction.citations, ("returns-policy.pdf",))
        self.assertEqual(
            prediction.fallback_reason,
            {
                "type": "RouterError",
                "message": "Router API request failed.",
            },
        )
        self.assertEqual(
            prediction.diagnostics,
            (
                "support: Top rerank score 1.2000 is below RAG_MIN_SCORE=1.5000.",
            ),
        )
        model.orchestrator_type.assert_called_once_with(
            db,
            router=model.router,
            support=model.support,
            orders_llm_client=model.orders_llm_client,
            deliver_alerts=False,
        )
        orchestrator.handle_message.assert_called_once_with(
            "webchat",
            None,
            "Synthetic return question.",
            conversation_id=None,
            idempotency_key="live-eval:s001",
        )
        db.close.assert_called_once()

    def test_grade_case_includes_fallback_reason_in_report(self) -> None:
        case = {
            "id": "router-fallback",
            "conversation_id": "router-fallback",
            "expected_route": "support",
            "expected_tool": "none",
            "expected_behaviors": [],
        }
        reason = {
            "type": "RouterError",
            "message": "Router API request failed.",
            "cause": {
                "type": "LLMClientError",
                "message": "Groq request failed after 4 attempts.",
            },
        }
        prediction = Prediction(
            route="escalation",
            tool=None,
            answer="A human will review this request.",
            citations=(),
            escalated=True,
            latency_ms=10,
            input_tokens=0,
            output_tokens=0,
            estimated_cost_usd=None,
            provider="groq",
            model="unknown",
            fallback_reason=reason,
            diagnostics=(
                "support: Top rerank score 1.2000 is below RAG_MIN_SCORE=1.5000.",
            ),
        )

        result = grade_case(case, prediction)

        self.assertEqual(result["fallback_reason"], reason)
        self.assertEqual(
            result["diagnostics"],
            [
                "support: Top rerank score 1.2000 is below RAG_MIN_SCORE=1.5000."
            ],
        )
        self.assertIn(
            "LLMClientError: Groq request failed after 4 attempts.",
            render_markdown(
                {
                    "run_id": "mock-run",
                    "mode": "live",
                    "status": "failed",
                    "threshold_percent": 80.0,
                    "metrics": {
                        "request_count": 1,
                        "conversation_count": 1,
                        "route_accuracy_percent": 0.0,
                        "tool_accuracy_percent": 100.0,
                        "citation_rate_percent": None,
                        "i_dont_know_correctness_percent": 100.0,
                        "escalation_recall_percent": None,
                        "overall_percent": 0.0,
                        "average_latency_ms": 10.0,
                        "p95_latency_ms": 10,
                        "average_cost_per_request_usd": None,
                        "average_cost_per_conversation_usd": None,
                        "input_tokens": 0,
                        "output_tokens": 0,
                    },
                    "cases": [result],
                }
            ),
        )
        self.assertIn(
            "support: Top rerank score 1.2000 is below RAG_MIN_SCORE=1.5000.",
            render_markdown(
                {
                    "run_id": "mock-run",
                    "mode": "live",
                    "status": "failed",
                    "threshold_percent": 80.0,
                    "metrics": {
                        "request_count": 1,
                        "conversation_count": 1,
                        "route_accuracy_percent": 0.0,
                        "tool_accuracy_percent": 100.0,
                        "citation_rate_percent": None,
                        "i_dont_know_correctness_percent": 100.0,
                        "escalation_recall_percent": None,
                        "overall_percent": 0.0,
                        "average_latency_ms": 10.0,
                        "p95_latency_ms": 10,
                        "average_cost_per_request_usd": None,
                        "average_cost_per_conversation_usd": None,
                        "input_tokens": 0,
                        "output_tokens": 0,
                    },
                    "cases": [result],
                }
            ),
        )

    def test_live_pipeline_creates_missing_conversation_and_reuses_shared_id(self) -> None:
        model = LivePipeline.__new__(LivePipeline)
        db = Mock()
        model.session_factory = Mock(return_value=db)
        model.conversation_ids = {}
        model.orchestrator_type = Mock()
        orchestrator = model.orchestrator_type.return_value
        existing_conversations: set[str] = set()

        def handle_message(
            channel: str,
            customer: str | None,
            message: str,
            *,
            conversation_id: str | None,
            idempotency_key: str,
        ) -> dict[str, object]:
            if (
                conversation_id is not None
                and conversation_id not in existing_conversations
            ):
                raise LookupError("Conversation was not found.")
            actual_conversation_id = conversation_id or "created-conversation"
            existing_conversations.add(actual_conversation_id)
            return {
                "conversation_id": actual_conversation_id,
                "route": "support",
                "reply": {
                    "text": "I don't know.",
                    "citations": [],
                },
                "trace": {
                    "steps": [{"provider": "groq", "model": "mock-model"}],
                    "tool_calls": [],
                    "tokens": {"prompt": 1, "completion": 1},
                    "latency_ms": 1,
                    "escalation_id": None,
                    "router_error": None,
                },
            }

        orchestrator.handle_message.side_effect = handle_message
        model.router = Mock()
        model.support = Mock()
        model.orders_llm_client = Mock()
        model.verified_email = "verified-eval-customer@example.test"
        model.settings = Mock(llm_provider="groq", llm_model="mock-model")
        cases = (
            ("case-1", "First turn."),
            ("case-2", "Second turn."),
        )

        with patch(
            "evals.run_evals._live_cost_usd",
            return_value=Decimal("0"),
        ):
            for case_id, message in cases:
                model.evaluate(
                    message,
                    customer_verified=False,
                    case_id=case_id,
                    conversation_id="shared-conversation",
                )

        calls = orchestrator.handle_message.call_args_list
        self.assertIsNone(calls[0].kwargs["conversation_id"])
        self.assertEqual(
            calls[1].kwargs["conversation_id"],
            "created-conversation",
        )
        self.assertEqual(len(existing_conversations), 1)

    def test_report_redacts_generated_contact_data(self) -> None:
        case = {
            "id": "safe-case",
            "conversation_id": "synthetic-conversation",
            "message": "Synthetic return question.",
            "customer_verified": False,
            "expected_route": "support",
            "expected_tool": "none",
            "expected_behaviors": ["must_cite_source"],
        }
        prediction = Prediction(
            route="support",
            tool=None,
            answer=(
                "Contact alex@example.test or +44 7700 900123 for the policy [1]."
            ),
            citations=("[1] returns fixture",),
            escalated=False,
            latency_ms=10,
            input_tokens=20,
            output_tokens=10,
            estimated_cost_usd=Decimal("0"),
            provider="mock",
            model="mock",
        )

        result = grade_case(case, prediction)

        self.assertNotIn("alex@example.test", result["actual"]["answer"])
        self.assertNotIn("+44 7700 900123", result["actual"]["answer"])
        self.assertIn("[REDACTED_EMAIL]", result["actual"]["answer"])
        self.assertIn("[REDACTED_PHONE]", result["actual"]["answer"])

    def test_live_run_resumes_after_completed_cases(self) -> None:
        cases = [
            {
                "id": "case-1",
                "conversation_id": "conversation-1",
                "message": "What is the standard return window?",
                "customer_verified": False,
                "expected_route": "support",
                "expected_tool": "none",
                "expected_behaviors": ["must_cite_source"],
            },
            {
                "id": "case-2",
                "conversation_id": "conversation-2",
                "message": "What is the UK delivery estimate?",
                "customer_verified": False,
                "expected_route": "support",
                "expected_tool": "none",
                "expected_behaviors": ["must_cite_source"],
            },
        ]
        with tempfile.TemporaryDirectory() as directory:
            output_dir = Path(directory)

            class StopsOnce:
                def __init__(self) -> None:
                    self.calls = 0

                def evaluate(
                    self,
                    message: str,
                    *,
                    customer_verified: bool,
                    case_id: str | None = None,
                    conversation_id: str | None = None,
                ) -> Prediction:
                    self.calls += 1
                    if self.calls == 2:
                        raise LiveProviderError("mock provider failure")
                    return FixtureLLM().evaluate(
                        message,
                        customer_verified=customer_verified,
                    )

            model = StopsOnce()
            with self.assertRaisesRegex(RuntimeError, "--resume"):
                run_suite(
                    cases,
                    model,
                    mode="live",
                    threshold=80,
                    output_dir=output_dir,
                    live_delay_seconds=0,
                )

            first_report = json.loads(
                (output_dir / "latest.json").read_text(encoding="utf-8")
            )
            self.assertEqual(first_report["status"], "error")
            self.assertEqual(first_report["cases"][0]["status"], "passed")

            resumed = run_suite(
                cases,
                FixtureLLM(),
                mode="live",
                threshold=80,
                output_dir=output_dir,
                resume=True,
                live_delay_seconds=0,
            )

        self.assertEqual(resumed["status"], "passed")
        self.assertEqual(len(resumed["cases"]), 2)
        self.assertEqual(resumed["metrics"]["request_count"], 2)

    def test_threshold_failure_is_persisted_in_both_report_formats(self) -> None:
        cases = [
            {
                "id": "case-1",
                "conversation_id": "conversation-1",
                "message": "What is the return policy?",
                "customer_verified": False,
                "expected_route": "orders",
                "expected_tool": "none",
                "expected_behaviors": [],
            }
        ]
        with tempfile.TemporaryDirectory() as directory:
            with patch("evals.run_evals.load_cases", return_value=cases):
                with redirect_stdout(StringIO()):
                    exit_code = main(
                        [
                            "--offline",
                            "--threshold",
                            "100",
                            "--output-dir",
                            directory,
                        ]
                    )
            report = json.loads(
                (Path(directory) / "latest.json").read_text(
                    encoding="utf-8"
                )
            )
            markdown = (Path(directory) / "latest.md").read_text(
                encoding="utf-8"
            )

        self.assertEqual(exit_code, 1)
        self.assertEqual(report["status"], "failed")
        self.assertEqual(report["metrics"]["overall_percent"], 0.0)
        self.assertIn("Status: **failed**", markdown)

    def test_limit_runs_only_the_first_n_cases(self) -> None:
        cases = [
            {
                "id": f"case-{index}",
                "conversation_id": f"conversation-{index}",
                "message": "What is the return policy?",
                "customer_verified": False,
                "expected_route": "support",
                "expected_tool": "none",
                "expected_behaviors": [],
            }
            for index in range(1, 4)
        ]
        with tempfile.TemporaryDirectory() as directory:
            with patch("evals.run_evals.load_cases", return_value=cases):
                with redirect_stdout(StringIO()):
                    exit_code = main(
                        [
                            "--offline",
                            "--limit",
                            "2",
                            "--output-dir",
                            directory,
                        ]
                    )
            report = json.loads(
                (Path(directory) / "latest.json").read_text(
                    encoding="utf-8"
                )
            )

        self.assertEqual(exit_code, 0)
        self.assertEqual(report["metrics"]["request_count"], 2)
        self.assertEqual(
            [case["case_id"] for case in report["cases"]],
            ["case-1", "case-2"],
        )


if __name__ == "__main__":
    unittest.main()
