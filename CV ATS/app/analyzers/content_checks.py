"""Content & Section structure analysis: headings, contact info, summary, action verbs, and quantifiable metrics."""

import re
from typing import Dict, List, Optional, Tuple

from app.models import (
    BulletEvaluation,
    ChecklistItem,
    ContactInfo,
    IssueHighlight,
)
from app.parsers.base import ParsedDocument
from .vocab import (
    CANONICAL_HEADING_ALIASES,
    NON_STANDARD_CREATIVE_HEADINGS,
    STRONG_ACTION_VERBS,
    WEAK_BULLET_PHRASES,
)


EMAIL_RE = re.compile(r"\b[A-Za-z0-9._%+\-]+@[A-Za-z0-9.\-]+\.[A-Za-z]{2,}\b")
PHONE_RE = re.compile(r"(?:\+?\d{1,3}[\s.\-]?)?(?:\(?\d{2,4}\)?[\s.\-]?){2,3}\d{3,4}\b")
LINKEDIN_RE = re.compile(r"(?:https?://)?(?:www\.)?linkedin\.com/in/[A-Za-z0-9_\-%]+/?", re.IGNORECASE)
GITHUB_OR_PORTFOLIO_RE = re.compile(
    r"(?:https?://)?(?:www\.)?(?:github\.com|gitlab\.com|bitbucket\.org)/[A-Za-z0-9_\-]+/?",
    re.IGNORECASE,
)
LOCATION_RE = re.compile(
    r"\b([A-Z][a-zA-Z.\s]{1,24},\s*(?:[A-Z]{2}|[A-Z][a-zA-Z\s]{2,20}))\b"
)

BULLET_PREFIX_RE = re.compile(r"^\s*(?:[•▪◦●‣➤➢▸\-–—*]|\d+[.)])\s+")
# Metrics: percentages, currency, multipliers, counts+units, SLA numbers (excluding bare 4-digit years)
METRIC_PATTERNS = [
    re.compile(r"\b\d+(?:\.\d+)?\s*%"),  # 35%, 99.9%
    re.compile(r"[$€£₹]\s*\d+(?:[.,]\d+)?\s*[kKmMbBlL]?\+?"),  # $1.5M, $40k
    re.compile(r"\b\d+(?:\.\d+)?\s*[xX]\b"),  # 3x, 10x
    re.compile(r"\b\d+(?:,\d{3})*(?:\.\d+)?\s*[kKmMbB]\+?"),  # 50k+, 2M
    re.compile(r"\b\d+(?:,\d{3})*\+"),  # 100+, 1,000+
    re.compile(
        r"\b\d+(?:\.\d+)?\s*(?:ms|sec|secs|seconds|minutes|mins|hours|hrs|days|weeks|months|"
        r"users|customers|clients|engineers|developers|members|people|teams|projects|"
        r"requests|req/s|rps|qps|endpoints|apis|services|microservices|pipelines|"
        r"tables|records|rows|gb|tb|mb|countries|regions|stores|accounts|tickets|leads)\b",
        re.IGNORECASE,
    ),
    re.compile(
        r"\b(?:team of|group of|cohort of|portfolio of|from|by|to|over|under|within)\s+\d+(?:\.\d+)?\b",
        re.IGNORECASE,
    ),
    re.compile(r"\btop\s+\d+(?:\.\d+)?%?\b", re.IGNORECASE),
]
YEAR_ONLY_TOKEN_RE = re.compile(r"^(?:19|20)\d{2}$")


def _clean_heading_candidate(line: str) -> str:
    cleaned = re.sub(r"^[\s•▪◦\-–—*|]+", "", line)
    cleaned = re.sub(r"[\s:|—\-]+$", "", cleaned)
    cleaned = re.sub(r"\s+", " ", cleaned).strip().lower()
    return cleaned


