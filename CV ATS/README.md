# Free ATS-Friendly Resume Checker

A 100% free, local, in-memory **ATS-Friendly Resume Checker** that inspects the actual internal structure of `.pdf`, `.docx`, and `.txt` resumes (plus optional Job Description matching) and highlights every structural, chronological, keyword, impact, and writing improvement needed.

## What It Inspects

1. **Resume Structure & Format (35%)**
   - **Reverse chronological order**: Parses `Month Year – Month Year` / `Present` ranges across Experience and Education, flags out-of-order entries, mixed date formats, year-only dates, and employment gaps (> 6 months).
   - **Single-column layout**: Uses PDF bounding-box coordinates (`x0, y0, x1`) and DOCX `<w:cols>` metadata to catch true multi-column layouts without false-flagging single-column right-aligned dates.
   - **Standard fonts & font sizes**: Measures character-weighted font usage (Arial, Calibri, Times New Roman, Georgia, Helvetica, etc.) and verifies body (11–12 pt) vs heading (14–16 pt) sizing.
   - **No tables, graphics, text boxes, or images**: Inspects PDF XObjects/content streams and DOCX OOXML (`<w:tbl>`, `<w:txbxContent>`, `<w:drawing>`, `<v:imagedata>`), plus scanned/image-only PDF detection.
   - **No colors or creative design elements**: Detects non-neutral text colors, colored banners/sidebars, and background shading.
   - **Header/Footer trap check**: Flags contact info (email, phone, LinkedIn) trapped in document headers/footers.

2. **Content & Keywords (45%)**
   - **Job Description tailoring & title match**: Synonym-aware keyword extraction (e.g. `JS`/`JavaScript`, `K8s`/`Kubernetes`, `CI/CD`, `AWS`, `PostgreSQL`) and prioritized missing-keyword reporting.
   - **Professional summary**: Checks presence, word count (30–75 words target), and absence of first-person pronouns.
   - **Conventional headings**: Verifies standard ATS headings (`Work Experience`, `Skills`, `Education`, etc.) and flags creative headings (`Superpowers`, `Career Story`, etc.).
   - **Action verbs & quantifiable results**: Evaluates every experience/project bullet for strong action-verb openers, passive/weak phrases (`Responsible for...`, `Worked on...`), and real metrics (%, $, multipliers, scale — excluding bare years).
   - **Tools, platforms & certifications**: Lists detected tools, platforms, and certifications.

3. **Final Checks (20%)**
   - **Spelling & grammar**: High-precision typo detection, consecutive duplicate words, first-person pronouns, and bullet punctuation consistency.
   - **No keyword stuffing or hidden text**: Detects white-on-white hidden text runs, abnormal keyword repetition, and empty cliché buzzwords.
   - **File naming**: Validates clean professional naming (`FirstName_LastName_Role_Resume.pdf/.docx`).

## Run Locally

```powershell
python -m uvicorn app.main:app --host 127.0.0.1 --port 8000
```

Then open `http://127.0.0.1:8000` in your browser.

## Run Tests

```powershell
python -m unittest discover -s tests -v
```
