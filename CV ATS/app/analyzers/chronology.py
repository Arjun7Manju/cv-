"""Reverse chronological date parser and ordering validator."""

import re
from typing import Dict, List, Optional, Tuple

from app.models import ChecklistItem, ChronologyReport, IssueHighlight, TimelineEntry


MONTH_MAP = {
    "jan": 1, "january": 1,
    "feb": 2, "february": 2,
    "mar": 3, "march": 3,
    "apr": 4, "april": 4,
    "may": 5,
    "jun": 6, "june": 6,
    "jul": 7, "july": 7,
    "aug": 8, "august": 8,
    "sep": 9, "sept": 9, "september": 9,
    "oct": 10, "october": 10,
    "nov": 11, "november": 11,
    "dec": 12, "december": 12,
    "spring": 3, "summer": 6, "fall": 9, "autumn": 9, "winter": 12,
}

# Patterns for individual dates
MONTH_YEAR_RE = re.compile(
    r"\b(jan(?:uary)?|feb(?:ruary)?|mar(?:ch)?|apr(?:il)?|may|jun(?:e)?|jul(?:y)?|"
    r"aug(?:ust)?|sep(?:t|tember)?|oct(?:ober)?|nov(?:ember)?|dec(?:ember)?|"
    r"spring|summer|fall|autumn|winter)\s*,?\s*((?:19|20)\d{2})\b",
    re.IGNORECASE,
)
SLASH_DATE_RE = re.compile(r"\b(0?[1-9]|1[0-2])[/\-]((?:19|20)\d{2})\b")
YEAR_ONLY_RE = re.compile(r"\b((?:19|20)\d{2})\b")
PRESENT_RE = re.compile(r"\b(present|current|now|till\s+date|to\s+date|ongoing)\b", re.IGNORECASE)

DATE_RANGE_RE = re.compile(
    r"(?P<start>"
    r"(?:jan(?:uary)?|feb(?:ruary)?|mar(?:ch)?|apr(?:il)?|may|jun(?:e)?|jul(?:y)?|"
    r"aug(?:ust)?|sep(?:t|tember)?|oct(?:ober)?|nov(?:ember)?|dec(?:ember)?|"
    r"spring|summer|fall|autumn|winter)\s*,?\s*(?:19|20)\d{2}"
    r"|(?:0?[1-9]|1[0-2])[/\-](?:19|20)\d{2}"
    r"|(?:19|20)\d{2}"
    r")"
    r"\s*(?:-|–|—|to|until)\s*"
    r"(?P<end>"
    r"present|current|now|till\s+date|to\s+date|ongoing"
    r"|(?:jan(?:uary)?|feb(?:ruary)?|mar(?:ch)?|apr(?:il)?|may|jun(?:e)?|jul(?:y)?|"
    r"aug(?:ust)?|sep(?:t|tember)?|oct(?:ober)?|nov(?:ember)?|dec(?:ember)?|"
    r"spring|summer|fall|autumn|winter)\s*,?\s*(?:19|20)\d{2}"
    r"|(?:0?[1-9]|1[0-2])[/\-](?:19|20)\d{2}"
    r"|(?:19|20)\d{2}"
    r")",
    re.IGNORECASE,
)


def _parse_single_date(token: str, default_month: int = 6) -> Tuple[Optional[Tuple[int, int]], str, bool]:
    """Return ((year, month), format_kind, is_present)."""
    t = token.strip()
    if PRESENT_RE.fullmatch(t):
        return ((9999, 12), "present", True)
    m = MONTH_YEAR_RE.search(t)
    if m:
        mon = MONTH_MAP[m.group(1).lower()]
        yr = int(m.group(2))
        return ((yr, mon), "month_year", False)
    m = SLASH_DATE_RE.search(t)
    if m:
        mon = int(m.group(1))
        yr = int(m.group(2))
        return ((yr, mon), "slash", False)
    m = YEAR_ONLY_RE.search(t)
    if m:
        yr = int(m.group(1))
        return ((yr, default_month), "year_only", False)
    return (None, "unknown", False)


