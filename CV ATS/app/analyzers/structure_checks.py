"""Structure & Format ATS checks (columns, fonts, sizes, tables, graphics, colors, headers)."""

from collections import Counter
from typing import Dict, List, Optional, Tuple

from app.models import ChecklistItem, FontUsage, IssueHighlight
from app.parsers.base import ParsedDocument
from .vocab import STANDARD_ATS_FONTS_SAFE, STANDARD_ATS_FONTS_STRICT


def _compute_font_stats(doc: ParsedDocument) -> Tuple[List[FontUsage], Optional[float], Optional[float]]:
    """Compute weighted font usage by character count plus body vs heading font sizes."""
    body_runs = [r for r in doc.runs if r.text.strip() and not r.in_header_footer]
    if not body_runs:
        body_runs = [r for r in doc.runs if r.text.strip()]

    font_chars: Counter[str] = Counter()
    font_sizes_map: Dict[str, List[float]] = {}
    size_chars: Counter[float] = Counter()

    for r in body_runs:
        chars = len(r.text.strip())
        fname = (r.font_name or "Unknown").strip()
        font_chars[fname] += chars
        if r.font_size_pt is not None and 5.0 <= r.font_size_pt <= 48.0:
            rounded = round(r.font_size_pt, 1)
            font_sizes_map.setdefault(fname, []).append(rounded)
            size_chars[rounded] += chars

    total_chars = sum(font_chars.values()) or 1
    fonts_used: List[FontUsage] = []
    for fname, count in font_chars.most_common():
        pct = round((count / total_chars) * 100.0, 1)
        is_std = fname.lower() in STANDARD_ATS_FONTS_SAFE or fname == "Plain Text"
        unique_sizes = sorted(set(font_sizes_map.get(fname, [])))
        fonts_used.append(
            FontUsage(
                name=fname,
                percentage=pct,
                is_standard=is_std,
                sizes_pt=unique_sizes[:10],
            )
        )

    body_size: Optional[float] = None
    heading_size: Optional[float] = None
    if size_chars:
        # Most frequent size by character volume is the body size
        body_size = size_chars.most_common(1)[0][0]
        # Heading size: larger sizes (>= body_size + 1.5pt) that aren't just a giant name banner (> 26pt)
        heading_candidates = [
            (sz, cnt)
            for sz, cnt in size_chars.items()
            if (body_size + 1.2) <= sz <= 22.0
        ]
        if heading_candidates:
            # Prefer sizes in 13-17pt or most common larger size
            heading_candidates.sort(key=lambda item: (-item[1], -item[0]))
            heading_size = heading_candidates[0][0]
        else:
            # Fallback: bold runs or max reasonable size <= 20pt
            larger = [sz for sz in size_chars if sz > body_size and sz <= 20.0]
            heading_size = max(larger) if larger else body_size

    return fonts_used, body_size, heading_size


