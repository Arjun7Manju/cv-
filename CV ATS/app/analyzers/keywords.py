"""Keywords, Job Description tailoring, Tools/Platforms/Certifications, and Keyword Stuffing checks."""

import re
from collections import Counter
from typing import Dict, List, Optional, Tuple

from app.models import ChecklistItem, IssueHighlight, KeywordReport
from app.parsers.base import ParsedDocument
from .vocab import (
    BUZZWORD_CLICHES,
    CERTIFICATIONS_PATTERNS,
    TOOLS_AND_SKILLS_SYNONYMS,
)


STOPWORDS = {
    "a", "an", "and", "are", "as", "at", "be", "by", "for", "from", "has", "have",
    "in", "is", "it", "its", "of", "on", "or", "that", "the", "to", "was", "were",
    "will", "with", "we", "you", "your", "our", "their", "they", "this", "these",
    "those", "who", "whom", "what", "which", "when", "where", "why", "how", "all",
    "any", "both", "each", "few", "more", "most", "other", "some", "such", "no",
    "nor", "not", "only", "own", "same", "so", "than", "too", "very", "can", "may",
    "must", "should", "would", "could", "about", "above", "after", "again", "against",
    "between", "into", "through", "during", "before", "under", "over", "while",
    "role", "team", "work", "working", "experience", "years", "year", "strong",
    "ability", "skills", "skill", "required", "preferred", "plus", "including",
    "etc", "using", "based", "well", "good", "great", "excellent", "responsibilities",
    "requirements", "qualifications", "company", "position", "candidate", "job",
    "description", "apply", "equal", "opportunity", "employer", "benefits", "salary",
    "looking", "seeking", "join", "build", "building", "help", "support", "ensure",
    "manage", "managing", "develop", "developing", "create", "creating", "drive",
    "across", "within", "multiple", "high", "new", "best", "full", "time", "remote",
    "hybrid", "degree", "bachelor", "master", "related", "field", "equivalent",
}


def _contains_term(text_lower: str, term: str) -> bool:
    """Strict token-boundary match handling symbols like C++, C#, CI/CD, Node.js, .NET."""
    escaped = re.escape(term.lower())
    pattern = rf"(?<![a-z0-9]){escaped}(?![a-z0-9])"
    return bool(re.search(pattern, text_lower))


def _count_term(text_lower: str, term: str) -> int:
    escaped = re.escape(term.lower())
    pattern = rf"(?<![a-z0-9]){escaped}(?![a-z0-9])"
    return len(re.findall(pattern, text_lower))


def _extract_canonical_skills(text_lower: str) -> Dict[str, int]:
    """Return {canonical_name: total_occurrences} for known tools/skills."""
    found: Dict[str, int] = {}
    for canonical, aliases in TOOLS_AND_SKILLS_SYNONYMS.items():
        cnt = sum(_count_term(text_lower, alias) for alias in aliases)
        if cnt > 0:
            found[canonical] = cnt
    return found


def _extract_certifications(text_lower: str) -> List[str]:
    certs: List[str] = []
    for cert_name, aliases in CERTIFICATIONS_PATTERNS:
        if any(_contains_term(text_lower, a) for a in aliases):
            certs.append(cert_name)
    # Also catch generic "Certified ..." mentions
    for m in re.finditer(r"\b([A-Z][A-Za-z0-9+\- ]{2,35}\s+Certified(?:\s+[A-Za-z0-9+\- ]{2,25})?)\b", text_lower, re.IGNORECASE):
        val = m.group(1).strip()
        if len(val.split()) <= 6 and val.title() not in certs:
            pass  # avoid lowercase noise; handled via raw_text below if needed
    return certs


def _extract_jd_title(jd_text: str) -> Optional[str]:
    """Extract target job title from the Job Description text."""
    lines = [ln.strip() for ln in jd_text.splitlines() if ln.strip()]
    if not lines:
        return None
    for ln in lines[:5]:
        m = re.match(r"^(?:job\s*title|title|role|position)\s*:\s*(.+)$", ln, re.IGNORECASE)
        if m:
            return m.group(1).strip()[:70]
    first = lines[0]
    if 2 <= len(first.split()) <= 8 and not first.endswith("."):
        return first[:70]
    return None


