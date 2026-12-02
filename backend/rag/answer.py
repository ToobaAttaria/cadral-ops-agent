import re
import time
from math import exp
from typing import Any

from backend.config import settings
from backend.llm.client import LLMClient, LLMResponse
from backend.rag.retriever import HybridRetriever


UNKNOWN_ANSWER = "I don't know"
CITATION_PATTERN = re.compile(r"\[(\d+)\]")
SENTENCE_PATTERN = re.compile(r"(?<=[.!?])\s+|\n+")


def answer_question(
    question: str,
    *,
    retriever: HybridRetriever | None = None,
    llm_client: LLMClient | None = None,
) -> dict[str, Any]:
    if not question.strip():
        raise ValueError("Question must not be empty.")

    started_at = time.perf_counter()
    chunks = (retriever or HybridRetriever()).retrieve(question)
    if not chunks or float(chunks[0]["score"]) < settings.rag_min_score:
        return _unknown_result(_elapsed_ms(started_at))

    messages = [
        {
            "role": "system",
            "content": (
                "Answer the user using only the supplied source excerpts. "
                "Do not add facts, assumptions, or outside knowledge. Cite every "
                "factual sentence with one or more excerpt markers such as [1]. "
                "Use only marker numbers present in the excerpts. If the excerpts "
                "do not support an answer, reply exactly: I don't know"
            ),
        },
        {
            "role": "user",
            "content": _question_prompt(question, chunks),
        },
    ]
    response = (llm_client or LLMClient()).generate(
        messages,
        temperature=0.0,
    )
    answer_text = response.text.strip()
    if answer_text.casefold().rstrip(".") == UNKNOWN_ANSWER.casefold():
        return _unknown_result(_elapsed_ms(started_at), response)

    citations = _validated_citations(answer_text, chunks)
    if citations is None:
        return _unknown_result(_elapsed_ms(started_at), response)
    return {
        "answer": answer_text,
        "citations": citations,
        "confidence": _confidence(float(chunks[0]["score"])),
        "tokens": response.tokens.as_dict(),
        "latency_ms": _elapsed_ms(started_at),
    }


def _question_prompt(question: str, chunks: list[dict[str, Any]]) -> str:
    excerpts = []
    for index, chunk in enumerate(chunks, start=1):
        metadata = chunk["metadata"]
        location = _location(metadata)
        excerpts.append(
            f"[{index}] Source: {metadata['source_file']}{location}\n"
            f"{chunk['text']}"
        )
    return f"Question: {question}\n\nSource excerpts:\n\n" + "\n\n".join(excerpts)


def _validated_citations(
    answer_text: str,
    chunks: list[dict[str, Any]],
) -> list[dict[str, Any]] | None:
    matches = CITATION_PATTERN.findall(answer_text)
    if not matches:
        return None
    citation_numbers = {int(match) for match in matches}
    if any(number < 1 or number > len(chunks) for number in citation_numbers):
        return None
    sentences = [sentence.strip() for sentence in SENTENCE_PATTERN.split(answer_text) if sentence.strip()]
    if any(not CITATION_PATTERN.search(sentence) for sentence in sentences):
        return None

    citations = []
    for number in sorted(citation_numbers):
        chunk = chunks[number - 1]
        metadata = chunk["metadata"]
        citations.append(
            {
                "id": chunk["id"],
                "source": metadata["source_file"],
                "page": _page_value(metadata),
                "snippet": chunk["text"],
            }
        )
    return citations


def _location(metadata: dict[str, Any]) -> str:
    if metadata.get("page_number") is not None:
        return f", page {metadata['page_number']}"
    if metadata.get("row_number") is not None:
        return f", row {metadata['row_number']}"
    return ""


def _page_value(metadata: dict[str, Any]) -> int | str | None:
    if metadata.get("page_number") is not None:
        return int(metadata["page_number"])
    if metadata.get("row_number") is not None:
        return f"row {metadata['row_number']}"
    return None


def _confidence(score: float) -> float:
    bounded_score = max(-60.0, min(60.0, score))
    return round(1 / (1 + exp(-bounded_score)), 4)


def _unknown_result(
    latency_ms: int,
    response: LLMResponse | None = None,
) -> dict[str, Any]:
    return {
        "answer": UNKNOWN_ANSWER,
        "citations": [],
        "confidence": 0.0,
        "tokens": (
            response.tokens.as_dict()
            if response is not None
            else {"prompt": 0, "completion": 0, "total": 0}
        ),
        "latency_ms": latency_ms,
    }


def _elapsed_ms(started_at: float) -> int:
    return round((time.perf_counter() - started_at) * 1000)
