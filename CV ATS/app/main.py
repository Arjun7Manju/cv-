"""FastAPI application for the Free ATS-Friendly Resume Checker."""

from pathlib import Path
from typing import Optional

from fastapi import FastAPI, File, Form, HTTPException, UploadFile
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles

from app.analyzers.ats_engine import analyze_resume
from app.models import ATSAnalysisReport
from app.parsers import SUPPORTED_EXTENSIONS, parse_resume_bytes


BASE_DIR = Path(__file__).resolve().parent
STATIC_DIR = BASE_DIR / "static"
MAX_FILE_BYTES = 10 * 1024 * 1024  # 10 MB

app = FastAPI(
    title="Free ATS-Friendly Resume Checker",
    description="Deep structural and content ATS audit for PDF, DOCX, and TXT resumes.",
    version="1.0.0",
)

app.mount("/static", StaticFiles(directory=str(STATIC_DIR)), name="static")


@app.get("/", include_in_schema=False)
async def serve_index() -> FileResponse:
    return FileResponse(STATIC_DIR / "index.html")


@app.get("/api/health")
async def health_check() -> dict:
    return {"status": "ok"}


@app.post("/api/analyze", response_model=ATSAnalysisReport)
async def analyze_uploaded_resume(
    file: UploadFile = File(...),
    job_description: Optional[str] = Form(default=None),
) -> ATSAnalysisReport:
    filename = file.filename or "resume.pdf"
    ext = Path(filename).suffix.lower()

    content = await file.read()
    if not content:
        raise HTTPException(status_code=400, detail="Uploaded file is empty.")
    if len(content) > MAX_FILE_BYTES:
        raise HTTPException(status_code=400, detail="File exceeds 10 MB limit.")

    if ext and ext not in SUPPORTED_EXTENSIONS:
        raise HTTPException(
            status_code=400,
            detail=f"Unsupported extension '{ext}'. Please upload a .pdf, .docx, or .txt file.",
        )

    try:
        parsed_doc = parse_resume_bytes(filename, content)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except Exception as exc:
        raise HTTPException(
            status_code=400,
            detail=f"Could not parse '{filename}': {exc}",
        ) from exc

    return analyze_resume(parsed_doc, job_description=job_description)
