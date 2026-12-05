import json
import tempfile
import unittest
from dataclasses import replace
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest.mock import Mock, patch

import jwt
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from backend.agents.memory import AgentMemory
from backend.agents.support import SupportAgent
from backend.api.feedback import router as feedback_router
from backend.auth import JWT_ALGORITHM, JWT_ISSUER
from backend.db.database import get_db
from backend.db.models import (
    AgentTrace,
    Base,
    Conversation,
    Customer,
    Feedback,
    Message,
    User,
    utc_now,
)
from backend.feedback.export_dataset import export_feedback_datasets
from backend.feedback.learn import generate_suggested_rules
from backend.feedback.learning import (
    MAX_APPROVED_RULE_FILE_BYTES,
    MAX_EXAMPLE_PROMPT_TOKENS,
    count_learning_examples,
    estimated_token_count,
    format_past_corrections,
    read_approved_prompt_rules,
    redact_personal_data,
    retrieve_past_corrections,
)
from backend.llm.client import LLMResponse, TokenUsage
from backend.rag.answer import answer_question as answer_question_impl
from backend.config import settings


class PhaseEightFeedbackTests(unittest.TestCase):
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
        self.admin = self._add_user("admin", "admin")
        self.agent = self._add_user("agent", "agent")
        self.settings_patch = patch.multiple(
            settings,
            jwt_secret="phase-eight-test-secret-with-at-least-thirty-two-bytes",
            jwt_access_token_minutes=30,
            rag_min_score=1.5,
        )
        self.settings_patch.start()
        self.addCleanup(self.settings_patch.stop)

        self.app = FastAPI()
        self.app.include_router(feedback_router)

        def override_db():
            yield self.db

        self.app.dependency_overrides[get_db] = override_db
        self.client = TestClient(self.app)

    def tearDown(self) -> None:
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

    def _add_review(
        self,
        index: int,
        *,
        reviewer_id: str | None = None,
        action: str = "edited",
        route: str = "support",
        question: str = "How do I return an item?",
        original: str = "Contact support to start a return [1].",
        final: str | None = "Use the online returns form [1].",
        reason: str | None = "Prefer the official returns form.",
        eligible: bool = False,
        trace_status: str = "success",
        display_name: str = "Alex Example",
        email: str = "alex@example.co.uk",
    ) -> Feedback:
        customer = Customer(
            id=f"customer-{index}",
            external_reference=f"CUS-TEST-{index:04d}",
            email=email,
            display_name=display_name,
        )
        conversation = Conversation(
            id=f"conversation-{index}",
            customer_id=customer.id,
            channel="web",
            status="resolved",
            created_at=utc_now(),
            updated_at=utc_now(),
        )
        source_message = Message(
            id=f"source-{index}",
            conversation_id=conversation.id,
            role="customer",
            content=question,
            channel="web",
            delivery_status="sent",
            created_at=utc_now(),
        )
        assistant_message = Message(
            id=f"reply-{index}",
            conversation_id=conversation.id,
            role="assistant",
            content=original,
            channel="web",
            idempotency_key=f"assistant:{source_message.id}",
            delivery_status="sent",
            created_at=utc_now(),
        )
        trace = AgentTrace(
            id=f"trace-{index}",
            conversation_id=conversation.id,
            message_id=source_message.id,
            router_agent="api-router-v1",
            route=route,
            specialist=route,
            status=trace_status,
            citations_json='[{"id":"citation-1"}]',
            started_at=utc_now(),
            finished_at=utc_now(),
        )
        feedback = Feedback(
            id=f"feedback-{index}",
            message_id=assistant_message.id,
            reviewer_id=reviewer_id or self.admin.id,
            agent_trace_id=trace.id,
            action=action,
            original_text=original,
            final_text=(
                original
                if action == "approved"
                else final
                if action == "edited"
                else None
            ),
            reason=reason,
            is_usable_for_training=eligible,
            created_at=utc_now(),
        )
        self.db.add_all(
            [customer, conversation, source_message, assistant_message, trace, feedback]
        )
        self.db.commit()
        return feedback

    def test_feedback_stats_are_admin_only_and_report_learning_counts(self) -> None:
        self._add_review(1, action="approved", reason=None, eligible=True)
        self._add_review(2, action="edited", eligible=True)
        self._add_review(3, action="rejected", final=None, reason="Unsupported fact.")
        self._add_review(4, eligible=True, trace_status="failed")

        with tempfile.TemporaryDirectory() as directory:
            suggested_path = Path(directory) / "suggested_rules.md"
            suggested_path.write_text(
                "<!-- last_learn_run: 2026-12-01T10:00:00+00:00 -->\n",
                encoding="utf-8",
            )
            with patch("backend.api.feedback.SUGGESTED_RULES_PATH", suggested_path):
                self.assertEqual(
                    self.client.get("/api/v1/feedback/stats").status_code,
                    401,
                )
                self.assertEqual(
                    self.client.get(
                        "/api/v1/feedback/stats",
                        headers=self._headers(self.agent),
                    ).status_code,
                    403,
                )
                response = self.client.get(
                    "/api/v1/feedback/stats",
                    headers=self._headers(self.admin),
                )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(
            response.json(),
            {
                "counts": {
                    "approved": 1,
                    "edited": 2,
                    "rejected": 1,
                    "total": 4,
                },
                "training_eligible_count": 2,
                "learning_examples_in_use": 4,
                "max_examples_per_prompt": 3,
                "last_learn_run": "2026-12-01T10:00:00+00:00",
            },
        )

    def test_escalation_reviews_are_not_counted_as_retrieval_examples(self) -> None:
        for index in range(1, 4):
            self._add_review(
                index,
                action="edited",
                route="escalation",
                trace_status="human_review",
            )
        self._add_review(
            4,
            action="rejected",
            route="escalation",
            final=None,
            reason="Use a human handoff for this request.",
            trace_status="human_review",
        )

        with tempfile.TemporaryDirectory() as directory:
            suggested_path = Path(directory) / "suggested_rules.md"
            with patch("backend.api.feedback.SUGGESTED_RULES_PATH", suggested_path):
                response = self.client.get(
                    "/api/v1/feedback/stats",
                    headers=self._headers(self.admin),
                )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(
            response.json()["counts"],
            {"approved": 0, "edited": 3, "rejected": 1, "total": 4},
        )
        self.assertEqual(response.json()["learning_examples_in_use"], 0)
        self.assertEqual(response.json()["training_eligible_count"], 0)
        self.assertEqual(
            retrieve_past_corrections(
                self.db,
                route="escalation",
                message="Please get a person to help me.",
            ),
            [],
        )

    def test_feedback_eligibility_requires_owner_or_admin(self) -> None:
        admin_review = self._add_review(1)
        agent_review = self._add_review(2, reviewer_id=self.agent.id)
        url = f"/api/v1/feedback/{admin_review.id}"
        payload = {"is_usable_for_training": True}

        self.assertEqual(self.client.patch(url, json=payload).status_code, 401)
        self.assertEqual(
            self.client.patch(
                url,
                json=payload,
                headers=self._headers(self.agent),
            ).status_code,
            403,
        )

        admin_response = self.client.patch(
            url,
            json=payload,
            headers=self._headers(self.admin),
        )
        agent_response = self.client.patch(
            f"/api/v1/feedback/{agent_review.id}",
            json=payload,
            headers=self._headers(self.agent),
        )
        self.assertEqual(admin_response.status_code, 200)
        self.assertTrue(admin_response.json()["is_usable_for_training"])
        self.assertEqual(agent_response.status_code, 200)
        self.assertTrue(agent_response.json()["is_usable_for_training"])
        self.assertTrue(
            self.db.get(Feedback, admin_review.id).is_usable_for_training
        )
        self.assertTrue(
            self.db.get(Feedback, agent_review.id).is_usable_for_training
        )
        self.assertEqual(
            self.client.patch(
                "/api/v1/feedback/missing",
                json=payload,
                headers=self._headers(self.admin),
            ).status_code,
            404,
        )

    def test_bm25_examples_are_route_scoped_redacted_and_bounded(self) -> None:
        private_question = (
            "Hi Alex Example, email alex@example.co.uk or call +44 7700 900123 "
            "about order CAD-UK-100001. How do I return an item?"
        )
        self._add_review(
            1,
            question=private_question,
            original="Alex Example, email alex@example.co.uk to start your return [1].",
            final="Please use the returns form; call 07700 900123 if needed [1].",
            reason="Use order CAD-UK-100001 only for account verification.",
        )
        for index in range(2, 7):
            self._add_review(
                index,
                question=f"How can I return a product? case {index}",
                final=f"Please use the approved returns form for case {index} [1].",
            )
        self._add_review(
            7,
            route="orders",
            question="How do I return an item?",
            final="Use order lookup.",
        )

        examples = retrieve_past_corrections(
            self.db,
            route="support",
            message=private_question,
        )
        rendered = format_past_corrections(examples)

        self.assertEqual(len(examples), 3)
        self.assertLessEqual(
            estimated_token_count(rendered),
            MAX_EXAMPLE_PROMPT_TOKENS,
        )
        self.assertIn("[REDACTED_EMAIL]", rendered)
        self.assertIn("[REDACTED_PHONE]", rendered)
        self.assertIn("[REDACTED_ORDER_ID]", rendered)
        self.assertIn("[REDACTED_PERSONAL_DATA]", rendered)
        for private_value in (
            "alex@example.co.uk",
            "+44 7700 900123",
            "CAD-UK-100001",
            "Alex Example",
        ):
            self.assertNotIn(private_value, rendered)
        international = "Call +1 (415) 555-2671 after 2026-12-03."
        scrubbed_international = redact_personal_data(international)
        self.assertIn("[REDACTED_PHONE]", scrubbed_international)
        self.assertIn("2026-12-03", scrubbed_international)
        self.assertEqual(count_learning_examples(self.db), 7)

    def test_saved_edit_changes_same_question_with_mocked_llm(self) -> None:
        question = "How do I return an item?"
        self._add_review(
            1,
            question=(
                "Hi Alex Example, contact alex@example.co.uk. "
                "How do I return an item?"
            ),
            original="Contact support to start a return [1].",
            final="Use the online returns form; support can help [1].",
            trace_status="fallback",
        )
        examples = retrieve_past_corrections(
            self.db,
            route="support",
            message=question,
        )
        self.assertNotIn("Alex Example", json.dumps(examples))
        self.assertNotIn("alex@example.co.uk", json.dumps(examples))
        memory = AgentMemory(
            conversation_id="new-conversation",
            customer_id=None,
            conversation_history=[],
            customer_history={},
        )

        class FixedRetriever:
            def retrieve(self, query: str) -> list[dict[str, object]]:
                self.last_query = query
                return [
                    {
                        "id": "returns-source",
                        "score": 5.0,
                        "text": (
                            "To return an item, use the online returns form. "
                            "Contact support if you need help."
                        ),
                        "metadata": {
                            "source_file": "returns.md",
                            "page_number": 1,
                        },
                    }
                ]

        def mocked_generation(
            messages: list[dict[str, str]],
            **kwargs,
        ) -> LLMResponse:
            self.assertEqual(kwargs["temperature"], 0.0)
            prompt = messages[-1]["content"]
            answer = (
                "Use the online returns form; support can help [1]."
                if "reviewed reply 'Use the online returns form; support can help [1].'"
                in prompt
                else "Contact support to start a return [1]."
            )
            return LLMResponse(
                text=answer,
                tokens=TokenUsage(10, 8, 18),
                latency_ms=1,
                tool_calls=[],
                model="mock",
                provider="mock",
            )

        llm = Mock()
        llm.generate.side_effect = mocked_generation
        retriever = FixedRetriever()

        def answer_with_mocked_llm(
            prompt: str,
            *,
            retrieval_query: str | None = None,
        ) -> dict[str, object]:
            return answer_question_impl(
                prompt,
                retrieval_query=retrieval_query,
                retriever=retriever,
                llm_client=llm,
            )

        with patch(
            "backend.agents.support.answer_question",
            side_effect=answer_with_mocked_llm,
        ):
            before = SupportAgent().reply(question, memory)
            after = SupportAgent().reply(
                question,
                replace(memory, past_corrections=examples),
            )

        self.assertNotEqual(before["answer"], after["answer"])
        self.assertEqual(
            after["answer"],
            "Use the online returns form; support can help [1].",
        )
        self.assertEqual(llm.generate.call_count, 2)

    def test_approved_and_rejected_reviews_have_distinct_prompt_roles(self) -> None:
        question = "How do I return a damaged item?"
        self._add_review(
            1,
            action="approved",
            question=question,
            original="Use the returns form and contact support for help [1].",
            reason=None,
        )
        self._add_review(
            2,
            action="rejected",
            question=question,
            original="Your refund will arrive tomorrow.",
            final=None,
            reason="Do not promise a refund date without verified evidence.",
        )

        examples = retrieve_past_corrections(
            self.db,
            route="support",
            message=question,
        )
        rendered = format_past_corrections(examples)

        self.assertIn("Approved example", rendered)
        self.assertIn("Avoid this response: Your refund will arrive tomorrow.", rendered)
        self.assertIn("Do not promise a refund date", rendered)

    def test_exports_only_eligible_deidentified_examples(self) -> None:
        self._add_review(
            1,
            question=(
                "Hi Alex Example, contact alex@example.co.uk or +44 7700 900123 "
                "about CAD-UK-100001. How do I return it?"
            ),
            original="Contact Alex Example at alex@example.co.uk [1].",
            final="Use the online returns form for CAD-UK-100001 [1].",
            eligible=True,
        )
        self._add_review(
            2,
            action="rejected",
            route="orders",
            question="Where is order CAD-UK-100002?",
            final=None,
            reason="Unsupported status.",
            eligible=True,
        )
        self._add_review(3, eligible=False)

        with tempfile.TemporaryDirectory() as directory:
            router_count, edit_count = export_feedback_datasets(
                self.db,
                output_dir=Path(directory),
            )
            router_rows = [
                json.loads(line)
                for line in (Path(directory) / "router_retrain.jsonl")
                .read_text(encoding="utf-8")
                .splitlines()
            ]
            sft_rows = [
                json.loads(line)
                for line in (Path(directory) / "edits_sft.jsonl")
                .read_text(encoding="utf-8")
                .splitlines()
            ]

        self.assertEqual((router_count, edit_count), (2, 1))
        self.assertEqual(set(router_rows[0]), {"text", "label"})
        self.assertNotIn("alex@example.co.uk", json.dumps(router_rows))
        self.assertNotIn("+44 7700 900123", json.dumps(router_rows))
        self.assertNotIn("CAD-UK-100001", json.dumps(router_rows))
        self.assertEqual(len(sft_rows[0]["messages"]), 2)
        self.assertEqual(
            sft_rows[0]["messages"][1]["content"],
            "Use the online returns form for [REDACTED_ORDER_ID] [1].",
        )
        self.assertNotIn("Alex Example", json.dumps(sft_rows))

    def test_learn_writes_unapplied_suggestions_and_rules_are_explicit(self) -> None:
        repeated_reason = (
            "Avoid unsupported delivery promises; verify against policy "
            "for alex@example.co.uk."
        )
        self._add_review(
            1,
            action="edited",
            reason=repeated_reason,
        )
        self._add_review(
            2,
            action="rejected",
            reason=repeated_reason,
            final=None,
        )

        with tempfile.TemporaryDirectory() as directory:
            suggested_path = Path(directory) / "suggested_rules.md"
            approved_path = Path(directory) / "approved_rules.md"
            approved_path.write_text(
                "# Approved feedback rules\n",
                encoding="utf-8",
            )
            count = generate_suggested_rules(
                self.db,
                output_path=suggested_path,
                now=utc_now(),
            )
            suggested = suggested_path.read_text(encoding="utf-8")
            approved = read_approved_prompt_rules(approved_path)

        self.assertEqual(count, 1)
        self.assertIn("awaiting administrator review", suggested)
        self.assertIn("last_learn_run:", suggested)
        self.assertNotIn("alex@example.co.uk", suggested)
        self.assertEqual(approved, [])

    def test_only_bullets_in_approved_rules_file_are_loaded(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            rules_path = Path(directory) / "approved_rules.md"
            rules_path.write_text(
                "# Approved feedback rules\n"
                "This heading and generated suggestions are not active.\n"
                "- Keep support replies concise and cite the current source.\n"
                "- Do not include alex@example.co.uk in replies.\n",
                encoding="utf-8",
            )
            rules = read_approved_prompt_rules(rules_path)

        self.assertEqual(len(rules), 2)
        self.assertIn("[REDACTED_EMAIL]", rules[1])
        self.assertNotIn("alex@example.co.uk", "\n".join(rules))

    def test_approved_rules_file_size_is_bounded(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            rules_path = Path(directory) / "approved_rules.md"
            rules_path.write_text(
                "x" * (MAX_APPROVED_RULE_FILE_BYTES + 1),
                encoding="utf-8",
            )
            with self.assertRaisesRegex(ValueError, "exceeds the"):
                read_approved_prompt_rules(rules_path)


if __name__ == "__main__":
    unittest.main()
