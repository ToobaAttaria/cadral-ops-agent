import hashlib
import json
import re
from pathlib import Path
from typing import Any
from urllib.parse import urlsplit


ROOT_DIR = Path(__file__).resolve().parents[1]
EXPORT_PATH = ROOT_DIR / "data" / "apify" / "export.json"
OUTPUT_DIR = ROOT_DIR / "data" / "docs"
MIN_TEXT_CHARACTERS = 100


def record_title(record: dict[str, Any]) -> str:
    title = record.get("title")
    if not isinstance(title, str) or not title.strip():
        metadata = record.get("metadata")
        title = metadata.get("title") if isinstance(metadata, dict) else None
    if not isinstance(title, str) or not title.strip():
        raise ValueError(f"Apify record has no title: {record.get('url', '<missing URL>')}")
    return title.strip()


def output_name(url: str) -> str:
    parts = urlsplit(url)
    if parts.scheme not in {"http", "https"} or not parts.hostname:
        raise ValueError(f"Invalid source URL: {url}")
    slug_source = f"{parts.hostname}-{parts.path or 'index'}"
    slug = re.sub(r"[^a-z0-9]+", "-", slug_source.casefold()).strip("-")[:80].strip("-")
    suffix = hashlib.sha256(url.encode("utf-8")).hexdigest()[:10]
    return f"apify-{slug or 'page'}-{suffix}.md"


def clean_source_url(url: str) -> str:
    cleaned = re.split(r"\?|#|%23", url, maxsplit=1, flags=re.IGNORECASE)[0].rstrip()
    parts = urlsplit(cleaned)
    if parts.scheme not in {"http", "https"} or not parts.hostname:
        raise ValueError(f"Invalid source URL: {url}")
    return cleaned


def load_records() -> list[dict[str, Any]]:
    data = json.loads(EXPORT_PATH.read_text(encoding="utf-8"))
    if isinstance(data, list):
        records = data
    elif isinstance(data, dict):
        records = next(
            (
                data[key]
                for key in ("records", "items", "data", "results")
                if isinstance(data.get(key), list)
            ),
            None,
        )
    else:
        records = None
    if not isinstance(records, list):
        raise ValueError("Apify export must contain a list of records.")
    if not all(isinstance(record, dict) for record in records):
        raise ValueError("Every Apify export record must be a JSON object.")
    return records


def main() -> int:
    if not EXPORT_PATH.is_file():
        raise FileNotFoundError(f"Apify export not found: {EXPORT_PATH}")

    OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
    seen_urls: set[str] = set()
    written = 0
    skipped_short = 0
    skipped_duplicate = 0

    for record in load_records():
        markdown = record.get("markdown")
        text = record.get("text")
        candidates = [
            value.strip()
            for value in (markdown, text)
            if isinstance(value, str) and value.strip()
        ]
        body = next(
            (candidate for candidate in candidates if len(candidate) >= MIN_TEXT_CHARACTERS),
            candidates[0] if candidates else "",
        )
        body = "\n".join(line.rstrip() for line in body.splitlines())
        if len(body) < MIN_TEXT_CHARACTERS:
            skipped_short += 1
            continue
        url = record.get("url")
        if not isinstance(url, str) or not url.strip():
            raise ValueError("Apify record is missing a source URL.")
        original_url = url.strip()
        source_url = clean_source_url(original_url)
        title = record_title(record)
        if source_url in seen_urls:
            skipped_duplicate += 1
            continue
        seen_urls.add(source_url)

        content = f"# {title}\n\nSource URL: {source_url}\n\n{body}\n"
        destination = OUTPUT_DIR / output_name(original_url)
        destination.write_text(content, encoding="utf-8")
        written += 1

    print(
        f"Wrote {written} Markdown file(s) to data/docs. "
        f"Skipped {skipped_short} empty/short record(s) and "
        f"{skipped_duplicate} duplicate URL record(s)."
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
