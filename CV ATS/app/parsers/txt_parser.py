"""Plain-text (.txt) resume parser."""

from .base import PageMetrics, ParsedDocument, TextRun


def parse_txt(filename: str, content: bytes) -> ParsedDocument:
    """Parse a plain-text resume."""
    try:
        raw_text = content.decode("utf-8")
    except UnicodeDecodeError:
        raw_text = content.decode("latin-1", errors="replace")

    lines = [ln.strip() for ln in raw_text.splitlines() if ln.strip()]
    word_count = len(raw_text.split())
    est_pages = max(1, (word_count + 475) // 500)
    runs = [TextRun(text=ln, page=1, font_name="Plain Text", font_size_pt=None) for ln in lines]

    return ParsedDocument(
        filename=filename,
        file_type="txt",
        file_size_bytes=len(content),
        page_count=est_pages,
        raw_text=raw_text.strip(),
        lines=lines,
        runs=runs,
        pages=[PageMetrics(page_number=1, text_length=len(raw_text.strip()), detected_columns=1)],
    )