def evaluate_structure(
    doc: ParsedDocument,
    has_hf_contact: bool,
) -> Tuple[List[ChecklistItem], List[IssueHighlight], Dict]:
    """Run all Structure & Format checks and return checklist items, highlights, and telemetry metadata."""
    checklist: List[ChecklistItem] = []
    issues: List[IssueHighlight] = []

    fonts_used, body_size, heading_size = _compute_font_stats(doc)

    # 0. Scanned / Image-Only PDF Check (Critical blocker)
    if doc.is_scanned_pdf:
        issues.append(
            IssueHighlight(
                id="struct-scanned-pdf",
                severity="critical",
                category="structure",
                title="Scanned / Image-Only PDF Detected",
                location="Entire Document",
                detail=(
                    f"Extracted only {len(doc.raw_text.strip())} text characters across "
                    f"{doc.page_count} page(s) while detecting {doc.images_count} embedded image(s). "
                    "Most ATS parsers cannot read text baked inside images."
                ),
                suggestion="Export directly to PDF or .docx from Word, Google Docs, or LaTeX so text is selectable—never upload a scanned image or flattened Canva/Photoshop export.",
            )
        )

    # 1. Single-Column Layout
    is_single_col = len(doc.multi_column_pages) == 0
    if is_single_col:
        checklist.append(
            ChecklistItem(
                id="struct-single-column",
                category="structure",
                title="Single-column layout",
                status="pass",
                score=100,
                summary="Single-column reading flow verified across all pages.",
            )
        )
    else:
        pages_str = ", ".join(str(p) for p in doc.multi_column_pages)
        checklist.append(
            ChecklistItem(
                id="struct-single-column",
                category="structure",
                title="Single-column layout",
                status="fail",
                score=25,
                summary=f"Multi-column layout detected on page(s) {pages_str}; linear ATS parsers often merge side-by-side columns out of order.",
                recommendation="Convert to a strict single-column top-to-bottom layout with full-width sections.",
                evidence=doc.column_evidence[:4],
            )
        )
        issues.append(
            IssueHighlight(
                id="issue-multi-column",
                severity="critical",
                category="structure",
                title="Multi-Column Layout Risks Reading-Order Scrambling",
                location=f"Page(s) {pages_str}",
                detail="Side-by-side text columns were detected. Legacy and mid-tier ATS parsers read left-to-right across column gutters, garbling job titles, skills, and dates.",
                suggestion="Refactor into a clean single-column layout where every section spans the full content width.",
                snippet=doc.column_evidence[0] if doc.column_evidence else None,
            )
        )

    # 2. Standard Fonts
    if doc.file_type == "txt":
        checklist.append(
            ChecklistItem(
                id="struct-fonts",
                category="structure",
                title="Standard ATS-safe fonts (Arial, Calibri, Times New Roman)",
                status="info",
                score=100,
                summary="Plain-text resume carries no custom font metadata (100% parseable).",
            )
        )
    else:
        non_std_fonts = [f for f in fonts_used if not f.is_standard and f.percentage >= 5.0]
        strict_pct = sum(f.percentage for f in fonts_used if f.name.lower() in STANDARD_ATS_FONTS_STRICT)
        safe_pct = sum(f.percentage for f in fonts_used if f.is_standard)
        font_summary = ", ".join(f"{f.name} ({f.percentage}%)" for f in fonts_used[:4]) or "Unknown"

        if not non_std_fonts and strict_pct >= 80.0:
            checklist.append(
                ChecklistItem(
                    id="struct-fonts",
                    category="structure",
                    title="Standard ATS-safe fonts (Arial, Calibri, Times New Roman)",
                    status="pass",
                    score=100,
                    summary=f"Uses classic ATS-safe typography: {font_summary}.",
                )
            )
        elif not non_std_fonts and safe_pct >= 80.0:
            checklist.append(
                ChecklistItem(
                    id="struct-fonts",
                    category="structure",
                    title="Standard ATS-safe fonts (Arial, Calibri, Times New Roman)",
                    status="pass",
                    score=92,
                    summary=f"Uses clean modern sans-serif typography ({font_summary}), though Arial, Calibri, or Times New Roman offer maximum legacy compatibility.",
                )
            )
        else:
            bad_names = ", ".join(f"{f.name} ({f.percentage}%)" for f in non_std_fonts) or font_summary
            checklist.append(
                ChecklistItem(
                    id="struct-fonts",
                    category="structure",
                    title="Standard ATS-safe fonts (Arial, Calibri, Times New Roman)",
                    status="fail" if safe_pct < 60.0 else "warn",
                    score=45 if safe_pct < 60.0 else 72,
                    summary=f"Non-standard or custom font(s) detected: {bad_names}.",
                    recommendation="Switch to Arial, Calibri, Times New Roman, Georgia, or Helvetica to prevent font-encoding / character-mapping glitches.",
                )
            )
            issues.append(
                IssueHighlight(
                    id="issue-nonstandard-font",
                    severity="warning",
                    category="structure",
                    title="Non-Standard Font Detected",
                    location="Typography",
                    detail=f"Detected font usage: {font_summary}. Custom or decorative fonts can contain broken Unicode CMap tables in PDFs, causing ATS to extract garbled characters.",
                    suggestion="Standardize the entire resume on Calibri, Arial, or Times New Roman.",
                )
            )

    # 3. Font Sizes (11-12 pt body, 14-16 pt headings)
    if doc.file_type == "txt" or body_size is None:
        checklist.append(
            ChecklistItem(
                id="struct-font-size",
                category="structure",
                title="Font size: 11–12 pt (body), 14–16 pt (headings)",
                status="info",
                score=100,
                summary="Font size metadata is not applicable to plain-text files.",
            )
        )
    else:
        body_ideal = 10.5 <= body_size <= 12.2
        body_ok = 9.8 <= body_size <= 12.8
        head_ideal = heading_size is not None and 13.5 <= heading_size <= 16.5 and heading_size > body_size
        head_ok = heading_size is not None and 12.0 <= heading_size <= 18.0 and heading_size >= body_size

        if body_ideal and head_ideal:
            checklist.append(
                ChecklistItem(
                    id="struct-font-size",
                    category="structure",
                    title="Font size: 11–12 pt (body), 14–16 pt (headings)",
                    status="pass",
                    score=100,
                    summary=f"Optimal hierarchy: ~{body_size} pt body text and ~{heading_size} pt section headings.",
                )
            )
        elif body_ok and head_ok:
            checklist.append(
                ChecklistItem(
                    id="struct-font-size",
                    category="structure",
                    title="Font size: 11–12 pt (body), 14–16 pt (headings)",
                    status="warn",
                    score=80,
                    summary=f"Readable sizing (~{body_size} pt body, ~{heading_size} pt headings), slightly outside the ideal 11–12 pt body / 14–16 pt heading target.",
                    recommendation="Aim for 11–12 pt body copy and 14–16 pt section headings for optimal readability.",
                )
            )
        else:
            checklist.append(
                ChecklistItem(
                    id="struct-font-size",
                    category="structure",
                    title="Font size: 11–12 pt (body), 14–16 pt (headings)",
                    status="fail",
                    score=50,
                    summary=f"Suboptimal font sizing detected (~{body_size} pt body, ~{heading_size} pt headings).",
                    recommendation="Set body text to 11–12 pt and section headings to 14–16 pt. Avoid shrinking text below 10 pt to cram content.",
                )
            )
            issues.append(
                IssueHighlight(
                    id="issue-font-size",
                    severity="warning",
                    category="structure",
                    title="Font Size Outside Recommended ATS Range",
                    location="Typography",
                    detail=f"Primary body text is ~{body_size} pt and headings are ~{heading_size} pt (target: 11–12 pt body, 14–16 pt headings).",
                    suggestion="Adjust body font size to 11–12 pt and section headings to 14–16 pt.",
                )
            )

    # 4. No tables, graphics, text boxes, or images
    total_structural_hazards = doc.tables_count + doc.images_count + doc.text_boxes_count
    if total_structural_hazards == 0:
        checklist.append(
            ChecklistItem(
                id="struct-no-tables-graphics",
                category="structure",
                title="No tables, graphics, text boxes, or images",
                status="pass",
                score=100,
                summary="Zero tables, text boxes, or embedded images detected.",
            )
        )
    else:
        parts = []
        evidence = []
        if doc.tables_count:
            parts.append(f"{doc.tables_count} table(s)/grid box(es)")
            evidence.extend(f"Table content: {s}" for s in doc.table_snippets[:2])
        if doc.text_boxes_count:
            parts.append(f"{doc.text_boxes_count} text box(es)")
            evidence.extend(f"Text box content: {s}" for s in doc.textbox_snippets[:2])
        if doc.images_count:
            parts.append(f"{doc.images_count} embedded image(s)/icon(s)")

        severity_score = 20 if (doc.is_scanned_pdf or doc.text_boxes_count > 0 or doc.tables_count >= 2) else 45
        checklist.append(
            ChecklistItem(
                id="struct-no-tables-graphics",
                category="structure",
                title="No tables, graphics, text boxes, or images",
                status="fail",
                score=severity_score,
                summary=f"Detected {', '.join(parts)}. ATS parsers frequently skip text boxes/images or scramble table cells.",
                recommendation="Remove all tables, layout grids, headshots, icons, skill bars, and text boxes; use plain paragraphs and bullet lists instead.",
                evidence=evidence,
            )
        )
        if doc.tables_count:
            issues.append(
                IssueHighlight(
                    id="issue-tables",
                    severity="critical",
                    category="structure",
                    title="Tables / Grid Layout Detected",
                    location=f"{doc.tables_count} table(s) in {doc.file_type.upper()}",
                    detail="ATS engines often flatten table cells inconsistently or drop nested table text altogether.",
                    suggestion="Replace layout tables with standard single-column paragraphs and tab stops.",
                    snippet=doc.table_snippets[0] if doc.table_snippets else None,
                )
            )
        if doc.text_boxes_count:
            issues.append(
                IssueHighlight(
                    id="issue-textboxes",
                    severity="critical",
                    category="structure",
                    title="Floating Text Boxes Detected",
                    location=f"{doc.text_boxes_count} text box(es)",
                    detail="Many ATS parsers completely ignore OOXML <w:txbxContent> text boxes, causing entire sections or contact info to vanish.",
                    suggestion="Move all text out of text boxes into the main document body.",
                    snippet=doc.textbox_snippets[0] if doc.textbox_snippets else None,
                )
            )
        if doc.images_count and not doc.is_scanned_pdf:
            issues.append(
                IssueHighlight(
                    id="issue-images",
                    severity="warning",
                    category="structure",
                    title="Embedded Images / Icons / Graphics Detected",
                    location=f"{doc.images_count} image(s)",
                    detail="ATS parsers cannot read text inside images, logos, rating bars, or contact icons (phone/email icons can also inject garbage glyphs).",
                    suggestion="Remove photos, logos, charts, and graphic icons; use plain text labels like 'Email:' and 'LinkedIn:'.",
                )
            )

    # 5. No colors or creative design elements
    colors_count = len(doc.colors_detected)
    if colors_count == 0 and doc.decorative_elements_count == 0:
        checklist.append(
            ChecklistItem(
                id="struct-no-colors",
                category="structure",
                title="No colors or creative design elements",
                status="pass",
                score=100,
                summary="Clean monochrome/neutral styling with zero colored fills or creative banners.",
            )
        )
    elif colors_count <= 2 and doc.decorative_elements_count == 0:
        checklist.append(
            ChecklistItem(
                id="struct-no-colors",
                category="structure",
                title="No colors or creative design elements",
                status="warn",
                score=78,
                summary=f"Minimal accent color(s) detected ({', '.join(doc.colors_detected[:4])}), no heavy shaded banners.",
                recommendation="For strict ATS compliance, use pure black (#000000) or dark charcoal text throughout.",
            )
        )
        issues.append(
            IssueHighlight(
                id="issue-accent-colors",
                severity="improvement",
                category="structure",
                title="Accent Colors Used in Text",
                location="Styling",
                detail=f"Detected non-neutral text color(s): {', '.join(doc.colors_detected[:5])}.",
                suggestion="Consider switching headings and links to standard black text for strictest ATS & print consistency.",
            )
        )
    else:
        checklist.append(
            ChecklistItem(
                id="struct-no-colors",
                category="structure",
                title="No colors or creative design elements",
                status="fail",
                score=45,
                summary=f"Detected {colors_count} color(s) ({', '.join(doc.colors_detected[:5])}) and {doc.decorative_elements_count} shaded/colored design shape(s).",
                recommendation="Strip colored sidebars, shaded boxes, and multi-color styling; keep a plain black-on-white layout.",
            )
        )
        issues.append(
            IssueHighlight(
                id="issue-creative-design",
                severity="warning",
                category="structure",
                title="Colors & Decorative Design Elements Detected",
                location="Document Styling",
                detail=f"Found {doc.decorative_elements_count} colored/shaded fill(s) and colors {', '.join(doc.colors_detected[:5])}.",
                suggestion="Remove colored banners, sidebars, and background shading so the resume stays strictly ATS-safe.",
            )
        )

    # 6. Contact Info Not Trapped in Header/Footer
    if has_hf_contact:
        checklist.append(
            ChecklistItem(
                id="struct-header-footer",
                category="structure",
                title="Contact details placed in main body (not header/footer)",
                status="fail",
                score=35,
                summary="Email, phone, or LinkedIn link was found inside a document header/footer margin.",
                recommendation="Move your name and contact details into the main document body at the top of Page 1—many ATS parsers skip header/footer regions.",
            )
        )
        issues.append(
            IssueHighlight(
                id="issue-header-footer-contact",
                severity="critical",
                category="structure",
                title="Contact Information Hidden in Header/Footer",
                location="Page Header / Footer",
                detail="Key contact details (email, phone, or URL) reside in the header/footer region, which several ATS systems ignore completely.",
                suggestion="Place your name, phone, email, city, and LinkedIn directly in the top body paragraphs of Page 1.",
                snippet=doc.header_footer_text[:140] if doc.header_footer_text else None,
            )
        )
    else:
        checklist.append(
            ChecklistItem(
                id="struct-header-footer",
                category="structure",
                title="Contact details placed in main body (not header/footer)",
                status="pass",
                score=100,
                summary="Contact details are in the main parseable body rather than trapped in headers/footers.",
            )
        )

    # Page count advisory
    if doc.page_count > 2:
        issues.append(
            IssueHighlight(
                id="issue-page-count",
                severity="improvement",
                category="structure",
                title=f"Resume Spans {doc.page_count} Pages",
                location="Page Length",
                detail=f"Detected {doc.page_count} pages ({len(doc.raw_text.split())} words). Most recruiters and ATS workflows favor concise 1–2 page resumes.",
                suggestion="Trim older or redundant bullets to tighten the resume to 1 page (early career) or 2 pages (senior/executive).",
            )
        )

    meta = {
        "fonts_used": fonts_used,
        "body_font_size_pt": body_size,
        "heading_font_size_pt": heading_size,
        "has_non_standard_colors": colors_count > 0 or doc.decorative_elements_count > 0,
    }
    return checklist, issues, meta
