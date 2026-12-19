"""Final Checks: Spelling, Grammar/Style Consistency, and Resume File Naming."""

import re
from pathlib import Path
from typing import Dict, List, Tuple

from app.models import (
    ChecklistItem,
    GrammarIssue,
    IssueHighlight,
    SpellingIssue,
    WritingReport,
)
from app.parsers.base import ParsedDocument
from .vocab import COMMON_TYPOS


TOKEN_RE = re.compile(r"\b[A-Za-z][A-Za-z']{1,30}\b")
REPEATED_WORD_RE = re.compile(r"\b([A-Za-z]{2,})\s+\1\b", re.IGNORECASE)
FIRST_PERSON_RE = re.compile(r"\b(I|me|my|mine|myself|we|our|ours)\b")
URL_OR_EMAIL_RE = re.compile(r"(?:https?://\S+|\S+@\S+|linkedin\.com/\S+|github\.com/\S+)", re.IGNORECASE)

GENERIC_FILENAMES = {
    "resume", "cv", "my resume", "my_resume", "my-resume", "curriculum vitae",
    "curriculum_vitae", "document", "document1", "untitled", "new document",
    "resume_final", "resume final", "cv_final", "final", "draft",
}


def evaluate_filename(filename: str) -> Tuple[ChecklistItem, List[IssueHighlight]]:
    """Evaluate file naming conventions (e.g., FirstName_LastName_Role_Resume.docx/.pdf)."""
    p = Path(filename)
    stem = p.stem
    ext = p.suffix.lower()
    issues: List[IssueHighlight] = []
    problems: List[str] = []

    stem_lower = stem.lower().strip()
    if stem_lower in GENERIC_FILENAMES:
        problems.append(f"Filename '{filename}' is too generic (recruiters save hundreds of 'resume{ext}' files)")
    if re.search(r"\(\d+\)$|\bcopy\b|\bv\d+\b|\bfinal\b|\bdraft\b|\bedit\b", stem_lower):
        problems.append("Contains draft/duplicate markers like '(1)', 'copy', 'v2', 'final', or 'draft'")
    if " " in stem:
        problems.append("Contains spaces (underscores '_' or hyphens '-' are cleaner across ATS downloads)")
    if re.search(r"[^A-Za-z0-9_\-. ]", stem):
        problems.append("Contains special characters that can break URL/ATS file storage")
    if "resume" not in stem_lower and "cv" not in stem_lower:
        problems.append("Does not include 'Resume' or 'CV' in the filename")

    parts = [tok for tok in re.split(r"[_\-\s]+", stem) if tok]
    if len(parts) < 2 and stem_lower not in GENERIC_FILENAMES:
        problems.append("Does not clearly include both your name and 'Resume' (e.g., FirstName_LastName_Role_Resume)")

    if not problems:
        item = ChecklistItem(
            id="final-filename",
            category="final",
            title="File named properly (e.g., FirstName_LastName_Role_Resume.docx/.pdf)",
            status="pass",
            score=100,
            summary=f"Clean, professional filename: '{filename}'.",
        )
    elif len(problems) == 1 and "Contains spaces" in problems[0]:
        item = ChecklistItem(
            id="final-filename",
            category="final",
            title="File named properly (e.g., FirstName_LastName_Role_Resume.docx/.pdf)",
            status="warn",
            score=82,
            summary=f"Filename '{filename}' is acceptable, though underscores/hyphens are safer than spaces.",
            recommendation=f"Rename to '{stem.replace(' ', '_')}{ext}' (e.g., Riya_Kapoor_SoftwareEngineer_Resume{ext}).",
        )
    else:
        item = ChecklistItem(
            id="final-filename",
            category="final",
            title="File named properly (e.g., FirstName_LastName_Role_Resume.docx/.pdf)",
            status="fail" if any("generic" in pr.lower() or "draft" in pr.lower() for pr in problems) else "warn",
            score=45 if any("generic" in pr.lower() for pr in problems) else 65,
            summary=f"Filename '{filename}' needs improvement: {'; '.join(problems)}.",
            recommendation=f"Rename using 'FirstName_LastName_TargetRole_Resume{ext}' (e.g., Riya_Kapoor_SoftwareEngineer_Resume{ext}).",
        )
        issues.append(
            IssueHighlight(
                id="issue-filename",
                severity="improvement" if item.status == "warn" else "warning",
                category="final",
                title="Unprofessional or Generic Resume Filename",
                location=f"Filename: {filename}",
                detail="; ".join(problems) + ".",
                suggestion=f"Rename to FirstName_LastName_Role_Resume{ext} (example: Riya_Kapoor_SoftwareEngineer_Resume{ext}).",
            )
        )

    return item, issues