def _ym_to_str(ym: Optional[Tuple[int, int]]) -> Optional[str]:
    if not ym:
        return None
    if ym[0] == 9999:
        return "Present"
    return f"{ym[0]:04d}-{ym[1]:02d}"


def _ym_months(ym: Tuple[int, int]) -> int:
    return ym[0] * 12 + ym[1]


def evaluate_chronology(
    sections: Dict[str, List[str]],
) -> Tuple[ChronologyReport, ChecklistItem, List[IssueHighlight]]:
    """Verify reverse-chronological ordering and date formatting across Experience & Education."""
    entries: List[TimelineEntry] = []
    format_kinds_used: set = set()
    issues: List[IssueHighlight] = []

    target_sections = [
        sec for sec in ("Work Experience", "Education") if sec in sections and sections[sec]
    ]
    # Fallback: if Work Experience heading wasn't recognized, scan all non-Education sections
    if "Work Experience" not in sections:
        for sec in sections:
            if sec not in target_sections:
                target_sections.append(sec)

    parsed_exp_dates: List[Tuple[int, Tuple[int, int], Tuple[int, int]]] = []

    for sec in target_sections:
        lines = sections[sec]
        for idx, line in enumerate(lines):
            # Skip bullet lines that happen to mention a year like "cut latency in 2023"
            stripped = line.lstrip()
            if stripped.startswith(("•", "-", "*", "▪", "◦")) and not DATE_RANGE_RE.search(stripped):
                continue

            m = DATE_RANGE_RE.search(line)
            if m:
                start_ym, start_fmt, _ = _parse_single_date(m.group("start"), default_month=1)
                end_ym, end_fmt, is_curr = _parse_single_date(m.group("end"), default_month=12)
                if start_fmt != "unknown":
                    format_kinds_used.add(start_fmt)
                if end_fmt not in ("unknown", "present"):
                    format_kinds_used.add(end_fmt)

                context = line[: m.start()].strip(" |-–—,") or (lines[idx - 1][:70] if idx > 0 else sec)
                entry = TimelineEntry(
                    section=sec,
                    title_or_context=context[:80],
                    raw_date=m.group(0),
                    start_ym=_ym_to_str(start_ym),
                    end_ym=_ym_to_str(end_ym),
                    is_current=is_curr,
                    is_ordered_correctly=True,
                )
                entries.append(entry)
                if sec != "Education" and start_ym and end_ym:
                    parsed_exp_dates.append((len(entries) - 1, start_ym, end_ym))
            elif sec == "Education":
                # Single graduation date on Education lines
                m_single = MONTH_YEAR_RE.search(line) or SLASH_DATE_RE.search(line)
                if m_single:
                    dt_ym, fmt, _ = _parse_single_date(m_single.group(0))
                    format_kinds_used.add(fmt)
                    context = line[: m_single.start()].strip(" |-–—,") or sec
                    entries.append(
                        TimelineEntry(
                            section=sec,
                            title_or_context=context[:80],
                            raw_date=m_single.group(0),
                            end_ym=_ym_to_str(dt_ym),
                            is_ordered_correctly=True,
                        )
                    )

    order_issues: List[str] = []
    date_format_issues: List[str] = []
    gaps_detected: List[str] = []

    # Check reverse chronological order in Work Experience
    is_reverse: Optional[bool] = None
    if len(parsed_exp_dates) >= 2:
        is_reverse = True
        for i in range(len(parsed_exp_dates) - 1):
            idx_a, start_a, end_a = parsed_exp_dates[i]
            idx_b, start_b, end_b = parsed_exp_dates[i + 1]
            # Strictly out of reverse chronological order if the NEXT (lower) entry ended MORE RECENTLY
            # than the previous entry (allowing 1-month overlap/tie, breaking ties by start_ym)
            if end_b > end_a or (end_b == end_a and start_b > start_a):
                is_reverse = False
                entries[idx_b].is_ordered_correctly = False
                entries[idx_b].note = f"Appears after earlier-ending role ({entries[idx_a].raw_date})"
                order_issues.append(
                    f"'{entries[idx_a].title_or_context}' ({entries[idx_a].raw_date}) appears above newer/later role '{entries[idx_b].title_or_context}' ({entries[idx_b].raw_date})."
                )
            elif not entries[idx_a].is_current and not entries[idx_b].is_current:
                # Check unexplained gap > 6 months (ignoring current roles)
                gap_months = _ym_months(start_a) - _ym_months(end_b)
                if gap_months > 6:
                    gaps_detected.append(
                        f"{gap_months}-month gap between '{entries[idx_b].title_or_context}' (ended {entries[idx_b].end_ym}) and '{entries[idx_a].title_or_context}' (started {entries[idx_a].start_ym})."
                    )
    elif len(parsed_exp_dates) == 1:
        is_reverse = True

    if len(format_kinds_used) > 1:
        date_format_issues.append(
            f"Mixed date formats detected ({', '.join(sorted(format_kinds_used))}). Stick to one consistent format like 'MMM YYYY – MMM YYYY' (e.g., Jan 2022 – Present)."
        )

    if "year_only" in format_kinds_used:
        date_format_issues.append(
            "Year-only dates (e.g. '2021 - 2023') lack month precision; many ATS systems compute tenure incorrectly without months."
        )

    if is_reverse is True and not date_format_issues:
        checklist = ChecklistItem(
            id="struct-reverse-chronological",
            category="structure",
            title="Reverse chronological format",
            status="pass",
            score=100,
            summary=f"Verified reverse-chronological ordering across {len(entries)} dated entry/entries with consistent date formatting.",
        )
    elif is_reverse is True and date_format_issues:
        checklist = ChecklistItem(
            id="struct-reverse-chronological",
            category="structure",
            title="Reverse chronological format",
            status="warn",
            score=82,
            summary=f"Entries are in reverse-chronological order, but date formatting can be cleaner.",
            recommendation=date_format_issues[0],
            evidence=date_format_issues,
        )
        issues.append(
            IssueHighlight(
                id="issue-date-format",
                severity="improvement",
                category="structure",
                title="Inconsistent or Imprecise Date Formatting",
                location="Experience / Education Dates",
                detail=" ".join(date_format_issues),
                suggestion="Use consistent 'MMM YYYY – MMM YYYY' (or 'Present') formatting on all roles.",
            )
        )
    elif is_reverse is False:
        checklist = ChecklistItem(
            id="struct-reverse-chronological",
            category="structure",
            title="Reverse chronological format",
            status="fail",
            score=35,
            summary="Work Experience entries are NOT ordered in strict reverse-chronological order (most recent first).",
            recommendation="Reorder your Work Experience so your current/most recent role appears at the top, followed by prior roles descending by end date.",
            evidence=order_issues,
        )
        issues.append(
            IssueHighlight(
                id="issue-chronology-order",
                severity="critical",
                category="structure",
                title="Experience Not in Reverse-Chronological Order",
                location="Work Experience",
                detail=" ".join(order_issues),
                suggestion="Sort roles newest-first by end date (Present/Current at the top).",
            )
        )
    else:
        checklist = ChecklistItem(
            id="struct-reverse-chronological",
            category="structure",
            title="Reverse chronological format",
            status="warn",
            score=55,
            summary="Could not verify reverse-chronological dates in Work Experience (no standard date ranges found).",
            recommendation="Include clear start and end dates with month + year (e.g., 'Mar 2022 – Present') for each position.",
        )
        issues.append(
            IssueHighlight(
                id="issue-missing-dates",
                severity="warning",
                category="structure",
                title="Missing or Unparseable Employment Date Ranges",
                location="Work Experience",
                detail="ATS systems rely on explicit 'Month Year – Month Year' ranges to compute years of experience and timeline order.",
                suggestion="Add standard date ranges (e.g., 'Jun 2021 – Dec 2023') beside every role.",
            )
        )

    report = ChronologyReport(
        is_reverse_chronological=is_reverse,
        entries=entries,
        order_issues=order_issues,
        date_format_issues=date_format_issues,
        gaps_detected=gaps_detected,
    )
    return report, checklist, issues
