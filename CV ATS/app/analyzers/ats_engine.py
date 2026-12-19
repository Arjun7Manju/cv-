"""Main ATS Resume Analysis orchestrator combining structure, chronology, content, keywords, and writing."""

import re
from typing import Dict, List, Optional

from app.models import (
    ATSAnalysisReport,
    CategoryScores,
    ChecklistItem,
    DocumentTelemetry,
    IssueHighlight,
)
from app.parsers.base import ParsedDocument
from .chronology import evaluate_chronology
from .content_checks import (
    BULLET_PREFIX_RE,
    evaluate_content,
    extract_contact_info,
    extract_sections,
)
from .keywords import evaluate_keywords
from .structure_checks import evaluate_structure
from .writing_checks import evaluate_filename, evaluate_writing


def _avg_score(items: List[ChecklistItem], exclude_ids: set = set()) -> int:
    relevant = [it.score for it in items if it.id not in exclude_ids]
    if not relevant:
        return 100
    return round(sum(relevant) / len(relevant))


def _build_highlighted_lines(
    doc: ParsedDocument,
    bullets,
    writing_report,
    non_standard_headings: List[str],
    chronology_report,
) -> List[dict]:
    """Annotate extracted lines with inline ATS highlight metadata for the UI."""
    bullet_by_text = {b.text: b for b in bullets}
    typo_lines = {}
    for sp in writing_report.spelling_issues:
        m = re.search(r"Line\s+(\d+)", sp.location)
        if m:
            typo_lines.setdefault(int(m.group(1)), []).append(f"Typo '{sp.word}' → '{sp.suggestion}'")

    grammar_lines = {}
    for gi in writing_report.grammar_issues:
        m = re.search(r"Line\s+(\d+)", gi.location)
        if m:
            grammar_lines.setdefault(int(m.group(1)), []).append(f"{gi.issue_type}: {gi.suggestion}")

    bad_chrono_contexts = {
        e.title_or_context.lower()
        for e in chronology_report.entries
        if e.is_ordered_correctly is False
    }
    non_std_raw = {ns.split("->")[0].strip().strip("'").lower() for ns in non_standard_headings}

    annotated: List[dict] = []
    for idx, line in enumerate(doc.lines, start=1):
        level = "neutral"
        notes: List[str] = []

        if idx in typo_lines:
            level = "critical"
            notes.extend(typo_lines[idx])

        if idx in grammar_lines:
            if level == "neutral":
                level = "warning"
            notes.extend(grammar_lines[idx])

        clean_b = BULLET_PREFIX_RE.sub("", line).strip()
        if clean_b in bullet_by_text:
            be = bullet_by_text[clean_b]
            if be.status == "strong" and level == "neutral":
                level = "good"
                notes.append(f"Strong bullet (action verb '{be.leading_word}' + metrics: {', '.join(be.metrics_found)})")
            elif be.status in ("weak_verb", "needs_both"):
                if level != "critical":
                    level = "warning"
                notes.append(be.suggestion)
            elif be.status == "needs_metrics":
                if level == "neutral":
                    level = "improvement"
                notes.append(be.suggestion)

        if line.strip().lower() in non_std_raw:
            level = "warning"
            notes.append("Non-standard creative heading — replace with conventional ATS heading.")

        if any(ctx and ctx in line.lower() for ctx in bad_chrono_contexts):
            level = "critical"
            notes.append("Out of reverse-chronological order.")

        annotated.append(
            {
                "line_number": idx,
                "text": line,
                "level": level,
                "notes": notes,
            }
        )
    return annotated