def evaluate_writing(
    doc: ParsedDocument,
    sections: Dict[str, List[str]],
) -> Tuple[WritingReport, ChecklistItem, List[IssueHighlight]]:
    """Check spelling typos, repeated words, first-person pronouns, and bullet formatting consistency."""
    spelling_issues: List[SpellingIssue] = []
    grammar_issues: List[GrammarIssue] = []
    issues: List[IssueHighlight] = []

    seen_typo_locations = set()
    bullet_ends_with_period = 0
    bullet_ends_without_period = 0

    for idx, line in enumerate(doc.lines, start=1):
        # Strip URLs/emails before checking spelling/grammar so domains aren't flagged
        cleaned_line = URL_OR_EMAIL_RE.sub(" ", line)

        # 1. Known high-precision spelling typos
        for m in TOKEN_RE.finditer(cleaned_line):
            word = m.group(0)
            w_lower = word.lower()
            if w_lower in COMMON_TYPOS and COMMON_TYPOS[w_lower] != w_lower:
                key = (w_lower, idx)
                if key not in seen_typo_locations:
                    seen_typo_locations.add(key)
                    spelling_issues.append(
                        SpellingIssue(
                            word=word,
                            suggestion=COMMON_TYPOS[w_lower],
                            context=line[:120],
                            location=f"Line {idx}",
                        )
                    )

        # 2. Repeated consecutive words ("the the", "and and")
        for m in REPEATED_WORD_RE.finditer(cleaned_line):
            grammar_issues.append(
                GrammarIssue(
                    issue_type="Repeated word",
                    snippet=m.group(0),
                    explanation=f"Consecutive duplicate word '{m.group(1)}'.",
                    suggestion=f"Replace '{m.group(0)}' with '{m.group(1)}'.",
                    location=f"Line {idx}",
                )
            )

        # 3. First-person pronouns ("I", "my", "we", "our")
        if idx > 2:  # Skip top name line just in case of Roman numeral I
            fp = FIRST_PERSON_RE.search(cleaned_line)
            if fp:
                # Ignore single 'I' if part of initials or Roman numeral context like "Phase I" or "Level I" or "CI/CD"
                token = fp.group(1)
                if not (token == "I" and re.search(r"\b(?:Phase|Level|Part|Tier|PSM|ITIL|Series)\s+I\b", cleaned_line)):
                    grammar_issues.append(
                        GrammarIssue(
                            issue_type="First-person pronoun",
                            snippet=line[:110],
                            explanation=f"Resumes should omit first-person pronouns ('{token}') and use implied subject style.",
                            suggestion=f"Remove '{token}' and start directly with an action verb or concise phrase.",
                            location=f"Line {idx}",
                        )
                    )

        # 4. Double spaces inside text
        if "  " in cleaned_line and len(cleaned_line) > 15:
            # Ignore intentional spacing in columnar PDF plain extraction
            pass

        # 5. Track bullet punctuation consistency
        if re.match(r"^\s*[•▪◦●‣\-*]\s+", line):
            if line.rstrip().endswith("."):
                bullet_ends_with_period += 1
            elif line.rstrip()[-1:].isalnum():
                bullet_ends_without_period += 1

    # Check bullet punctuation consistency across resume
    if bullet_ends_with_period >= 2 and bullet_ends_without_period >= 2:
        grammar_issues.append(
            GrammarIssue(
                issue_type="Inconsistent bullet punctuation",
                snippet=f"{bullet_ends_with_period} bullets end with '.', {bullet_ends_without_period} do not.",
                explanation="Mixing periods and no-periods at the end of resume bullets looks unpolished.",
                suggestion="Pick one convention (either all bullets end with a period, or none do) and apply it consistently.",
                location="Work Experience / Projects",
            )
        )

    total_errors = len(spelling_issues) + len(grammar_issues)
    if total_errors == 0:
        checklist = ChecklistItem(
            id="final-spelling-grammar",
            category="final",
            title="No spelling or grammar errors",
            status="pass",
            score=100,
            summary="Zero spelling typos, repeated words, or style/punctuation inconsistencies detected.",
        )
    elif len(spelling_issues) == 0 and len(grammar_issues) <= 2:
        checklist = ChecklistItem(
            id="final-spelling-grammar",
            category="final",
            title="No spelling or grammar errors",
            status="warn",
            score=80,
            summary=f"No misspellings found, but {len(grammar_issues)} minor style/grammar note(s) detected.",
            recommendation=grammar_issues[0].suggestion,
            evidence=[f"{g.issue_type}: {g.snippet}" for g in grammar_issues[:3]],
        )
    else:
        score = max(25, 100 - len(spelling_issues) * 18 - len(grammar_issues) * 8)
        checklist = ChecklistItem(
            id="final-spelling-grammar",
            category="final",
            title="No spelling or grammar errors",
            status="fail" if spelling_issues else "warn",
            score=score,
            summary=f"Found {len(spelling_issues)} spelling error(s) and {len(grammar_issues)} grammar/style issue(s).",
            recommendation="Proofread carefully and fix every highlighted typo and style inconsistency before submitting.",
            evidence=[f"Typo '{s.word}' -> '{s.suggestion}' ({s.location})" for s in spelling_issues[:4]],
        )

    for sp in spelling_issues[:6]:
        issues.append(
            IssueHighlight(
                id=f"issue-typo-{sp.word}-{sp.location}",
                severity="critical",
                category="final",
                title=f"Spelling Error: '{sp.word}'",
                location=sp.location,
                detail=f"Misspelled word '{sp.word}' found in: \"{sp.context}\"",
                suggestion=f"Change '{sp.word}' to '{sp.suggestion}'.",
                snippet=sp.context,
            )
        )

    for gi in grammar_issues[:4]:
        issues.append(
            IssueHighlight(
                id=f"issue-grammar-{len(issues)}",
                severity="improvement",
                category="final",
                title=gi.issue_type,
                location=gi.location,
                detail=gi.explanation,
                suggestion=gi.suggestion,
                snippet=gi.snippet,
            )
        )

    report = WritingReport(
        spelling_issues=spelling_issues,
        grammar_issues=grammar_issues,
    )
    return report, checklist, issues
