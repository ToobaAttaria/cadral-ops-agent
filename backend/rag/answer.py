import re
import time
from math import exp
from typing import Any, Callable

from backend.config import settings
from backend.llm.client import LLMClient, LLMResponse
from backend.rag.retriever import HybridRetriever


UNKNOWN_ANSWER = "I don't know"
CITATION_GROUP_PATTERN = re.compile(
    r"\[(\s*\d+(?:\s*[,;，；]\s*\d+)*\s*)\]"
    r"|【(\s*\d+(?:\s*[,;，；]\s*\d+)*\s*)】"
    r"|［(\s*\d+(?:\s*[,;，；]\s*\d+)*\s*)］"
)


def answer_question(
    question: str,
    *,
    retriever: HybridRetriever | None = None,
    llm_client: LLMClient | None = None,
    debug_callback: Callable[[str], None] | None = None,
) -> dict[str, Any]:
    if not question.strip():
        raise ValueError("Question must not be empty.")

    started_at = time.perf_counter()
    chunks = (retriever or HybridRetriever()).retrieve(question)
    _debug_retrieval(chunks, debug_callback)
    if not chunks:
        _debug(debug_callback, "Fallback: below threshold; no chunks were retrieved.")
        return _unknown_result(_elapsed_ms(started_at))
    if float(chunks[0]["score"]) < settings.rag_min_score:
        _debug(
            debug_callback,
            "Fallback: below threshold; "
            f"top rerank score {float(chunks[0]['score']):.4f} "
            f"is less than RAG_MIN_SCORE={settings.rag_min_score:.4f}.",
        )
        return _unknown_result(_elapsed_ms(started_at))

    messages = [
        {
            "role": "system",
            "content": (
                "Answer the user using only the supplied source excerpts. "
                "Do not add facts, assumptions, or outside knowledge. Cite factual "
                "claims using only excerpt numbers that are present. Citation formats "
                "include [1], [1][2], [1, 2], and 【1】【2】. A citation may follow "
                "the supported sentence or be grouped at the end of the answer when "
                "the cited excerpts support the full answer. If the excerpts do not "
                "support an answer, reply exactly: I don't know"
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
        _debug(debug_callback, "Fallback: LLM said I don't know.")
        return _unknown_result(_elapsed_ms(started_at), response)

    citations, validation_error = _validated_citations(answer_text, chunks)
    if citations is None:
        _debug(debug_callback, f"Fallback: citation validation failed; {validation_error}")
        return _unknown_result(_elapsed_ms(started_at), response)
    return {
        "answer": answer_text,
        "citations": citations,
        "confidence": _confidence(float(chunks[0]["score"])),
        "tokens": response.tokens.as_dict(),
        "latency_ms": _elapsed_ms(started_at),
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
