import csv
import hashlib
import json
import re
import time
from collections import Counter
from pathlib import Path
from typing import Any

from bs4 import BeautifulSoup
import chromadb
from pypdf import PdfReader
from sentence_transformers import SentenceTransformer

from backend.config import settings


ROOT_DIR = Path(__file__).resolve().parents[2]
DATA_DIR = ROOT_DIR / "data"
COLLECTION_NAME = "cadral_knowledge"
CHUNK_TOKENS = 500
CHUNK_OVERLAP = 80
INDEX_BATCH_SIZE = 128
DEFAULT_EMBEDDING_MODEL = "BAAI/bge-small-en-v1.5"


def clean_text(text: str) -> str:
    text = text.replace("\x00", "").replace("\u200b", "")
    lines = [re.sub(r"[ \t]+", " ", line).strip() for line in text.splitlines()]
    text = "\n".join(line for line in lines)
    return re.sub(r"\n{3,}", "\n\n", text).strip()


def markdown_text(markdown: str) -> str:
    lines: list[str] = []
    for line in markdown.splitlines():
        line = re.sub(r"^\s{0,3}#{1,6}\s+", "", line)
        line = re.sub(r"!\[([^\]]*)\]\([^)]+\)", r"\1", line)
        line = re.sub(r"\[([^\]]+)\]\([^)]+\)", r"\1", line)
        line = re.sub(r"(```|~~~)", "", line)
        line = re.sub(r"(\*\*|__|\*|_|~~|`)", "", line)
        lines.append(line)
    return clean_text("\n".join(lines))


def fallback_title(path: Path) -> str:
    return path.stem.replace("-", " ").replace("_", " ").title()


def stable_chunk_id(source_file: str, location: str, index: int, text: str) -> str:
    value = f"{source_file}\0{location}\0{index}\0{text}"
    return hashlib.sha256(value.encode("utf-8")).hexdigest()


def encode_source_tokens(text: str, tokenizer: Any) -> list[int]:
    original_limit = tokenizer.model_max_length
    try:
        tokenizer.model_max_length = max(original_limit, len(text) + 2)
        return tokenizer.encode(text, add_special_tokens=False)
    finally:
        tokenizer.model_max_length = original_limit


def add_chunks(
    records: list[dict[str, Any]],
    text: str,
    source_file: str,
    doc_type: str,
    title: str,
    tokenizer: Any,
    location: str = "",
    page_number: int | None = None,
    one_chunk: bool = False,
) -> None:
    text = clean_text(text)
    if not text:
        return

    if one_chunk:
        text_chunks = [text]
    else:
        token_ids = encode_source_tokens(text, tokenizer)
        text_chunks = []
        step = CHUNK_TOKENS - CHUNK_OVERLAP
        for start in range(0, len(token_ids), step):
            chunk_ids = token_ids[start : start + CHUNK_TOKENS]
            chunk = tokenizer.decode(
                chunk_ids,
                skip_special_tokens=True,
                clean_up_tokenization_spaces=True,
            ).strip()
            if chunk:
                text_chunks.append(chunk)

    for index, chunk in enumerate(text_chunks):
        chunk_id = stable_chunk_id(source_file, location, index, chunk)
        metadata: dict[str, Any] = {
            "source_file": source_file,
            "doc_type": doc_type,
            "title": title,
            "chunk_id": chunk_id,
        }
        if page_number is not None:
            metadata["page_number"] = page_number
        if location.startswith("row:"):
            metadata["row_number"] = int(location.split(":", 1)[1])
        records.append({"id": chunk_id, "text": chunk, "metadata": metadata})


def load_markdown(tokenizer: Any) -> tuple[list[dict[str, Any]], int]:
    records: list[dict[str, Any]] = []
    files = sorted((DATA_DIR / "docs").rglob("*.md"))
    for path in files:
        content = path.read_text(encoding="utf-8-sig")
        heading = re.search(r"^\s{0,3}#\s+(.+?)\s*#*\s*$", content, re.MULTILINE)
        title = heading.group(1).strip() if heading else fallback_title(path)
        source_url = re.search(
            r"^\s*Source URL:\s*(https?://\S+)\s*$",
            content,
            re.MULTILINE,
        )
        source_file = (
            source_url.group(1)
            if source_url
            else path.relative_to(ROOT_DIR).as_posix()
        )
        add_chunks(
            records,
            markdown_text(content),
            source_file,
            "markdown",
            title,
            tokenizer,
        )
    return records, len(files)


def load_pdfs(tokenizer: Any) -> tuple[list[dict[str, Any]], int]:
    records: list[dict[str, Any]] = []
    files = sorted((DATA_DIR / "pdf").rglob("*.pdf"))
    for path in files:
        reader = PdfReader(str(path))
        document_info = reader.metadata
        title = str(
            document_info.title if document_info and document_info.title else fallback_title(path)
        ).strip()
        source_file = path.relative_to(ROOT_DIR).as_posix()
        for page_number, page in enumerate(reader.pages, start=1):
            add_chunks(
                records,
                page.extract_text() or "",
                source_file,
                "pdf",
                title,
                tokenizer,
                location=f"page:{page_number}",
                page_number=page_number,
            )
    return records, len(files)


