"""Pydantic response models for the ATS Resume Checker."""

from typing import List, Literal, Optional
from pydantic import BaseModel, Field


Severity = Literal["critical", "warning", "improvement"]
CheckStatus = Literal["pass", "warn", "fail", "info"]
ChecklistCategory = Literal["structure", "content", "final"]


class ChecklistItem(BaseModel):
    id: str
    category: ChecklistCategory
    title: str
    status: CheckStatus
    score: int = Field(ge=0, le=100)
    summary: str
    recommendation: Optional[str] = None
    evidence: List[str] = Field(default_factory=list)


class IssueHighlight(BaseModel):
    id: str
    severity: Severity
    category: ChecklistCategory
    title: str
    location: str
    detail: str
    suggestion: str
    snippet: Optional[str] = None


class BulletEvaluation(BaseModel):
    text: str
    section: str
    leading_word: str
    has_action_verb: bool
    has_weak_phrase: bool
    weak_phrase: Optional[str] = None
    has_metric: bool
    metrics_found: List[str] = Field(default_factory=list)
    status: Literal["strong", "needs_metrics", "weak_verb", "needs_both"]
    suggestion: str


class TimelineEntry(BaseModel):
    section: str
    title_or_context: str
    raw_date: str
    start_ym: Optional[str] = None
    end_ym: Optional[str] = None
    is_current: bool = False
    is_ordered_correctly: Optional[bool] = None
    note: Optional[str] = None


class ChronologyReport(BaseModel):
    is_reverse_chronological: Optional[bool] = None
    entries: List[TimelineEntry] = Field(default_factory=list)
    order_issues: List[str] = Field(default_factory=list)
    date_format_issues: List[str] = Field(default_factory=list)
    gaps_detected: List[str] = Field(default_factory=list)


class KeywordReport(BaseModel):
    has_job_description: bool = False
    jd_match_score: Optional[int] = None
    job_title_expected: Optional[str] = None
    job_title_found: Optional[bool] = None
    matched_keywords: List[str] = Field(default_factory=list)
    missing_keywords: List[str] = Field(default_factory=list)
    detected_tools_platforms: List[str] = Field(default_factory=list)
    detected_certifications: List[str] = Field(default_factory=list)
    detected_skills: List[str] = Field(default_factory=list)
    stuffing_flags: List[str] = Field(default_factory=list)
    buzzword_cliches: List[str] = Field(default_factory=list)
    hidden_text_detected: bool = False


class SpellingIssue(BaseModel):
    word: str
    suggestion: Optional[str] = None
    context: str
    location: str


class GrammarIssue(BaseModel):
    issue_type: str
    snippet: str
    explanation: str
    suggestion: str
    location: str


class WritingReport(BaseModel):
    spelling_issues: List[SpellingIssue] = Field(default_factory=list)
    grammar_issues: List[GrammarIssue] = Field(default_factory=list)


class FontUsage(BaseModel):
    name: str
    percentage: float
    is_standard: bool
    sizes_pt: List[float] = Field(default_factory=list)


class ContactInfo(BaseModel):
    email: Optional[str] = None
    phone: Optional[str] = None
    linkedin: Optional[str] = None
    github_or_portfolio: Optional[str] = None
    location: Optional[str] = None
    in_header_or_footer: bool = False


class DocumentTelemetry(BaseModel):
    filename: str
    file_type: str
    file_size_kb: float
    page_count: int
    word_count: int
    layout_type: Literal["single-column", "multi-column", "unknown"]
    column_count: int = 1
    fonts_used: List[FontUsage] = Field(default_factory=list)
    body_font_size_pt: Optional[float] = None
    heading_font_size_pt: Optional[float] = None
    tables_count: int = 0
    images_count: int = 0
    text_boxes_count: int = 0
    decorative_elements_count: int = 0
    colors_detected: List[str] = Field(default_factory=list)
    has_non_standard_colors: bool = False
    is_scanned_image_pdf: bool = False
    sections_detected: List[str] = Field(default_factory=list)
    non_standard_headings: List[str] = Field(default_factory=list)
    contact_info: ContactInfo = Field(default_factory=ContactInfo)
    ats_extracted_text: str = ""
    highlighted_lines: List[dict] = Field(default_factory=list)


class CategoryScores(BaseModel):
    structure_format: int = Field(ge=0, le=100)
    content_keywords: int = Field(ge=0, le=100)
    final_checks: int = Field(ge=0, le=100)


class ATSAnalysisReport(BaseModel):
    overall_score: int = Field(ge=0, le=100)
    verdict: str
    verdict_summary: str
    category_scores: CategoryScores
    checklist: List[ChecklistItem]
    issues: List[IssueHighlight]
    bullet_analysis: List[BulletEvaluation]
    chronology: ChronologyReport
    keywords: KeywordReport
    writing: WritingReport
    telemetry: DocumentTelemetry
