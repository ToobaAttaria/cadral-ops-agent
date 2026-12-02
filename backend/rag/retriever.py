import json
from functools import lru_cache
from pathlib import Path
from typing import Any

import chromadb
from rank_bm25 import BM25Okapi
from sentence_transformers import CrossEncoder, SentenceTransformer

from backend.config import settings
from backend.rag.ingest import (
    COLLECTION_NAME,
    DEFAULT_EMBEDDING_MODEL,
    bm25_tokens,
)


ROOT_DIR = Path(__file__).resolve().parents[2]
RERANKER_MODEL = "cross-encoder/ms-marco-MiniLM-L-6-v2"
RRF_CONSTANT = 60
INITIAL_CANDIDATES = 20
FINAL_RESULTS = 5


@lru_cache(maxsize=1)
def embedding_model() -> SentenceTransformer:
    return SentenceTransformer(settings.embedding_model or DEFAULT_EMBEDDING_MODEL, device="cpu")


@lru_cache(maxsize=1)
def reranker_model() -> CrossEncoder:
    return CrossEncoder(RERANKER_MODEL, device="cpu")


def index_path() -> Path:
    configured = Path(settings.chroma_path).expanduser()
    return configured if configured.is_absolute() else ROOT_DIR / configured


def reciprocal_rank_fusion(
    rankings: list[list[dict[str, Any]]],
    constant: int = RRF_CONSTANT,
) -> list[dict[str, Any]]:
    scores: dict[str, float] = {}
    chunks: dict[str, dict[str, Any]] = {}
    for ranking in rankings:
        seen: set[str] = set()
        for rank, chunk in enumerate(ranking, start=1):
            chunk_id = str(chunk["id"])
            if chunk_id in seen:
                continue
            seen.add(chunk_id)
            scores[chunk_id] = scores.get(chunk_id, 0.0) + 1 / (constant + rank)
            chunks[chunk_id] = chunk
    return [
        {**chunks[chunk_id], "rrf_score": score}
        for chunk_id, score in sorted(
            scores.items(),
            key=lambda item: (-item[1], item[0]),
        )
    ]


class HybridRetriever:
    def __init__(self, path: Path | None = None) -> None:
        self.path = path or index_path()
        corpus_path = self.path / "bm25_corpus.json"
        if not corpus_path.is_file():
            raise FileNotFoundError(f"BM25 corpus not found: {corpus_path}")
        corpus = json.loads(corpus_path.read_text(encoding="utf-8"))
        documents = corpus.get("documents")
        if not isinstance(documents, list) or not documents:
            raise ValueError(f"BM25 corpus has no documents: {corpus_path}")
        self.documents: list[dict[str, Any]] = documents
        self.bm25 = BM25Okapi(
            [document.get("tokens") or bm25_tokens(document["text"]) for document in documents]
        )

        client = chromadb.PersistentClient(path=str(self.path))
        self.collection = client.get_collection(name=COLLECTION_NAME)

    def retrieve(self, query: str) -> list[dict[str, Any]]:
        normalized_query = query.strip()
        if not normalized_query:
            raise ValueError("Search query must not be empty.")

        rankings = [
            self._bm25_search(normalized_query),
            self._vector_search(normalized_query),
        ]
        fused = reciprocal_rank_fusion(rankings)[:INITIAL_CANDIDATES]
        if not fused:
            return []

        pairs = [(normalized_query, chunk["text"]) for chunk in fused]
        scores = reranker_model().predict(
            pairs,
            batch_size=min(16, len(pairs)),
            show_progress_bar=False,
        )
        ranked: list[dict[str, Any]] = []
        for chunk, score in zip(fused, scores, strict=True):
            score_value = float(score[0] if hasattr(score, "__len__") else score)
            ranked.append(
                {
                    "id": chunk["id"],
                    "text": chunk["text"],
                    "score": score_value,
                    "rrf_score": chunk["rrf_score"],
                    "metadata": chunk["metadata"],
                }
            )
        ranked.sort(key=lambda chunk: (-chunk["score"], chunk["id"]))
        return ranked[:FINAL_RESULTS]

    def _bm25_search(self, query: str) -> list[dict[str, Any]]:
        query_tokens = bm25_tokens(query)
        scores = self.bm25.get_scores(query_tokens)
        ranked_indices = sorted(
            range(len(scores)),
            key=lambda index: (-float(scores[index]), index),
        )
        results = []
        for index in ranked_indices:
            score = float(scores[index])
            if score <= 0:
                continue
            source = self.documents[index]
            results.append(
                {
                    "id": source["chunk_id"],
                    "text": source["text"],
                    "metadata": source["metadata"],
                    "bm25_score": score,
                }
            )
            if len(results) == INITIAL_CANDIDATES:
                break
        return results

    def _vector_search(self, query: str) -> list[dict[str, Any]]:
        count = self.collection.count()
        if count == 0:
            return []
        query_embedding = embedding_model().encode(
            query,
            convert_to_numpy=True,
            normalize_embeddings=True,
        )
        result = self.collection.query(
            query_embeddings=[query_embedding.tolist()],
            n_results=min(INITIAL_CANDIDATES, count),
            include=["documents", "metadatas"],
        )
        ids = result["ids"][0]
        texts = result["documents"][0]
        metadatas = result["metadatas"][0]
        chunks = []
        for chunk_id, text, metadata in zip(ids, texts, metadatas, strict=True):
            if text is not None and metadata is not None:
                chunks.append(
                    {
                        "id": chunk_id,
                        "text": text,
                        "metadata": metadata,
                    }
                )
        return chunks
