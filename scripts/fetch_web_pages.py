import hashlib
import re
from pathlib import Path
from urllib.parse import urlsplit

import requests
from bs4 import BeautifulSoup
from requests.adapters import HTTPAdapter
from urllib3.util.retry import Retry


ROOT_DIR = Path(__file__).resolve().parents[1]
URLS_FILE = ROOT_DIR / "data" / "web_urls.txt"
OUTPUT_DIR = ROOT_DIR / "data" / "web"
USER_AGENT = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
    "AppleWebKit/537.36 (KHTML, like Gecko) "
    "Chrome/131.0.0.0 Safari/537.36"
)
REMOVE_TAGS = (
    "script",
    "style",
    "noscript",
    "nav",
    "footer",
    "header",
    "aside",
    "form",
    "button",
    "svg",
)


def create_session() -> requests.Session:
    retry = Retry(
        total=3,
        connect=3,
        read=3,
        status=3,
        backoff_factor=1,
        status_forcelist=(429, 500, 502, 503, 504),
        allowed_methods=frozenset({"GET"}),
        respect_retry_after_header=True,
        raise_on_status=False,
    )
    adapter = HTTPAdapter(max_retries=retry)
    session = requests.Session()
    session.headers.update(
        {
            "User-Agent": USER_AGENT,
            "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
            "Accept-Language": "en-GB,en;q=0.9",
        }
    )
    session.mount("http://", adapter)
    session.mount("https://", adapter)
    return session


def output_name(url: str) -> str:
    parts = urlsplit(url)
    path_name = Path(parts.path.rstrip("/")).name
    base = f"{parts.hostname or 'page'}-{path_name or 'index'}"
    slug = re.sub(r"[^a-zA-Z0-9]+", "-", base).strip("-").lower()[:80]
    suffix = hashlib.sha256(url.encode("utf-8")).hexdigest()[:8]
    return f"{slug or 'page'}-{suffix}.html"


def clean_page(markup: str) -> str:
    soup = BeautifulSoup(markup, "html.parser")
    title = soup.title.get_text(" ", strip=True) if soup.title else ""

    candidates = (soup.find("main"), soup.find("article"), soup.body, soup)
    content = next(
        (
            candidate
            for candidate in candidates
            if candidate is not None and candidate.get_text(" ", strip=True)
        ),
        None,
    )
    if content is None:
        raise ValueError("page contains no readable text")

    cleaned_soup = BeautifulSoup(str(content), "html.parser")
    for element in cleaned_soup.find_all(REMOVE_TAGS):
        element.decompose()
    for element in cleaned_soup.find_all(True):
        element.attrs = {}

    readable_text = cleaned_soup.get_text(" ", strip=True)
    if not readable_text:
        raise ValueError("page contains no readable main text")

    content = cleaned_soup.find("main") or cleaned_soup.find("article")
    if content is None:
        content = cleaned_soup.body or cleaned_soup

    output = BeautifulSoup("", "html.parser")
    html = output.new_tag("html")
    head = output.new_tag("head")
    title_tag = output.new_tag("title")
    title_tag.string = title or "Web page"
    head.append(title_tag)
    body = output.new_tag("body")
    main = output.new_tag("main")
    for child in list(content.contents):
        main.append(child.extract())
    body.append(main)
    html.append(head)
    html.append(body)
    output.append(html)
    return output.prettify()


def main() -> int:
    if not URLS_FILE.exists():
        raise FileNotFoundError(f"URL list not found: {URLS_FILE}")

    urls = [
        line.strip()
        for line in URLS_FILE.read_text(encoding="utf-8-sig").splitlines()
        if line.strip() and not line.lstrip().startswith("#")
    ]
    OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
    failed: list[tuple[str, str]] = []
    saved = 0

    with create_session() as session:
        for url in urls:
            try:
                parts = urlsplit(url)
                if parts.scheme not in {"http", "https"} or not parts.netloc:
                    raise ValueError("URL must use http or https and include a host")
                response = session.get(url, timeout=(10, 30))
                response.raise_for_status()
                cleaned_html = clean_page(response.text)
                destination = OUTPUT_DIR / output_name(url)
                destination.write_text(cleaned_html, encoding="utf-8")
                saved += 1
                print(f"Saved {url} -> {destination.relative_to(ROOT_DIR)}")
            except (requests.RequestException, ValueError) as error:
                failed.append((url, str(error)))
                print(f"Failed {url}: {error}")

    print(f"Saved {saved} of {len(urls)} page(s).")
    if failed:
        print(f"Failed URLs ({len(failed)}):")
        for url, reason in failed:
            print(f"- {url}: {reason}")
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
