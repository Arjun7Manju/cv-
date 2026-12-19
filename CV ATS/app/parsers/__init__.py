"""Document parser dispatcher for PDF, DOCX, and TXT resumes."""

from pathlib import Path
from .base import ParsedDocument
from .pdf_parser import parse_pdf
from .docx_parser import parse_docx
from .txt_parser import parse_txt


SUPPORTED_EXTENSIONS = {".pdf", ".docx", ".txt"}


def parse_resume_bytes(filename: str, content: bytes) -> ParsedDocument:
    """Parse uploaded resume bytes according to extension (with magic-byte fallback)."""
    ext = Path(filename).suffix.lower()
    if ext == ".pdf" or content[:5] == b"%PDF-":
        return parse_pdf(filename, content)
    if ext == ".docx" or content[:2] == b"PK":
        return parse_docx(filename, content)
    if ext == ".txt":
        return parse_txt(filename, content)
    raise ValueError(
        f"Unsupported file format '{ext or 'unknown'}'. Please upload a .pdf, .docx, or .txt resume."
    )
