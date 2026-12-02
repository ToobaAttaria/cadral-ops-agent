import re
from pathlib import Path

from fpdf import FPDF


ROOT_DIR = Path(__file__).resolve().parents[1]
SOURCE_DIR = ROOT_DIR / "data" / "pdf_source"
OUTPUT_DIR = ROOT_DIR / "data" / "pdf"

CHARACTER_MAP = str.maketrans(
    {
        "\u2018": "'",
        "\u2019": "'",
        "\u201c": '"',
        "\u201d": '"',
        "\u2013": "-",
        "\u2014": "--",
        "\u2026": "...",
        "\u00a0": " ",
        "\u2022": "-",
    }
)


def pdf_safe_text(text: str) -> str:
    normalized = text.translate(CHARACTER_MAP)
    return normalized.encode("latin-1", errors="replace").decode("latin-1")


def clean_inline_markdown(text: str) -> str:
    text = re.sub(r"!\[([^\]]*)\]\([^)]+\)", r"\1", text)
    text = re.sub(r"\[([^\]]+)\]\([^)]+\)", r"\1", text)
    text = re.sub(r"(```|~~~)", "", text)
    return re.sub(r"(\*\*|__|\*|_|~~|`)", "", text).strip()


def document_title(lines: list[str], fallback: str) -> str:
    for line in lines:
        heading = re.match(r"^\s*#\s+(.+?)\s*#*\s*$", line)
        if heading:
            return clean_inline_markdown(heading.group(1))
    return fallback.replace("-", " ").replace("_", " ").title()


def write_pdf(source: Path, destination: Path) -> None:
    lines = source.read_text(encoding="utf-8-sig").splitlines()
    title = document_title(lines, source.stem)
    pdf = FPDF()
    pdf.set_auto_page_break(auto=True, margin=18)
    pdf.add_page()
    pdf.set_title(pdf_safe_text(title))
    pdf.set_font("Helvetica", size=11)

    paragraph: list[str] = []
    in_code_block = False

    def flush_paragraph() -> None:
        if paragraph:
            text = " ".join(part.strip() for part in paragraph)
            pdf.set_font("Helvetica", size=11)
            pdf.multi_cell(0, 7, pdf_safe_text(clean_inline_markdown(text)))
            pdf.ln(2)
            paragraph.clear()

    for line in lines:
        stripped = line.strip()
        if stripped.startswith("```") or stripped.startswith("~~~"):
            flush_paragraph()
            in_code_block = not in_code_block
            continue
        if not stripped:
            flush_paragraph()
            continue

        heading = re.match(r"^(#{1,6})\s+(.+?)\s*#*\s*$", stripped)
        if heading and not in_code_block:
            flush_paragraph()
            level = len(heading.group(1))
            pdf.set_font("Helvetica", "B", max(13, 19 - level))
            pdf.multi_cell(
                0,
                8,
                pdf_safe_text(clean_inline_markdown(heading.group(2))),
            )
            pdf.ln(2)
            continue

        if re.fullmatch(r"([-*_]\s*){3,}", stripped):
            flush_paragraph()
            pdf.ln(2)
            continue

        if not in_code_block:
            list_item = re.match(r"^\s*(?:[-*+]|\d+[.)])\s+(.+)$", line)
            if list_item:
                flush_paragraph()
                pdf.set_font("Helvetica", size=11)
                pdf.multi_cell(
                    0,
                    7,
                    pdf_safe_text("- " + clean_inline_markdown(list_item.group(1))),
                )
                continue
            if stripped.startswith(">"):
                line = stripped.lstrip(">").strip()

        paragraph.append(line)

    flush_paragraph()
    destination.parent.mkdir(parents=True, exist_ok=True)
    pdf.output(str(destination))


def main() -> None:
    sources = sorted(SOURCE_DIR.rglob("*.md"))
    for source in sources:
        destination = OUTPUT_DIR / source.relative_to(SOURCE_DIR).with_suffix(".pdf")
        write_pdf(source, destination)
        print(f"Created {destination.relative_to(ROOT_DIR)}")
    print(f"Converted {len(sources)} Markdown file(s) to PDF.")


if __name__ == "__main__":
    main()