def _extract_jd_domain_terms(jd_lower: str, already_covered: set) -> List[str]:
    """Extract high-signal domain terms/bigrams from JD not already in canonical taxonomy."""
    tokens = re.findall(r"[a-z][a-z0-9+#.\-/]{1,28}", jd_lower)
    filtered = [t.strip(".,-/") for t in tokens if t.strip(".,-/") not in STOPWORDS and len(t.strip(".,-/")) >= 3]
    counts = Counter(filtered)
    # Bigrams
    bigrams = Counter(
        f"{filtered[i]} {filtered[i+1]}"
        for i in range(len(filtered) - 1)
    )
    extra: List[str] = []
    for bg, cnt in bigrams.most_common(12):
        if cnt >= 2 and bg not in already_covered:
            extra.append(bg)
    for tok, cnt in counts.most_common(20):
        if cnt >= 2 and tok not in already_covered and not any(tok in bg for bg in extra):
            extra.append(tok)
    return extra[:12]


def evaluate_keywords(
    doc: ParsedDocument,
    sections: Dict[str, List[str]],
    job_description: Optional[str] = None,
) -> Tuple[KeywordReport, List[ChecklistItem], List[IssueHighlight]]:
    """Analyze Content & Keywords, Tools/Platforms/Certifications, Tailoring, and Keyword Stuffing."""
    raw_lower = doc.raw_text.lower()
    resume_skills_counts = _extract_canonical_skills(raw_lower)
    detected_skills = sorted(resume_skills_counts.keys())
    detected_certs = _extract_certifications(raw_lower)

    # Also detect capitalized "Certified ..." in raw_text
    for m in re.finditer(r"\b([A-Z][A-Za-z0-9&+\-]{1,20}(?:\s+[A-Z][A-Za-z0-9&+\-]{1,20}){0,3}\s+Certified(?:\s+[A-Z][A-Za-z0-9&+\-]{1,20}){0,3})\b", doc.raw_text):
        val = m.group(1).strip()
        if val not in detected_certs and all(v.lower() not in c.lower() for c in detected_certs for v in [val]):
            detected_certs.append(val)

    # Buzzwords / clichés
    buzzwords = [b for b in BUZZWORD_CLICHES if _contains_term(raw_lower, b)]

    # Keyword stuffing check:
    # 1) Hidden white text runs
    hidden_detected = len(doc.hidden_white_text_runs) > 0
    stuffing_flags: List[str] = []
    if hidden_detected:
        sample = ", ".join(doc.hidden_white_text_runs[:4])
        stuffing_flags.append(f"Hidden white-on-white text detected ({len(doc.hidden_white_text_runs)} run(s): {sample[:80]}).")

    # 2) Unnatural repetition of a skill/tool (>= 7 times across resume, or >= 5 in Skills section)
    for skill, cnt in resume_skills_counts.items():
        if cnt >= 7:
            stuffing_flags.append(f"'{skill}' appears {cnt} times (risk of looking over-stuffed; aim for 2–4 natural mentions).")
    words_lower = re.findall(r"\b[a-z]{4,}\b", raw_lower)
    word_counts = Counter(w for w in words_lower if w not in STOPWORDS)
    total_words = max(1, len(words_lower))
    for w, cnt in word_counts.most_common(5):
        if cnt >= 10 and (cnt / total_words) > 0.045:
            stuffing_flags.append(f"Word '{w}' repeated {cnt} times ({round(cnt/total_words*100, 1)}% of resume words).")

    checklist: List[ChecklistItem] = []
    issues: List[IssueHighlight] = []

    # Job Description Tailoring & Job Title Check
    has_jd = bool(job_description and job_description.strip())
    jd_match_score: Optional[int] = None
    jd_title: Optional[str] = None
    jd_title_found: Optional[bool] = None
    matched_kw: List[str] = []
    missing_kw: List[str] = []

    if has_jd and job_description:
        jd_lower = job_description.lower()
        jd_title = _extract_jd_title(job_description)
        if jd_title:
            # Check exact title or core role words match in resume
            title_clean = re.sub(r"\([^)]*\)", "", jd_title).strip()
            title_words = [w for w in re.findall(r"[a-z0-9+#]+", title_clean.lower()) if w not in {"senior", "jr", "junior", "sr", "iii", "ii", "iv", "lead", "staff", "principal", "the", "and"}]
            jd_title_found = _contains_term(raw_lower, title_clean.lower()) or (
                len(title_words) >= 2 and all(_contains_term(raw_lower, tw) for tw in title_words)
            )

        jd_skills = _extract_canonical_skills(jd_lower)
        jd_certs = _extract_certifications(jd_lower)
        covered_aliases = {a for k in jd_skills for a in TOOLS_AND_SKILLS_SYNONYMS[k]}
        jd_extra = _extract_jd_domain_terms(jd_lower, covered_aliases)

        required_items = list(jd_skills.keys()) + jd_certs + jd_extra
        # Deduplicate preserving order
        seen_req = set()
        dedup_req = []
        for item in required_items:
            il = item.lower()
            if il not in seen_req:
                seen_req.add(il)
                dedup_req.append(item)

        for item in dedup_req:
            if item in resume_skills_counts or item in detected_certs or _contains_term(raw_lower, item.lower()):
                matched_kw.append(item)
            else:
                missing_kw.append(item)

        if dedup_req:
            jd_match_score = round((len(matched_kw) / len(dedup_req)) * 100)
        else:
            jd_match_score = 75

        # Checklist: Tailored to JD
        if jd_match_score >= 75:
            checklist.append(
                ChecklistItem(
                    id="content-jd-tailored",
                    category="content",
                    title="Resume tailored to the job description",
                    status="pass",
                    score=100,
                    summary=f"Strong keyword alignment: {jd_match_score}% match ({len(matched_kw)}/{len(dedup_req)} JD keywords matched).",
                )
            )
        elif jd_match_score >= 45:
            checklist.append(
                ChecklistItem(
                    id="content-jd-tailored",
                    category="content",
                    title="Resume tailored to the job description",
                    status="warn",
                    score=jd_match_score,
                    summary=f"Moderate alignment ({jd_match_score}% match): {len(missing_kw)} JD keyword(s) missing.",
                    recommendation=f"Incorporate missing relevant terms naturally into your Summary, Skills, and Experience: {', '.join(missing_kw[:8])}.",
                    evidence=[f"Missing: {', '.join(missing_kw[:10])}"],
                )
            )
            issues.append(
                IssueHighlight(
                    id="issue-jd-missing-keywords",
                    severity="warning",
                    category="content",
                    title=f"Missing {len(missing_kw)} Target Job Description Keyword(s)",
                    location="Summary / Skills / Experience",
                    detail=f"Matched {len(matched_kw)} of {len(dedup_req)} JD terms ({jd_match_score}%). Missing: {', '.join(missing_kw[:10])}.",
                    suggestion="Weave the genuine missing tools, skills, and domain terms into bullet points where you actually used them.",
                )
            )
        else:
            checklist.append(
                ChecklistItem(
                    id="content-jd-tailored",
                    category="content",
                    title="Resume tailored to the job description",
                    status="fail",
                    score=max(20, jd_match_score),
                    summary=f"Low JD alignment ({jd_match_score}% match); {len(missing_kw)} key requirements are absent.",
                    recommendation=f"Tailor your resume closely to this JD by adding truthful experience/skills matching: {', '.join(missing_kw[:8])}.",
                )
            )
            issues.append(
                IssueHighlight(
                    id="issue-jd-low-match",
                    severity="critical",
                    category="content",
                    title=f"Low Job Description Keyword Match ({jd_match_score}%)",
                    location="Entire Resume",
                    detail=f"Only {len(matched_kw)} of {len(dedup_req)} target keywords found. Missing: {', '.join(missing_kw[:12])}.",
                    suggestion="Mirror the exact terminology from the job posting across your Summary, Skills, and Work Experience.",
                )
            )

        # Checklist: Job Title & Keywords Included
        if jd_title:
            if jd_title_found:
                checklist.append(
                    ChecklistItem(
                        id="content-job-title",
                        category="content",
                        title="Target job title and relevant keywords included",
                        status="pass",
                        score=100,
                        summary=f"Target title '{jd_title}' (or its core role words) appears in the resume alongside {len(matched_kw)} matched keywords.",
                    )
                )
            else:
                checklist.append(
                    ChecklistItem(
                        id="content-job-title",
                        category="content",
                        title="Target job title and relevant keywords included",
                        status="fail",
                        score=45,
                        summary=f"Target job title '{jd_title}' was not found in your headline or summary.",
                        recommendation=f"Include '{jd_title}' in your Professional Summary or headline if it accurately reflects your target role.",
                    )
                )
                issues.append(
                    IssueHighlight(
                        id="issue-missing-job-title",
                        severity="warning",
                        category="content",
                        title="Target Job Title Not Found in Resume",
                        location="Headline / Professional Summary",
                        detail=f"The target role '{jd_title}' does not appear in your resume text.",
                        suggestion=f"Align your summary headline with '{jd_title}' (e.g. '{jd_title} with X+ years of experience...').",
                    )
                )
        else:
            checklist.append(
                ChecklistItem(
                    id="content-job-title",
                    category="content",
                    title="Target job title and relevant keywords included",
                    status="pass" if len(matched_kw) >= 4 else "warn",
                    score=90 if len(matched_kw) >= 4 else 65,
                    summary=f"Found {len(matched_kw)} relevant job description keywords.",
                )
            )
    else:
        # No JD pasted: evaluate general keyword richness & provide transparent guidance
        checklist.append(
            ChecklistItem(
                id="content-jd-tailored",
                category="content",
                title="Resume tailored to the job description",
                status="info",
                score=75,
                summary="No Job Description provided — paste a target JD to score exact tailoring and missing keywords.",
                recommendation="Paste the target job posting in the Job Description box and re-analyze for exact ATS keyword matching.",
            )
        )
        has_skills_sec = "Skills" in sections and len(" ".join(sections["Skills"]).split()) >= 5
        checklist.append(
            ChecklistItem(
                id="content-job-title",
                category="content",
                title="Job title and relevant keywords included",
                status="pass" if (len(detected_skills) >= 5 and has_skills_sec) else "warn",
                score=92 if (len(detected_skills) >= 5 and has_skills_sec) else 65,
                summary=f"Detected {len(detected_skills)} recognized technical/domain keywords across your resume.",
                recommendation=None if len(detected_skills) >= 5 else "Ensure your target job title and core domain keywords appear clearly in your Summary and Skills section.",
            )
        )

    # Checklist: Tools, platforms, and certifications clearly mentioned
    has_certs_sec = "Certifications" in sections
    tools_count = len(detected_skills)
    certs_count = len(detected_certs)
    if tools_count >= 5:
        cert_note = f" and {certs_count} certification(s) ({', '.join(detected_certs[:3])})" if certs_count else " (no formal certifications detected—add a Certifications section if you hold any)"
        checklist.append(
            ChecklistItem(
                id="content-tools-certs",
                category="content",
                title="Tools, platforms, and certifications clearly mentioned",
                status="pass",
                score=100 if (certs_count > 0 or has_certs_sec) else 90,
                summary=f"Clearly lists {tools_count} tools/platforms/skills (e.g., {', '.join(detected_skills[:6])}){cert_note}.",
            )
        )
    elif tools_count >= 2:
        checklist.append(
            ChecklistItem(
                id="content-tools-certs",
                category="content",
                title="Tools, platforms, and certifications clearly mentioned",
                status="warn",
                score=70,
                summary=f"Only {tools_count} specific tools/platforms detected ({', '.join(detected_skills)}).",
                recommendation="List concrete tools, software, frameworks, platforms, and certifications explicitly in a dedicated Skills/Certifications section.",
            )
        )
        issues.append(
            IssueHighlight(
                id="issue-few-tools",
                severity="improvement",
                category="content",
                title="Few Concrete Tools & Platforms Detected",
                location="Skills / Work Experience",
                detail=f"Detected only {tools_count} recognized tool/platform keyword(s).",
                suggestion="Explicitly name the software, frameworks, cloud platforms, and certifications you use (avoid vague labels like 'various tools').",
            )
        )
    else:
        checklist.append(
            ChecklistItem(
                id="content-tools-certs",
                category="content",
                title="Tools, platforms, and certifications clearly mentioned",
                status="fail",
                score=40,
                summary="Very few specific tools, platforms, or certifications detected.",
                recommendation="Add a structured Skills section listing exact tools, technologies, methodologies, and certifications.",
            )
        )

    # Final Check: No keyword stuffing or irrelevant jargon
    if not stuffing_flags and not buzzwords:
        checklist.append(
            ChecklistItem(
                id="final-no-stuffing",
                category="final",
                title="No keyword stuffing or irrelevant jargon",
                status="pass",
                score=100,
                summary="Clean, natural keyword distribution with zero hidden text or cliché buzzwords.",
            )
        )
    else:
        notes = stuffing_flags[:]
        if buzzwords:
            notes.append(f"Empty buzzword cliché(s) found: {', '.join(buzzwords)}")
        checklist.append(
            ChecklistItem(
                id="final-no-stuffing",
                category="final",
                title="No keyword stuffing or irrelevant jargon",
                status="fail" if hidden_detected or stuffing_flags else "warn",
                score=25 if hidden_detected else (55 if stuffing_flags else 78),
                summary="; ".join(notes),
                recommendation="Remove hidden white text, avoid unnaturally repeating identical keywords, and replace vague clichés ('rockstar', 'synergy', 'hardworking') with concrete evidence.",
            )
        )
        if hidden_detected:
            issues.append(
                IssueHighlight(
                    id="issue-hidden-white-text",
                    severity="critical",
                    category="final",
                    title="Hidden White Text Detected (ATS Spam Flag)",
                    location="Hidden Text Runs",
                    detail=f"Detected white-on-white text runs: {', '.join(doc.hidden_white_text_runs[:4])}. Modern ATS flags white-text keyword stuffing as spam.",
                    suggestion="Remove all white/invisible text immediately and place genuine keywords visibly in your Skills and Experience.",
                )
            )
        if buzzwords:
            issues.append(
                IssueHighlight(
                    id="issue-buzzwords",
                    severity="improvement",
                    category="final",
                    title="Cliché / Irrelevant Jargon Detected",
                    location="Resume Copy",
                    detail=f"Found vague self-descriptors: {', '.join(buzzwords)}.",
                    suggestion="Replace subjective buzzwords with verifiable achievements and concrete technical/domain skills.",
                )
            )
        for sf in stuffing_flags:
            if not hidden_detected or "Hidden white" not in sf:
                issues.append(
                    IssueHighlight(
                        id="issue-stuffing",
                        severity="warning",
                        category="final",
                        title="Potential Keyword Stuffing",
                        location="Keyword Frequency",
                        detail=sf,
                        suggestion="Keep keyword mentions natural (typically 2–4 contextual occurrences across Summary, Skills, and Experience).",
                    )
                )

    report = KeywordReport(
        has_job_description=has_jd,
        jd_match_score=jd_match_score,
        job_title_expected=jd_title,
        job_title_found=jd_title_found,
        matched_keywords=matched_kw,
        missing_keywords=missing_kw,
        detected_tools_platforms=detected_skills,
        detected_certifications=detected_certs,
        detected_skills=detected_skills,
        stuffing_flags=stuffing_flags,
        buzzword_cliches=buzzwords,
        hidden_text_detected=hidden_detected,
    )
    return report, checklist, issues
