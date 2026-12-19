"""Shared data structures for parsed resume documents across PDF, DOCX, and TXT."""

from dataclasses import dataclass, field
from typing import List, Optional, Tuple


@dataclass
class TextRun:
    text: str
    page: int = 1
    x0: Optional[float] = None
    y0: Optional[float] = None
    x1: Optional[float] = None
    y1: Optional[float] = None
    font_name: Optional[str] = None
    font_size_pt: Optional[float] = None
    color_hex: Optional[str] = None
    is_bold: bool = False
    is_italic: bool = False
    in_header_footer: bool = False
    in_table: bool = False
    in_textbox: bool = False


@dataclass
class PageMetrics:
    page_number: int
    width_pt: float = 612.0
    height_pt: float = 792.0
    text_length: int = 0
    images_count: int = 0
    vector_boxes_count: int = 0
    horizontal_rules_count: int = 0
    vertical_rules_count: int = 0
    filled_shapes_count: int = 0
    detected_columns: int = 1
    column_evidence: List[str] = field(default_factory=list)


@dataclass
class ParsedDocument:
    filename: str
    file_type: str  # "pdf", "docx", "txt"
    file_size_bytes: int
    page_count: int
    raw_text: str
    lines: List[str] = field(default_factory=list)
    runs: List[TextRun] = field(default_factory=list)
    pages: List[PageMetrics] = field(default_factory=list)
    tables_count: int = 0
    images_count: int = 0
    text_boxes_count: int = 0
    decorative_elements_count: int = 0
    header_footer_text: str = ""
    hidden_white_text_runs: List[str] = field(default_factory=list)
    colors_detected: List[str] = field(default_factory=list)
    is_scanned_pdf: bool = False
    multi_column_pages: List[int] = field(default_factory=list)
    column_evidence: List[str] = field(default_factory=list)
    table_snippets: List[str] = field(default_factory=list)
    textbox_snippets: List[str] = field(default_factory=list)
    parser_warnings: List[str] = field(default_factory=list)
