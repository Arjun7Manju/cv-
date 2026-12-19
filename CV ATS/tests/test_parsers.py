"""Unit tests for deep PDF, DOCX, and TXT structural parsers."""

import unittest

from app.parsers import parse_resume_bytes
from tests.fixtures import (
    build_broken_pdf,
    build_docx_bytes,
    build_good_pdf,
    build_scanned_pdf,
)


class TestStructuralParsers(unittest.TestCase):
    def test_good_pdf_parsed_cleanly_without_false_column_flag(self):
        pdf_bytes = build_good_pdf()
        doc = parse_resume_bytes("Riya_Kapoor_SoftwareEngineer_Resume.pdf", pdf_bytes)
        self.assertEqual(doc.file_type, "pdf")
        self.assertEqual(doc.page_count, 1)
        self.assertFalse(doc.is_scanned_pdf)
        # Right-aligned dates must NOT trigger false-positive multi-column
        self.assertEqual(doc.multi_column_pages, [])
        self.assertEqual(doc.tables_count, 0)
        self.assertEqual(doc.images_count, 0)
        self.assertEqual(doc.colors_detected, [])
        self.assertEqual(doc.hidden_white_text_runs, [])
        self.assertTrue(any(r.font_name == "Helvetica" for r in doc.runs))

    def test_broken_pdf_detects_columns_color_images_and_hidden_white_text(self):
        pdf_bytes = build_broken_pdf()
        doc = parse_resume_bytes("resume (1).pdf", pdf_bytes)
        self.assertEqual(doc.multi_column_pages, [1])
        self.assertGreaterEqual(doc.images_count, 1)
        self.assertGreaterEqual(doc.decorative_elements_count, 1)
        self.assertTrue(len(doc.colors_detected) >= 1)
        self.assertTrue(any("Kubernetes" in s for s in doc.hidden_white_text_runs))
        self.assertTrue(any("Comic" in (r.font_name or "") for r in doc.runs))

    def test_scanned_pdf_detected(self):
        pdf_bytes = build_scanned_pdf()
        doc = parse_resume_bytes("scan.pdf", pdf_bytes)
        self.assertTrue(doc.is_scanned_pdf)
        self.assertEqual(doc.images_count, 1)

    def test_good_docx_ooxml_clean(self):
        docx_bytes = build_docx_bytes(use_good_layout=True)
        doc = parse_resume_bytes("Riya_Kapoor_Resume.docx", docx_bytes)
        self.assertEqual(doc.file_type, "docx")
        self.assertEqual(doc.tables_count, 0)
        self.assertEqual(doc.text_boxes_count, 0)
        self.assertEqual(doc.images_count, 0)
        self.assertEqual(doc.multi_column_pages, [])
        self.assertEqual(doc.hidden_white_text_runs, [])

    def test_broken_docx_detects_tables_textboxes_columns_header_contact_and_white_text(self):
        docx_bytes = build_docx_bytes(use_good_layout=False)
        doc = parse_resume_bytes("bad.docx", docx_bytes)
        self.assertEqual(doc.tables_count, 1)
        self.assertEqual(doc.text_boxes_count, 1)
        self.assertEqual(doc.images_count, 1)
        self.assertEqual(doc.multi_column_pages, [1])
        self.assertIn("hidden.header@example.com", doc.header_footer_text)
        self.assertTrue(any("Hidden white" in t for t in doc.hidden_white_text_runs))
        self.assertGreaterEqual(doc.decorative_elements_count, 1)


if __name__ == "__main__":
    unittest.main()
