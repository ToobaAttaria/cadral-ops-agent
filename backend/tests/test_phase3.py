import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
from unittest.mock import Mock, patch

from backend.config import settings
from backend.llm.client import (
    MAX_RETRIES,
    LLMClient,
    LLMClientError,
    LLMResponse,
    TokenUsage,
    _LAST_REQUEST_STARTED,
    _RetryableProviderError,
)
from backend.rag.answer import answer_question
from backend.rag.ingest import load_markdown
from backend.rag.retriever import reciprocal_rank_fusion
from scripts.apify_to_docs import clean_source_url


class FakeRetriever:
    def __init__(self, chunks):
        self.chunks = chunks

    def retrieve(self, query):
        self.query = query
        return self.chunks


class PhaseThreeTests(unittest.TestCase):
    def setUp(self):
        self.chunk = {
            "id": "chunk-1",
            "text": "Standard delivery is estimated at 3-5 working days.",
            "score": 4.0,
            "metadata": {
                "source_file": "data/pdf/shipping-delivery.pdf",
                "page_number": 2,
            },
        }
        self.llm = Mock()
        self.llm.generate.return_value = LLMResponse(
            text="Standard delivery takes 3-5 working days [1].",
            tokens=TokenUsage(12, 9, 21),
            latency_ms=35,
            tool_calls=[],
            model="test-model",
            provider="groq",
        )

    def test_below_threshold_returns_unknown_without_calling_llm(self):
        self.chunk["score"] = -0.5
        with patch.object(settings, "rag_min_score", 0.0):
            result = answer_question(
                "How long is delivery?",
                retriever=FakeRetriever([self.chunk]),
                llm_client=self.llm,
            )

        self.assertEqual(result["answer"], "I don't know")
        self.assertEqual(result["citations"], [])
        self.assertEqual(result["status"], "fallback")
        self.assertIn("below RAG_MIN_SCORE", result["reason"])
        self.assertIsNone(result["model"])
        self.llm.generate.assert_not_called()

    def test_relevant_negative_reranker_score_is_answered_with_trace_metadata(self):
        self.chunk["score"] = -5.8549
        self.chunk["text"] = (
            "Contact customer care as soon as you discover damage and provide "
            "the order number, affected product, and a short description."
        )
        self.llm.generate.return_value = LLMResponse(
            text=(
                "Contact customer care promptly and include your order number, "
                "the affected product, and a short description [1]."
            ),
            tokens=TokenUsage(12, 9, 21),
            latency_ms=35,
            tool_calls=[],
            model="test-model",
            provider="groq",
        )
        with patch.object(settings, "rag_min_score", -7.0):
            result = answer_question(
                "What should I do about damage to my delivery?",
                retriever=FakeRetriever([self.chunk]),
                llm_client=self.llm,
            )

        self.assertIn("Contact customer care", result["answer"])
        self.assertEqual(result["status"], "success")
        self.assertEqual(result["provider"], "groq")
        self.assertEqual(result["model"], "test-model")
        self.assertEqual(result["tokens"]["total"], 21)
        self.assertIn(
            "Every factual sentence must end with an exact numeric citation",
            self.llm.generate.call_args.args[0][0]["content"],
        )

    def test_unrelated_low_score_still_returns_unknown_without_calling_llm(self):
        self.chunk["score"] = -11.0034
        with patch.object(settings, "rag_min_score", -7.0):
            result = answer_question(
                "Who won the football match yesterday?",
                retriever=FakeRetriever([self.chunk]),
                llm_client=self.llm,
            )

        self.assertEqual(result["answer"], "I don't know")
        self.assertEqual(result["citations"], [])
        self.assertEqual(result["status"], "fallback")
        self.assertIn("below RAG_MIN_SCORE=-7.0000", result["reason"])
        self.llm.generate.assert_not_called()

    def test_capital_of_france_returns_unknown_without_calling_llm(self):
        self.chunk["score"] = -9.0854
        retriever = FakeRetriever([self.chunk])
        with patch.object(settings, "rag_min_score", -7.0):
            result = answer_question(
                "What is the capital of France?",
                retriever=retriever,
                llm_client=self.llm,
            )

        self.assertEqual(retriever.query, "What is the capital of France?")
        self.assertEqual(result["answer"], "I don't know")
        self.assertEqual(result["citations"], [])
        self.assertEqual(result["status"], "fallback")
        self.assertIn("below RAG_MIN_SCORE=-7.0000", result["reason"])
        self.llm.generate.assert_not_called()

    def test_default_retriever_is_reused_for_the_same_index(self):
        from backend.rag import answer as answer_module

        answer_module._cached_retriever.cache_clear()
        retriever = object()
        with (
            patch(
                "backend.rag.answer.index_path",
                return_value=Path("synthetic-index"),
            ),
            patch(
                "backend.rag.answer.HybridRetriever",
                return_value=retriever,
            ) as retriever_factory,
        ):
            try:
                first = answer_module._default_retriever()
                second = answer_module._default_retriever()
            finally:
                answer_module._cached_retriever.cache_clear()

        self.assertIs(first, second)
        retriever_factory.assert_called_once_with(Path("synthetic-index"))

    def test_default_provider_timeout_is_bounded_to_fifteen_seconds(self):
        from backend.config import Settings

        self.assertEqual(Settings(_env_file=None).llm_timeout_seconds, 15.0)

    def test_retrieval_query_can_exclude_memory_context(self):
        retriever = FakeRetriever([self.chunk])
        with patch.object(settings, "rag_min_score", 0.0):
            answer_question(
                "Recent context: earlier chat\n\nCurrent question: return policy",
                retrieval_query="What is your return policy?",
                retriever=retriever,
                llm_client=self.llm,
            )

        self.assertEqual(retriever.query, "What is your return policy?")

    def test_grounded_answer_maps_citation_to_pdf_page(self):
        with patch.object(settings, "rag_min_score", 0.0):
            result = answer_question(
                "How long is delivery?",
                retriever=FakeRetriever([self.chunk]),
                llm_client=self.llm,
            )

        self.assertEqual(result["citations"][0]["id"], "chunk-1")
        self.assertEqual(result["citations"][0]["page"], 2)
        self.assertEqual(result["tokens"]["total"], 21)

    def test_markdown_source_url_is_used_as_citation_source(self):
        class FakeTokenizer:
            model_max_length = 8

            def encode(self, text, add_special_tokens=False):
                return text.split()

            def decode(self, tokens, **kwargs):
                return " ".join(tokens)

        source_url = "https://example.com/returns"
        with TemporaryDirectory() as temporary_directory:
            data_dir = Path(temporary_directory)
            docs_dir = data_dir / "docs"
            docs_dir.mkdir()
            (docs_dir / "apify-page.md").write_text(
                f"# Returns policy\n\nSource URL: {source_url}\n\n"
                "Customers can cancel an online order within 14 days of delivery.",
                encoding="utf-8",
            )
            with patch("backend.rag.ingest.DATA_DIR", data_dir):
                records, document_count = load_markdown(FakeTokenizer())

        self.assertEqual(document_count, 1)
        self.assertEqual(records[0]["metadata"]["title"], "Returns policy")
        self.assertEqual(records[0]["metadata"]["source_file"], source_url)

    def test_apify_source_url_drops_query_and_fragment_suffixes(self):
        cases = (
            ("https://example.com/page?tracking=1", "https://example.com/page"),
            ("https://example.com/page#section", "https://example.com/page"),
            (
                "https://example.com/page/%23:~:text=snippet",
                "https://example.com/page/",
            ),
        )
        for source_url, expected in cases:
            with self.subTest(source_url=source_url):
                self.assertEqual(clean_source_url(source_url), expected)

    def test_accepts_single_combined_and_full_width_citation_formats(self):
        second_chunk = {
            "id": "chunk-2",
            "text": "The estimate excludes public holidays.",
            "score": 3.5,
            "metadata": {
                "source_file": "data/docs/delivery-faq.md",
            },
        }
        cases = (
            (
                "Delivery takes 3-5 working days [1].",
                "Delivery takes 3-5 working days [1].",
                ["chunk-1"],
            ),
            (
                "Delivery takes 3-5 working days [1][2].",
                "Delivery takes 3-5 working days [1][2].",
                ["chunk-1", "chunk-2"],
            ),
            (
                "Delivery takes 3-5 working days [1, 2].",
                "Delivery takes 3-5 working days [1, 2].",
                ["chunk-1", "chunk-2"],
            ),
            (
                "Delivery takes 3‑5 working days 【1】【2】.",
                "Delivery takes 3-5 working days [1][2].",
                ["chunk-1", "chunk-2"],
            ),
        )

        with patch.object(settings, "rag_min_score", 0.0):
            for answer, expected_answer, expected_ids in cases:
                with self.subTest(answer=answer):
                    self.llm.generate.return_value = LLMResponse(
                        text=answer,
                        tokens=TokenUsage(12, 9, 21),
                        latency_ms=35,
                        tool_calls=[],
                        model="test-model",
                        provider="groq",
                    )
                    result = answer_question(
                        "How long is delivery?",
                        retriever=FakeRetriever([self.chunk, second_chunk]),
                        llm_client=self.llm,
                    )

                    self.assertEqual(result["answer"], expected_answer)
                    self.assertEqual(
                        [citation["id"] for citation in result["citations"]],
                        expected_ids,
                    )

    def test_invalid_citation_fails_closed(self):
        self.llm.generate.return_value = LLMResponse(
            text="Delivery takes 3-5 working days [1, 9].",
            tokens=TokenUsage(10, 7, 17),
            latency_ms=20,
            tool_calls=[],
            model="test-model",
            provider="groq",
        )
        with patch.object(settings, "rag_min_score", 0.0):
            result = answer_question(
                "How long is delivery?",
                retriever=FakeRetriever([self.chunk]),
                llm_client=self.llm,
            )

        self.assertEqual(result["answer"], "I don't know")
        self.assertEqual(result["citations"], [])

    def test_answer_without_any_citation_fails_closed(self):
        self.llm.generate.return_value = LLMResponse(
            text="Delivery takes 3-5 working days.",
            tokens=TokenUsage(10, 7, 17),
            latency_ms=20,
            tool_calls=[],
            model="test-model",
            provider="groq",
        )
        with patch.object(settings, "rag_min_score", 0.0):
            result = answer_question(
                "How long is delivery?",
                retriever=FakeRetriever([self.chunk]),
                llm_client=self.llm,
            )

        self.assertEqual(result["answer"], "I don't know")
        self.assertEqual(result["citations"], [])

    def test_citation_at_end_of_answer_is_not_discarded(self):
        self.llm.generate.return_value = LLMResponse(
            text="Delivery takes 3-5 working days. Working days exclude public holidays. [1]",
            tokens=TokenUsage(10, 11, 21),
            latency_ms=20,
            tool_calls=[],
            model="test-model",
            provider="groq",
        )
        with patch.object(settings, "rag_min_score", 0.0):
            result = answer_question(
                "How long is delivery?",
                retriever=FakeRetriever([self.chunk]),
                llm_client=self.llm,
            )

        self.assertEqual(
            result["answer"],
            "Delivery takes 3-5 working days. Working days exclude public holidays. [1]",
        )
        self.assertEqual(result["citations"][0]["id"], "chunk-1")

    def test_debug_callback_reports_raw_output_and_validation_rule(self):
        self.llm.generate.return_value = LLMResponse(
            text="Delivery takes 3-5 working days [9].",
            tokens=TokenUsage(10, 7, 17),
            latency_ms=20,
            tool_calls=[],
            model="test-model",
            provider="groq",
        )
        debug_messages = []
        with patch.object(settings, "rag_min_score", 0.0):
            answer_question(
                "How long is delivery?",
                retriever=FakeRetriever([self.chunk]),
                llm_client=self.llm,
                debug_callback=debug_messages.append,
            )

        self.assertTrue(any("RAG_MIN_SCORE=0.0000" in message for message in debug_messages))
        self.assertTrue(any("RAW LLM OUTPUT:" in message for message in debug_messages))
        self.assertTrue(
            any("citation id(s) [9] do not exist" in message for message in debug_messages)
        )

    def test_reciprocal_rank_fusion_combines_both_rankings(self):
        first = {"id": "a", "text": "A", "metadata": {}}
        second = {"id": "b", "text": "B", "metadata": {}}
        third = {"id": "c", "text": "C", "metadata": {}}

        results = reciprocal_rank_fusion(
            [[first, second], [second, third]],
            constant=0,
        )

        self.assertEqual([item["id"] for item in results], ["b", "a", "c"])
        self.assertGreater(results[0]["rrf_score"], results[1]["rrf_score"])

    def test_llm_client_retries_with_exponential_delays(self):
        client = object.__new__(LLMClient)
        client.provider = "groq"
        client.model = "test-model"
        client.max_retries = MAX_RETRIES
        client.queue_failed_calls = False
        transient = _RetryableProviderError("temporary")
        operation = Mock(
            side_effect=[
                transient,
                transient,
                ("ok", TokenUsage(2, 1, 3), []),
            ]
        )
        with (
            patch.object(client, "_generate_groq", operation),
            patch("backend.llm.client.time.sleep") as sleep,
            patch.object(settings, "llm_min_request_interval_seconds", 0.0),
        ):
            result = client.generate([{"role": "user", "content": "hello"}])

        self.assertEqual(result.text, "ok")
        self.assertEqual(operation.call_count, MAX_RETRIES + 1)
        self.assertEqual([call.args[0] for call in sleep.call_args_list], [1.0, 2.0])

    def test_llm_client_throttles_provider_request_starts(self):
        client = object.__new__(LLMClient)
        client.provider = "groq"
        client.model = "test-model"
        client.max_retries = 0
        client.queue_failed_calls = False
        operation = Mock(
            return_value=("ok", TokenUsage(2, 1, 3), [])
        )
        with (
            patch.dict(_LAST_REQUEST_STARTED, {}, clear=True),
            patch.object(settings, "llm_min_request_interval_seconds", 1.0),
            patch.object(settings, "llm_fallback_provider", ""),
            patch.object(client, "_generate_groq", operation),
            patch(
                "backend.llm.client.time.monotonic",
                side_effect=[100.0, 100.2, 101.0],
            ),
            patch("backend.llm.client.time.sleep") as sleep,
        ):
            client.generate([{"role": "user", "content": "first"}])
            client.generate([{"role": "user", "content": "second"}])

        self.assertEqual(operation.call_count, 2)
        sleep.assert_called_once()
        self.assertAlmostEqual(sleep.call_args.args[0], 0.8)

    def test_groq_retries_exhausted_then_falls_back_to_gemini(self):
        client = object.__new__(LLMClient)
        client.provider = "groq"
        client.model = "test-model"
        client.max_retries = 1
        client.queue_failed_calls = False
        fallback_response = LLMResponse(
            text="Gemini answer",
            tokens=TokenUsage(7, 4, 11),
            latency_ms=20,
            tool_calls=[],
            model="gemini-2.5-flash",
            provider="gemini",
        )
        fallback_client = Mock()
        fallback_client.generate.return_value = fallback_response
        groq_request = Mock(side_effect=_RetryableProviderError("rate limited"))
        messages = [{"role": "user", "content": "synthetic prompt"}]

        with (
            patch.object(settings, "llm_fallback_provider", "gemini"),
            patch.object(settings, "gemini_api_key", "test-gemini-key"),
            patch.object(settings, "llm_min_request_interval_seconds", 0.0),
            patch.object(client, "_generate_groq", groq_request),
            patch("backend.llm.client.time.sleep"),
            patch(
                "backend.llm.client.time.perf_counter",
                side_effect=[10.0, 10.5],
            ),
            patch(
                "backend.llm.client.LLMClient",
                return_value=fallback_client,
            ) as fallback_factory,
        ):
            result = client.generate(
                messages,
                temperature=0.0,
                max_tokens=120,
            )

        self.assertEqual(groq_request.call_count, 2)
        fallback_factory.assert_called_once_with(
            provider="gemini",
            model="gemini-2.5-flash",
            queue_failed_calls=False,
            max_retries=1,
        )
        fallback_client.generate.assert_called_once_with(
            messages,
            tools=None,
            tool_choice=None,
            temperature=0.0,
            max_tokens=120,
        )
        self.assertEqual(result.provider, "gemini")
        self.assertEqual(result.text, "Gemini answer")
        self.assertEqual(result.latency_ms, 500)

    def test_llm_client_surfaces_exhausted_transient_failure(self):
        client = object.__new__(LLMClient)
        client.provider = "groq"
        client.model = "test-model"
        client.max_retries = MAX_RETRIES
        client.queue_failed_calls = False
        operation = Mock(side_effect=_RetryableProviderError("temporary"))
        with (
            patch.object(client, "_generate_groq", operation),
            patch("backend.llm.client.time.sleep"),
            patch.object(settings, "llm_fallback_provider", ""),
            patch.object(settings, "llm_min_request_interval_seconds", 0.0),
        ):
            with self.assertRaisesRegex(
                LLMClientError,
                f"after {MAX_RETRIES + 1} attempts",
            ):
                client.generate([{"role": "user", "content": "hello"}])

        self.assertEqual(operation.call_count, MAX_RETRIES + 1)

    def test_exhausted_retry_logs_root_provider_error_type_without_message(self):
        class ProviderRateLimit(RuntimeError):
            pass

        client = object.__new__(LLMClient)
        client.provider = "groq"
        client.model = "test-model"
        client.max_retries = 0
        client.queue_failed_calls = False
        wrapped_error = _RetryableProviderError("sanitized provider failure")
        wrapped_error.__cause__ = ProviderRateLimit("credential=do-not-log")

        with (
            patch.object(client, "_generate_groq", Mock(side_effect=wrapped_error)),
            patch.object(settings, "llm_fallback_provider", ""),
            patch.object(settings, "llm_min_request_interval_seconds", 0.0),
            self.assertLogs("backend.llm.client", level="ERROR") as captured,
        ):
            with self.assertRaisesRegex(LLMClientError, "after 1 attempts"):
                client.generate([{"role": "user", "content": "synthetic input"}])

        logged = "\n".join(captured.output)
        self.assertIn("ProviderRateLimit", logged)
        self.assertNotIn("credential=do-not-log", logged)

    def test_failed_gemini_fallback_logs_root_provider_error_type_safely(self):
        class GeminiQuotaError(RuntimeError):
            pass

        client = object.__new__(LLMClient)
        client.provider = "groq"
        client.model = "test-model"
        client.max_retries = 0
        client.queue_failed_calls = False
        groq_error = _RetryableProviderError("sanitized Groq failure")
        gemini_error = _RetryableProviderError("sanitized Gemini failure")
        gemini_error.__cause__ = GeminiQuotaError("api_key=do-not-log")
        fallback_error = LLMClientError("Gemini request failed after retries.")
        fallback_error.__cause__ = gemini_error
        fallback_client = Mock()
        fallback_client.generate.side_effect = fallback_error

        with self.assertLogs("backend.llm.client", level="WARNING") as captured:
            with (
                patch.object(settings, "llm_fallback_provider", "gemini"),
                patch.object(settings, "llm_min_request_interval_seconds", 0.0),
                patch.object(client, "_generate_groq", Mock(side_effect=groq_error)),
                patch(
                    "backend.llm.client.LLMClient",
                    return_value=fallback_client,
                ),
            ):
                with self.assertRaisesRegex(
                    LLMClientError,
                    "Gemini fallback failed",
                ):
                    client.generate(
                        [{"role": "user", "content": "synthetic input"}]
                    )

        logged = "\n".join(captured.output)
        self.assertIn("GeminiQuotaError", logged)
        self.assertNotIn("api_key=do-not-log", logged)

    def test_gemini_fallback_failure_queues_the_original_request_once(self):
        client = LLMClient(
            provider="groq",
            model="test-model",
            api_key="test-groq-key",
        )
        messages = [{"role": "user", "content": "synthetic prompt"}]
        with (
            patch.object(settings, "llm_fallback_provider", "gemini"),
            patch.object(settings, "gemini_api_key", ""),
            patch.object(settings, "llm_min_request_interval_seconds", 0.0),
            patch.object(
                client,
                "_generate_groq",
                side_effect=_RetryableProviderError("rate limited"),
            ),
            patch("backend.llm.client.time.sleep"),
            patch(
                "backend.llm.client.LLMClient",
                side_effect=LLMClientError("Set GEMINI_API_KEY to use Gemini."),
            ),
            patch("backend.outbox.queue_failed_llm_call", return_value="job-1") as queue,
            patch("backend.outbox.send_alert") as alert,
            self.assertRaisesRegex(LLMClientError, "Gemini fallback failed"),
        ):
            client.generate(messages)

        queue.assert_called_once()
        self.assertEqual(queue.call_args.kwargs["provider"], "groq")
        self.assertEqual(queue.call_args.kwargs["messages"], messages)
        alert.assert_called_once()

    def test_groq_function_call_is_returned_as_structured_arguments(self):
        client = LLMClient(provider="groq", model="test-model", api_key="test-key")
        message = SimpleNamespace(
            content=None,
            tool_calls=[
                SimpleNamespace(
                    id="call-1",
                    function=SimpleNamespace(
                        name="lookup_order",
                        arguments='{"order_number":"CAD-UK-100001"}',
                    ),
                )
            ],
        )
        response = SimpleNamespace(
            choices=[SimpleNamespace(message=message)],
            usage=SimpleNamespace(
                prompt_tokens=8,
                completion_tokens=4,
                total_tokens=12,
            ),
        )
        client._client = Mock()
        client._client.chat.completions.create.return_value = response

        result = client.generate(
            [{"role": "user", "content": "Check this order"}],
            tools=[
                {
                    "type": "function",
                    "function": {"name": "lookup_order", "parameters": {}},
                }
            ],
        )

        self.assertEqual(result.tool_calls[0].name, "lookup_order")
        self.assertEqual(
            result.tool_calls[0].arguments,
            {"order_number": "CAD-UK-100001"},
        )
        self.assertEqual(result.tokens.total_tokens, 12)

    def test_gemini_function_schema_is_converted(self):
        with self.assertWarns(FutureWarning):
            client = LLMClient(
                provider="gemini",
                model="gemini-2.5-flash",
                api_key="test-key",
            )
        tools = client._gemini_tools(
            [
                {
                    "type": "function",
                    "function": {
                        "name": "lookup_order",
                        "parameters": {
                            "type": "object",
                            "properties": {"order_number": {"type": "string"}},
                            "required": ["order_number"],
                        },
                    },
                }
            ]
        )

        self.assertEqual(
            tools[0].function_declarations[0].name,
            "lookup_order",
        )

    def test_gemini_provider_uses_its_default_model_when_model_is_unset(self):
        with patch.object(settings, "llm_model", ""):
            client = LLMClient(provider="gemini", api_key="test-key")

        self.assertEqual(client.model, "gemini-2.5-flash")


if __name__ == "__main__":
    unittest.main()