def extract_sections(doc: ParsedDocument) -> Tuple[Dict[str, List[str]], List[str], List[str]]:
    """Segment document lines into canonical sections and detect non-standard headings."""
    sections: Dict[str, List[str]] = {"Header": []}
    current_section = "Header"
    detected_canonical: List[str] = []
    non_standard_headings: List[str] = []

    for line in doc.lines:
        stripped = line.strip()
        if not stripped:
            continue

        # A heading shouldn't be a bullet or a long sentence
        is_bullet = bool(BULLET_PREFIX_RE.match(stripped))
        word_count = len(stripped.split())
        if not is_bullet and word_count <= 6 and not stripped.endswith("."):
            candidate = _clean_heading_candidate(stripped)
            if candidate in CANONICAL_HEADING_ALIASES:
                canon = CANONICAL_HEADING_ALIASES[candidate]
                current_section = canon
                sections.setdefault(canon, [])
                if canon not in detected_canonical:
                    detected_canonical.append(canon)
                continue
            if candidate in NON_STANDARD_CREATIVE_HEADINGS:
                suggested = NON_STANDARD_CREATIVE_HEADINGS[candidate]
                non_standard_headings.append(f"'{stripped}' -> use '{suggested}'")
                current_section = suggested
                sections.setdefault(suggested, [])
                if suggested not in detected_canonical:
                    detected_canonical.append(suggested)
                continue

        sections.setdefault(current_section, []).append(stripped)

    return sections, detected_canonical, non_standard_headings


def extract_contact_info(doc: ParsedDocument) -> ContactInfo:
    """Extract contact details and detect if any exist only inside headers/footers."""
    body_text = "\n".join(
        r.text for r in doc.runs if not r.in_header_footer
    ) if doc.runs else doc.raw_text
    if not body_text.strip():
        body_text = doc.raw_text

    full_text = f"{body_text}\n{doc.header_footer_text}".strip()

    def _find_first(pattern: re.Pattern, txt: str) -> Optional[str]:
        m = pattern.search(txt)
        return m.group(0).strip() if m else None

    email_body = _find_first(EMAIL_RE, body_text)
    phone_body = _find_first(PHONE_RE, body_text)
    li_body = _find_first(LINKEDIN_RE, body_text)

    email_hf = _find_first(EMAIL_RE, doc.header_footer_text) if doc.header_footer_text else None
    phone_hf = _find_first(PHONE_RE, doc.header_footer_text) if doc.header_footer_text else None
    li_hf = _find_first(LINKEDIN_RE, doc.header_footer_text) if doc.header_footer_text else None

    # Flag header/footer contact if a key contact field is ONLY in header/footer (or DOCX header explicitly contains contact)
    in_hf = bool(
        (email_hf and not email_body)
        or (phone_hf and not phone_body)
        or (li_hf and not li_body)
        or (doc.file_type == "docx" and (email_hf or phone_hf or li_hf))
    )

    email = email_body or email_hf
    phone = phone_body or phone_hf
    linkedin = li_body or li_hf
    github = _find_first(GITHUB_OR_PORTFOLIO_RE, full_text)

    # Location from top 8 lines of header
    top_text = "\n".join(doc.lines[:8])
    loc_match = LOCATION_RE.search(top_text)
    location = loc_match.group(1).strip() if loc_match else None

    return ContactInfo(
        email=email,
        phone=phone,
        linkedin=linkedin,
        github_or_portfolio=github,
        location=location,
        in_header_or_footer=in_hf,
    )


def _find_metrics(text: str) -> List[str]:
    found: List[str] = []
    for pat in METRIC_PATTERNS:
        for m in pat.finditer(text):
            val = m.group(0).strip()
            if YEAR_ONLY_TOKEN_RE.fullmatch(val):
                continue
            if val not in found:
                found.append(val)
    return found