def load_html(tokenizer: Any) -> tuple[list[dict[str, Any]], int]:
    records: list[dict[str, Any]] = []
    files = sorted((DATA_DIR / "web").rglob("*.html"))
    for path in files:
        soup = BeautifulSoup(path.read_text(encoding="utf-8-sig"), "html.parser")
        title_tag = soup.find("title")
        title = (
            title_tag.get_text(" ", strip=True)
            if title_tag is not None
            else fallback_title(path)
        )
        content = soup.body or soup
        add_chunks(
            records,
            content.get_text("\n", strip=True),
            path.relative_to(ROOT_DIR).as_posix(),
            "html",
            title,
            tokenizer,
        )
    return records, len(files)


def row_text(row: dict[str | None, str | None]) -> str:
    values = [
        f"{(key or 'field').replace('_', ' ').strip()}: {value.strip()}"
        for key, value in row.items()
        if value and value.strip()
    ]
    return ". ".join(values)


def row_title(row: dict[str | None, str | None], default: str) -> str:
    for key in ("name", "question", "title", "sku"):
        value = row.get(key)
        if value and value.strip():
            return value.strip()
    return default


def load_csvs(tokenizer: Any) -> tuple[list[dict[str, Any]], int]:
    records: list[dict[str, Any]] = []
    files = sorted((DATA_DIR / "csv").rglob("*.csv"))
    for path in files:
        with path.open("r", encoding="utf-8-sig", newline="") as source:
            for row_number, row in enumerate(csv.DictReader(source), start=1):
                text = row_text(row)
                if not text:
                    continue
                add_chunks(
                    records,
                    text,
                    path.relative_to(ROOT_DIR).as_posix(),
                    "csv",
                    row_title(row, fallback_title(path)),
                    tokenizer,
                    location=f"row:{row_number}",
                    one_chunk=True,
                )
    return records, len(files)


def bm25_tokens(text: str) -> list[str]:
    return re.findall(r"\w+|[^\w\s]", text.casefold())


def index_records(
    records: list[dict[str, Any]],
    model: SentenceTransformer,
    index_path: Path,
) -> None:
    index_path.mkdir(parents=True, exist_ok=True)
    corpus_path = index_path / "bm25_corpus.json"
    if corpus_path.exists():
        corpus_path.unlink()

    texts = [record["text"] for record in records]
    embeddings = model.encode(
        texts,
        batch_size=32,
        convert_to_numpy=True,
        normalize_embeddings=True,
        show_progress_bar=True,
    )

    client = chromadb.PersistentClient(path=str(index_path))
    collections = client.list_collections()
    if any(
        (collection if isinstance(collection, str) else collection.name)
        == COLLECTION_NAME
        for collection in collections
    ):
        client.delete_collection(name=COLLECTION_NAME)
    collection = client.create_collection(
        name=COLLECTION_NAME,
        metadata={"hnsw:space": "cosine"},
    )

    for start in range(0, len(records), INDEX_BATCH_SIZE):
        batch = records[start : start + INDEX_BATCH_SIZE]
        collection.add(
            ids=[record["id"] for record in batch],
            documents=[record["text"] for record in batch],
            metadatas=[record["metadata"] for record in batch],
            embeddings=embeddings[start : start + len(batch)].tolist(),
        )

    corpus = {
        "version": 1,
        "documents": [
            {
                "chunk_id": record["id"],
                "text": record["text"],
                "metadata": record["metadata"],
                "tokens": bm25_tokens(record["text"]),
            }
            for record in records
        ],
    }
    temporary_path = corpus_path.with_suffix(".json.tmp")
    temporary_path.write_text(
        json.dumps(corpus, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )
    temporary_path.replace(corpus_path)


def ingest_documents() -> None:
    started_at = time.perf_counter()
    model_name = settings.embedding_model or DEFAULT_EMBEDDING_MODEL
    model = SentenceTransformer(model_name, device="cpu")
    tokenizer = model.tokenizer

    documents_by_type: Counter[str] = Counter()
    records: list[dict[str, Any]] = []
    loaders = (
        ("pdf", load_pdfs),
        ("markdown", load_markdown),
        ("html", load_html),
        ("csv", load_csvs),
    )
    for doc_type, loader in loaders:
        loaded_records, document_count = loader(tokenizer)
        records.extend(loaded_records)
        documents_by_type[doc_type] = document_count

    if not records:
        raise ValueError("No readable source content found; refusing to build empty indexes.")

    configured_path = Path(settings.chroma_path or "./chroma_db").expanduser()
    index_path = configured_path if configured_path.is_absolute() else ROOT_DIR / configured_path
    index_records(records, model, index_path)

    elapsed = time.perf_counter() - started_at
    print("Documents per type:")
    for doc_type in ("pdf", "markdown", "html", "csv"):
        print(f"  {doc_type}: {documents_by_type[doc_type]}")
    print(f"Total chunks: {len(records)}")
    print(f"Persistent index: {index_path}")
    print(f"Time taken: {elapsed:.2f} seconds")


if __name__ == "__main__":
    ingest_documents()
