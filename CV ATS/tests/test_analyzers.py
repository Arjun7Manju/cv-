"""Unit tests for ATS analyzer scoring, chronology, keywords, bullets, spelling, and filename."""

import unittest

from app.analyzers.ats_engine import analyze_resume
from app.parsers import parse_resume_bytes
from tests.fixtures import (
    build_broken_pdf,
    build_docx_bytes,
    build_good_pdf,
    build_scanned_pdf,
)


SAMPLE_JD = """Senior Software Engineer
Requirements:
- Python, FastAPI, PostgreSQL, Redis, Docker, Kubernetes, AWS, Terraform, CI/CD
- Agile collaboration and Pytest automated testing
"""


class TestATSAnalyzers(unittest.TestCase):
    def test_gold_pdf_with_jd_scores_high_and_passes_checklist(self):
        doc = parse_resume_bytes("Riya_Kapoor_SoftwareEngineer_Resume.pdf", build_good_pdf())
        report = analyze_resume(doc, job_description=SAMPLE_JD)

        self.assertGreaterEqual(report.overall_score, 90)
        self.assertEqual(report.verdict, "ATS-Ready")
        self.assertEqual(report.telemetry.layout_type, "single-column")
        self.assertTrue(report.chronology.is_reverse_chronological)
        self.assertEqual(report.keywords.jd_match_score, 100)
        self.assertTrue(report.keywords.job_title_found)
        self.assertEqual(report.writing.spelling_issues, [])
        self.assertEqual(len(report.bullet_analysis), 5)
        self.assertTrue(all(b.status == "strong" for b in report.bullet_analysis))

    def test_broken_pdf_catches_all_major_defects(self):
        doc = parse_resume_bytes("resume (1).pdf", build_broken_pdf())
        report = analyze_resume(doc, job_description=SAMPLE_JD)

        self.assertLess(report.overall_score, 55)
        self.assertEqual(report.telemetry.layout_type, "multi-column")
        self.assertFalse(report.chronology.is_reverse_chronological)
        self.assertTrue(report.keywords.hidden_text_detected)
        self.assertTrue(len(report.writing.spelling_issues) >= 2)  # managment, experiance
        self.assertTrue(any(i.severity == "critical" for i in report.issues))
        issue_titles = " | ".join(i.title for i in report.issues)
        self.assertIn("Multi-Column", issue_titles)
        self.assertIn("Reverse-Chronological", issue_titles)
        self.assertIn("Hidden White Text", issue_titles)
        self.assertIn("Filename", issue_titles)

    def test_scanned_pdf_capped_as_critical_failure(self):
        doc = parse_resume_bytes("scan.pdf", build_scanned_pdf())
        report = analyze_resume(doc)
        self.assertLessEqual(report.overall_score, 18)
        self.assertTrue(report.telemetry.is_scanned_image_pdf)
        self.assertEqual(report.verdict, "Critical Parsing Failures")

    def test_good_docx_and_bad_docx_differentiation(self):
        good_doc = parse_resume_bytes("Riya_Kapoor_Backend_Resume.docx", build_docx_bytes(use_good_layout=True))
        good_report = analyze_resume(good_doc, job_description=SAMPLE_JD)
        self.assertGreaterEqual(good_report.overall_score, 90)

        bad_doc = parse_resume_bytes("cv.docx", build_docx_bytes(use_good_layout=False))
        bad_report = analyze_resume(bad_doc)
        self.assertLess(bad_report.overall_score, 55)
        self.assertTrue(bad_report.telemetry.contact_info.in_header_or_footer)
        self.assertEqual(bad_report.telemetry.tables_count, 1)
        self.assertEqual(bad_report.telemetry.text_boxes_count, 1)

    def test_year_not_counted_as_quantifiable_metric(self):
        txt = b"""John Doe
john@example.com | 555-222-3333
Professional Summary
Software engineer experienced in Python and SQL systems.
Work Experience
Software Engineer - Example Inc | Jan 2021 - Dec 2023
- Responsible for building internal dashboards in 2022.
Skills
Python, SQL
Education
B.S. Computer Science | May 2020
"""
        doc = parse_resume_bytes("John_Doe_Resume.txt", txt)
        report = analyze_resume(doc)
        self.assertEqual(len(report.bullet_analysis), 1)
        b = report.bullet_analysis[0]
        self.assertFalse(b.has_metric)
        self.assertFalse(b.has_action_verb)
        self.assertEqual(b.status, "needs_both")


if __name__ == "__main__":
    unittest.main()
