"""End-to-end FastAPI endpoint tests."""

import unittest
from fastapi.testclient import TestClient

from app.main import app
from tests.fixtures import build_docx_bytes, build_good_pdf


class TestATSCheckerAPI(unittest.TestCase):
    def setUp(self):
        self.client = TestClient(app)

    def test_health_and_index(self):
        r = self.client.get("/api/health")
        self.assertEqual(r.status_code, 200)
        self.assertEqual(r.json(), {"status": "ok"})

        idx = self.client.get("/")
        self.assertEqual(idx.status_code, 200)
        self.assertIn("ATS-Friendly Resume Checker", idx.text)

    def test_analyze_pdf_and_docx_endpoints(self):
        pdf_bytes = build_good_pdf()
        resp = self.client.post(
            "/api/analyze",
            files={"file": ("Riya_Kapoor_SoftwareEngineer_Resume.pdf", pdf_bytes, "application/pdf")},
            data={"job_description": "Senior Software Engineer\nPython, FastAPI, PostgreSQL, Docker, Kubernetes, AWS"},
        )
        self.assertEqual(resp.status_code, 200)
        data = resp.json()
        self.assertGreaterEqual(data["overall_score"], 90)
        self.assertIn("checklist", data)
        self.assertIn("issues", data)
        self.assertEqual(data["keywords"]["jd_match_score"], 100)

        docx_bytes = build_docx_bytes(use_good_layout=True)
        resp_docx = self.client.post(
            "/api/analyze",
            files={"file": ("Riya_Kapoor_Resume.docx", docx_bytes, "application/vnd.openxmlformats-officedocument.wordprocessingml.document")},
        )
        self.assertEqual(resp_docx.status_code, 200)
        self.assertGreaterEqual(resp_docx.json()["overall_score"], 85)

    def test_rejects_empty_and_unsupported_files(self):
        r_empty = self.client.post(
            "/api/analyze",
            files={"file": ("empty.pdf", b"", "application/pdf")},
        )
        self.assertEqual(r_empty.status_code, 400)

        r_bad_ext = self.client.post(
            "/api/analyze",
            files={"file": ("photo.png", b"PNGDATA", "image/png")},
        )
        self.assertEqual(r_bad_ext.status_code, 400)


if __name__ == "__main__":
    unittest.main()