def _evaluate_bullets(sections: Dict[str, List[str]]) -> List[BulletEvaluation]:
    """Evaluate every bullet in Work Experience & Projects for action verbs and metrics."""
    evals: List[BulletEvaluation] = []
    target_secs = [s for s in ("Work Experience", "Projects", "Volunteer Experience") if s in sections]
    if not target_secs:
        # Fallback: evaluate explicit bullet lines anywhere
        target_secs = list(sections.keys())

    for sec in target_secs:
        for line in sections.get(sec, []):
            has_glyph = bool(BULLET_PREFIX_RE.match(line))
            clean = BULLET_PREFIX_RE.sub("", line).strip()
            if not clean:
                continue
            words = clean.split()
            # Skip short header/role/date lines if they didn't start with a bullet glyph
            if not has_glyph:
                if len(words) < 7:
                    continue
                if re.search(r"(?:19|20)\d{2}\s*[-–—]", clean):
                    continue

            lower = clean.lower()
            weak_match = next((p for p in WEAK_BULLET_PHRASES if lower.startswith(p)), None)
            first_word_raw = re.sub(r"^[^A-Za-z]+", "", words[0]) if words else ""
            first_word = first_word_raw.lower().rstrip(".,;:")
            has_action = first_word in STRONG_ACTION_VERBS and weak_match is None
            metrics = _find_metrics(clean)
            has_metric = len(metrics) > 0

            if has_action and has_metric:
                status = "strong"
                suggestion = "Strong bullet: opens with an action verb and includes quantifiable impact."
            elif has_action and not has_metric:
                status = "needs_metrics"
                suggestion = (
                    f"Good action verb ('{first_word_raw}'), but add measurable impact "
                    "(e.g., %, $, latency/time saved, user scale, or team size)."
                )
            elif not has_action and has_metric:
                status = "weak_verb"
                if weak_match:
                    suggestion = (
                        f"Replace passive opener '{weak_match}' with a direct action verb "
                        "(e.g., Engineered, Led, Automated, Delivered, Reduced)."
                    )
                else:
                    suggestion = (
                        f"Start directly with a strong action verb instead of '{first_word_raw or words[0]}' "
                        "(e.g., Built, Spearheaded, Optimized, Executed)."
                    )
            else:
                status = "needs_both"
                opener_note = (
                    f"Remove weak phrase '{weak_match}'"
                    if weak_match
                    else f"Replace '{first_word_raw or words[0]}'"
                )
                suggestion = (
                    f"{opener_note} with a strong action verb AND add quantifiable metrics "
                    "(%, $, time saved, or scale)."
                )

            evals.append(
                BulletEvaluation(
                    text=clean,
                    section=sec,
                    leading_word=first_word_raw or (words[0] if words else ""),
                    has_action_verb=has_action,
                    has_weak_phrase=weak_match is not None,
                    weak_phrase=weak_match,
                    has_metric=has_metric,
                    metrics_found=metrics,
                    status=status,
                    suggestion=suggestion,
                )
            )
    return evals


