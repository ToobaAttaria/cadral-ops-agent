import logging
import re
import time
from functools import lru_cache
from math import exp
from pathlib import Path
from typing import Any, Callable

from backend.config import settings
from backend.llm.client import LLMClient, LLMResponse
from backend.rag.retriever import HybridRetriever, index_path


UNKNOWN_ANSWER = "I don't know"
LOGGER = logging.getLogger(__name__)
CITATION_GROUP_PATTERN = re.compile(
    r"\[(\s*\d+(?:\s*[,;，；]\s*\d+)*\s*)\]"
    r"|【(\s*\d+(?:\s*[,;，；]\s*\d+)*\s*)】"
    r"|［(\s*\d+(?:\s*[,;，；]\s*\d+)*\s*)］"
)


@lru_cache(maxsize=2)
def _cached_retriever(path: str) -> HybridRetriever:
    return HybridRetriever(Path(path))


def _default_retriever() -> HybridRetriever:
    return _cached_retriever(str(index_path()))


def answer_question(
    question: str,
    *,
    retrieval_query: str | None = None,
    retriever: HybridRetriever | None = None,
    llm_client: LLMClient | None = None,
    debug_callback: Callable[[str], None] | None = None,
) -> dict[str, Any]:
    if not question.strip():
        raise ValueError("Question must not be empty.")

    started_at = time.perf_counter()
    search_query = retrieval_query if retrieval_query is not None else question
    if not search_query.strip():
        raise ValueError("Retrieval query must not be empty.")
    chunks = (retriever or _default_retriever()).retrieve(search_query)
    _debug_retrieval(chunks, debug_callback)
    if not chunks:
        reason = "No chunks were retrieved."
        _debug(debug_callback, f"Fallback: below threshold; {reason}")
        return _unknown_result(_elapsed_ms(started_at), reason=reason)
    if float(chunks[0]["score"]) < settings.rag_min_score:
        reason = (
            f"Top rerank score {float(chunks[0]['score']):.4f} is below "
            f"RAG_MIN_SCORE={settings.rag_min_score:.4f}."
        )
        _debug(
            debug_callback,
            f"Fallback: below threshold; {reason}",
        )
        return _unknown_result(_elapsed_ms(started_at), reason=reason)

    messages = [
        {
            "role": "system",
            "content": (
                "Answer in 1-3 concise sentences using only the supplied excerpts. "
                "Do not add facts, assumptions, or outside knowledge. Every factual "
                "sentence must end with an exact numeric citation such as [1] or [1][2], "
                "using only the excerpt numbers shown. Source names without numeric "
                "citations are not citations. Example: 'You may return an eligible item "
                "within 30 calendar days after delivery [1].' If you cannot cite every "
                "factual sentence, or the excerpts do not support an answer, reply "
                "exactly: I don't know"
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
    answer_text = _normalize_final_answer(response.text.strip())
    _debug(debug_callback, f"RAW LLM OUTPUT:\n{response.text}")
    if answer_text.casefold().rstrip(".") == UNKNOWN_ANSWER.casefold():
        reason = "The LLM said I don't know."
        _debug(debug_callback, f"Fallback: {reason}")
        return _unknown_result(_elapsed_ms(started_at), reason=reason, response=response)

    citations, validation_error = _validated_citations(answer_text, chunks)
    if citations is None:
        reason = f"Citation validation failed: {validation_error}"
        _debug(debug_callback, f"Fallback: {reason}")
        return _unknown_result(_elapsed_ms(started_at), reason=reason, response=response)
    return {
        "answer": answer_text,
        "citations": citations,
        "confidence": _confidence(float(chunks[0]["score"])),
        "status": "success",
        "reason": "Grounded answer passed citation validation.",
        "tokens": response.tokens.as_dict(),
        "latency_ms": _elapsed_ms(started_at),
        "provider": response.provider,
        "model": response.model,
    }


def _normalize_final_answer(answer_text: str) -> str:
    return answer_text.translate(
        str.maketrans(
            {
                "【": "[",
                "】": "]",
                "［": "[",
                "］": "]",
                "‑": "-",
            }
        )
    )


def _debug_retrieval(
    chunks: list[dict[str, Any]],
    debug_callback: Callable[[str], None] | None,
) -> None:
    _debug(debug_callback, f"RAG_MIN_SCORE={settings.rag_min_score:.4f}")
    if not chunks:
        _debug(debug_callback, "Retrieved chunks: none")
        return
    _debug(debug_callback, f"Retrieved chunks: {len(chunks)}")
    for index, chunk in enumerate(chunks, start=1):
        source = chunk["metadata"].get("source_file", "unknown source")
        _debug(
            debug_callback,
            f"  [{index}] source={source}; rerank_score={float(chunk['score']):.4f}",
        )


def _debug(
    debug_callback: Callable[[str], None] | None,
    message: str,
) -> None:
    if debug_callback is not None:
        debug_callback(message)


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
) -> tuple[list[dict[str, Any]] | None, str | None]:
    citation_numbers: set[int] = set()
    for match in CITATION_GROUP_PATTERN.finditer(answer_text):
        group = next(group for group in match.groups() if group is not None)
        citation_numbers.update(int(number) for number in re.findall(r"\d+", group))
    if not citation_numbers:
        return None, "no recognized numeric citation was found (rule: cite at least one retrieved chunk)"
    invalid_numbers = sorted(
        number for number in citation_numbers if number < 1 or number > len(chunks)
    )
    if invalid_numbers:
        return (
            None,
            f"citation id(s) {invalid_numbers} do not exist in the retrieved chunks "
            f"(rule: cite only ids 1 through {len(chunks)})",
        )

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
    return citations, None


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
    *,
    reason: str,
    response: LLMResponse | None = None,
) -> dict[str, Any]:
    LOGGER.info("RAG answer fallback: %s", reason)
    return {
        "answer": UNKNOWN_ANSWER,
        "citations": [],
        "confidence": 0.0,
        "status": "fallback",
        "reason": reason,
        "tokens": (
            response.tokens.as_dict()
            if response is not None
            else {"prompt": 0, "completion": 0, "total": 0}
        ),
        "latency_ms": latency_ms,
        "provider": response.provider if response is not None else None,
        "model": response.model if response is not None else None,
    }


def _elapsed_ms(started_at: float) -> int:
    return round((time.perf_counter() - started_at) * 1000)