def analyze_resume(
    doc: ParsedDocument,
    job_description: Optional[str] = None,
) -> ATSAnalysisReport:
    """Run full ATS audit across all structural, content, chronology, keyword, and writing dimensions."""
    sections, detected_canonical, non_standard_headings = extract_sections(doc)
    contact = extract_contact_info(doc)

    # 1. Structure & Format checks
    struct_checklist, struct_issues, struct_meta = evaluate_structure(
        doc, has_hf_contact=contact.in_header_or_footer
    )
    chronology_report, chrono_checklist, chrono_issues = evaluate_chronology(sections)
    # Place Reverse Chronological Format at the top of Structure & Format (matching checklist)
    structure_items = [chrono_checklist] + struct_checklist

    # 2. Content & Keywords checks
    content_checklist, content_issues, bullets = evaluate_content(
        doc, sections, detected_canonical, non_standard_headings, contact
    )
    keyword_report, kw_checklist, kw_issues = evaluate_keywords(
        doc, sections, job_description=job_description
    )
    # Order Content & Keywords to match checklist flow
    content_items = kw_checklist[:2] + [
        next((c for c in content_checklist if c.id == "content-summary"), None),
        next((c for c in content_checklist if c.id == "content-headings"), None),
        next((c for c in content_checklist if c.id == "content-action-metrics"), None),
        kw_checklist[2],  # tools, platforms, certifications
    ]
    content_items = [c for c in content_items if c is not None]

    # 3. Final Checks
    writing_report, writing_checklist, writing_issues = evaluate_writing(doc, sections)
    stuffing_checklist = kw_checklist[3]
    filename_checklist, filename_issues = evaluate_filename(doc.filename)
    final_items = [writing_checklist, stuffing_checklist, filename_checklist]

    # Category Scores
    struct_score = _avg_score(structure_items)
    if doc.is_scanned_pdf:
        struct_score = min(struct_score, 15)

    exclude_content = set()
    if not keyword_report.has_job_description:
        exclude_content.add("content-jd-tailored")
    content_score = _avg_score(content_items, exclude_ids=exclude_content)
    final_score = _avg_score(final_items)
    if keyword_report.hidden_text_detected:
        final_score = min(final_score, 40)

    overall = round(struct_score * 0.35 + content_score * 0.45 + final_score * 0.20)
    if doc.is_scanned_pdf:
        overall = min(overall, 18)
    elif len(doc.raw_text.split()) < 40:
        overall = min(overall, 30)

    # Prioritize issues: critical -> warning -> improvement
    sev_rank = {"critical": 0, "warning": 1, "improvement": 2}
    all_issues: List[IssueHighlight] = (
        struct_issues + chrono_issues + content_issues + kw_issues + writing_issues + filename_issues
    )
    all_issues.sort(key=lambda it: sev_rank.get(it.severity, 3))

    critical_count = sum(1 for it in all_issues if it.severity == "critical")
    if critical_count >= 3 and not doc.is_scanned_pdf:
        overall = min(overall, 49)

    if overall >= 85:
        verdict = "ATS-Ready"
        verdict_summary = "Strong ATS compatibility and well-structured content. Address any remaining minor improvements below to maximize interview callbacks."
    elif overall >= 68:
        verdict = "Needs Targeted Fixes"
        verdict_summary = "Your resume is mostly parseable, but specific structural, keyword, or impact improvements will significantly boost ATS ranking."
    elif overall >= 45:
        verdict = "High ATS Risk"
        verdict_summary = "Several formatting or content issues may cause ATS parsers to misread sections or under-rank your profile."
    else:
        verdict = "Critical Parsing Failures"
        verdict_summary = "Severe ATS compatibility blockers detected (e.g., scanned/image PDF, missing core sections, or heavy layout issues) that prevent reliable parsing."

    highlighted_lines = _build_highlighted_lines(
        doc, bullets, writing_report, non_standard_headings, chronology_report
    )

    layout_type = (
        "multi-column"
        if doc.multi_column_pages
        else ("single-column" if doc.runs or doc.raw_text else "unknown")
    )

    telemetry = DocumentTelemetry(
        filename=doc.filename,
        file_type=doc.file_type,
        file_size_kb=round(doc.file_size_bytes / 1024.0, 1),
        page_count=doc.page_count,
        word_count=len(doc.raw_text.split()),
        layout_type=layout_type,
        column_count=2 if doc.multi_column_pages else 1,
        fonts_used=struct_meta["fonts_used"],
        body_font_size_pt=struct_meta["body_font_size_pt"],
        heading_font_size_pt=struct_meta["heading_font_size_pt"],
        tables_count=doc.tables_count,
        images_count=doc.images_count,
        text_boxes_count=doc.text_boxes_count,
        decorative_elements_count=doc.decorative_elements_count,
        colors_detected=doc.colors_detected,
        has_non_standard_colors=struct_meta["has_non_standard_colors"],
        is_scanned_image_pdf=doc.is_scanned_pdf,
        sections_detected=detected_canonical,
        non_standard_headings=non_standard_headings,
        contact_info=contact,
        ats_extracted_text=doc.raw_text,
        highlighted_lines=highlighted_lines,
    )

    return ATSAnalysisReport(
        overall_score=overall,
        verdict=verdict,
        verdict_summary=verdict_summary,
        category_scores=CategoryScores(
            structure_format=struct_score,
            content_keywords=content_score,
            final_checks=final_score,
        ),
        checklist=structure_items + content_items + final_items,
        issues=all_issues,
        bullet_analysis=bullets,
        chronology=chronology_report,
        keywords=keyword_report,
        writing=writing_report,
        telemetry=telemetry,
    )