def evaluate_content(
    doc: ParsedDocument,
    sections: Dict[str, List[str]],
    detected_canonical: List[str],
    non_standard_headings: List[str],
    contact: ContactInfo,
) -> Tuple[List[ChecklistItem], List[IssueHighlight], List[BulletEvaluation]]:
    """Run Content checks: conventional headings, summary, action verbs & metrics, contact info."""
    checklist: List[ChecklistItem] = []
    issues: List[IssueHighlight] = []

    # 1. Clear, conventional headings
    essential = ["Work Experience", "Skills", "Education"]
    missing_essential = [s for s in essential if s not in detected_canonical]
    if not missing_essential and not non_standard_headings:
        checklist.append(
            ChecklistItem(
                id="content-headings",
                category="content",
                title="Clear, conventional headings (Work Experience, Skills, Education)",
                status="pass",
                score=100,
                summary=f"Detected standard ATS headings: {', '.join(detected_canonical)}.",
            )
        )
    elif non_standard_headings or len(missing_essential) == 1:
        notes = []
        if non_standard_headings:
            notes.append(f"Creative headings found: {', '.join(non_standard_headings)}")
        if missing_essential:
            notes.append(f"Missing standard section(s): {', '.join(missing_essential)}")
        checklist.append(
            ChecklistItem(
                id="content-headings",
                category="content",
                title="Clear, conventional headings (Work Experience, Skills, Education)",
                status="warn",
                score=70,
                summary="; ".join(notes) + ".",
                recommendation="Use plain conventional headings like 'Professional Summary', 'Work Experience', 'Skills', and 'Education'.",
            )
        )
        for ns in non_standard_headings:
            issues.append(
                IssueHighlight(
                    id=f"issue-heading-{len(issues)}",
                    severity="warning",
                    category="content",
                    title="Non-Standard Section Heading",
                    location="Section Headings",
                    detail=f"Detected creative heading {ns}. ATS section classifiers look for standard labels.",
                    suggestion="Rename to the conventional ATS heading so work history and skills map to the right database fields.",
                )
            )
        if missing_essential:
            issues.append(
                IssueHighlight(
                    id="issue-missing-sections",
                    severity="warning",
                    category="content",
                    title="Missing Standard Resume Section(s)",
                    location="Document Structure",
                    detail=f"Could not detect standard section heading(s): {', '.join(missing_essential)}.",
                    suggestion=f"Add clear standalone headings for {', '.join(missing_essential)}.",
                )
            )
    else:
        checklist.append(
            ChecklistItem(
                id="content-headings",
                category="content",
                title="Clear, conventional headings (Work Experience, Skills, Education)",
                status="fail",
                score=35,
                summary=f"Missing multiple core ATS sections: {', '.join(missing_essential)}.",
                recommendation="Add clear top-level headings for Work Experience, Skills, and Education.",
            )
        )
        issues.append(
            IssueHighlight(
                id="issue-missing-core-sections",
                severity="critical",
                category="content",
                title="Core Resume Sections Missing or Unrecognized",
                location="Document Structure",
                detail=f"Missing {', '.join(missing_essential)}.",
                suggestion="Include clearly labeled 'Work Experience', 'Skills', and 'Education' headings.",
            )
        )

    # 2. Professional Summary clearly written
    summary_lines = sections.get("Professional Summary", [])
    summary_text = " ".join(summary_lines).strip()
    summary_words = len(summary_text.split()) if summary_text else 0
    has_first_person_summary = bool(re.search(r"\b(I|me|my|mine|myself|we|our)\b", summary_text))

    if summary_lines and 18 <= summary_words <= 95 and not has_first_person_summary:
        checklist.append(
            ChecklistItem(
                id="content-summary",
                category="content",
                title="Professional summary clearly written with keywords",
                status="pass",
                score=100,
                summary=f"Clear, concise summary present ({summary_words} words, implied third-person).",
            )
        )
    elif summary_lines:
        reasons = []
        if summary_words < 18:
            reasons.append(f"very brief ({summary_words} words; aim for 30–75 words)")
        elif summary_words > 95:
            reasons.append(f"too long ({summary_words} words; tighten to 30–75 words)")
        if has_first_person_summary:
            reasons.append("contains first-person pronouns (I/my/we)")
        checklist.append(
            ChecklistItem(
                id="content-summary",
                category="content",
                title="Professional summary clearly written with keywords",
                status="warn",
                score=72,
                summary=f"Professional Summary found, but {'; '.join(reasons)}.",
                recommendation="Write a crisp 2–4 line summary (30–75 words) highlighting your target role, years of experience, core tools, and top quantified achievement without 'I' or 'my'.",
            )
        )
        issues.append(
            IssueHighlight(
                id="issue-summary-quality",
                severity="improvement",
                category="content",
                title="Professional Summary Needs Tightening",
                location="Professional Summary",
                detail=f"Summary has issues: {'; '.join(reasons)}.",
                suggestion="Keep summary between 30–75 words, keyword-focused, and free of first-person pronouns.",
                snippet=summary_text[:160],
            )
        )
    else:
        checklist.append(
            ChecklistItem(
                id="content-summary",
                category="content",
                title="Professional summary clearly written with keywords",
                status="fail",
                score=45,
                summary="No 'Professional Summary' (or Summary/Profile) section detected.",
                recommendation="Add a 2–4 line Professional Summary at the top containing your target job title, years of experience, and primary skills/keywords.",
            )
        )
        issues.append(
            IssueHighlight(
                id="issue-missing-summary",
                severity="warning",
                category="content",
                title="Missing Professional Summary Section",
                location="Top of Resume",
                detail="A concise Professional Summary helps both ATS keyword scoring and 6-second recruiter scans.",
                suggestion="Add a 'Professional Summary' heading right below your contact details with 2–4 impactful lines.",
            )
        )

    # 3. Work Experience written with action verbs and quantifiable results
    bullets = _evaluate_bullets(sections)
    if not bullets:
        checklist.append(
            ChecklistItem(
                id="content-action-metrics",
                category="content",
                title="Work experience written with action verbs and quantifiable results",
                status="fail",
                score=35,
                summary="No experience/project bullet points detected.",
                recommendation="Use concise bullet points starting with strong action verbs and measurable metrics (%, $, time saved, scale).",
            )
        )
    else:
        total = len(bullets)
        action_count = sum(1 for b in bullets if b.has_action_verb)
        metric_count = sum(1 for b in bullets if b.has_metric)
        weak_count = sum(1 for b in bullets if b.has_weak_phrase)

        action_pct = round((action_count / total) * 100)
        metric_pct = round((metric_count / total) * 100)

        if action_pct >= 80 and metric_pct >= 50 and weak_count == 0:
            checklist.append(
                ChecklistItem(
                    id="content-action-metrics",
                    category="content",
                    title="Work experience written with action verbs and quantifiable results",
                    status="pass",
                    score=100,
                    summary=f"{action_pct}% of {total} bullets start with strong action verbs and {metric_pct}% include quantifiable metrics.",
                )
            )
        elif action_pct >= 60 and metric_pct >= 30:
            checklist.append(
                ChecklistItem(
                    id="content-action-metrics",
                    category="content",
                    title="Work experience written with action verbs and quantifiable results",
                    status="warn",
                    score=74,
                    summary=f"{action_pct}% of {total} bullets use strong action verbs, while only {metric_pct}% include quantifiable results ({weak_count} weak phrase(s)).",
                    recommendation="Target 85%+ strong action-verb openers and add concrete numbers (%, $, latency, hours saved, user/team scale) to at least half of your bullets.",
                )
            )
        else:
            checklist.append(
                ChecklistItem(
                    id="content-action-metrics",
                    category="content",
                    title="Work experience written with action verbs and quantifiable results",
                    status="fail",
                    score=45,
                    summary=f"Only {action_pct}% of {total} bullets open with strong action verbs and only {metric_pct}% quantify results.",
                    recommendation="Rewrite passive bullets ('Responsible for...', 'Worked on...') using XYZ formula: Accomplished [X] as measured by [Y], by doing [Z].",
                )
            )

        # Highlight top weak bullets
        weak_or_unquantified = [b for b in bullets if b.status != "strong"]
        if weak_or_unquantified:
            weak_verbs_only = [b for b in bullets if b.has_weak_phrase or not b.has_action_verb]
            no_metrics_only = [b for b in bullets if not b.has_metric]
            if weak_verbs_only:
                issues.append(
                    IssueHighlight(
                        id="issue-weak-verbs",
                        severity="warning",
                        category="content",
                        title=f"{len(weak_verbs_only)} Bullet(s) Lack Strong Action Verbs",
                        location="Work Experience / Projects",
                        detail="Bullets beginning with passive phrases ('Responsible for', 'Worked on') or nouns weaken ownership and ATS skill context.",
                        suggestion="Start every bullet with a high-impact verb (Engineered, Architected, Automated, Led, Reduced, Scaled).",
                        snippet=weak_verbs_only[0].text[:150],
                    )
                )
            if no_metrics_only and metric_pct < 60:
                issues.append(
                    IssueHighlight(
                        id="issue-missing-metrics",
                        severity="improvement",
                        category="content",
                        title=f"{len(no_metrics_only)} of {total} Bullet(s) Lack Quantifiable Metrics",
                        location="Work Experience / Projects",
                        detail=f"Only {metric_pct}% of bullets contain numbers, percentages, dollar impact, or scale indicators.",
                        suggestion="Add concrete scope or outcome numbers (e.g., 'reduced load time by 38%', 'processed 50K+ daily events', 'saved 6 hrs/week').",
                        snippet=no_metrics_only[0].text[:150],
                    )
                )

    # Contact completeness check
    missing_contact = []
    if not contact.email:
        missing_contact.append("email")
    if not contact.phone:
        missing_contact.append("phone number")
    if missing_contact:
        issues.append(
            IssueHighlight(
                id="issue-missing-contact",
                severity="critical",
                category="content",
                title="Missing Essential Contact Information",
                location="Top Contact Block",
                detail=f"Could not detect {' and '.join(missing_contact)} in the resume.",
                suggestion="Include a plain-text email address and phone number at the top of Page 1 (not inside an image or text box).",
            )
        )

    return checklist, issues, bullets
