"""Programmatic builders for realistic ATS-friendly and ATS-broken PDF & DOCX fixtures."""

import io
import zipfile
from typing import List, Tuple


def _escape_pdf_str(s: str) -> str:
    return s.replace("\\", "\\\\").replace("(", "\\(").replace(")", "\\)")


def build_pdf_bytes(
    text_ops: List[Tuple[str, float, float, float, str, Tuple[float, float, float]]],
    fonts: dict = None,
    extra_stream_ops: str = "",
    include_image: bool = False,
) -> bytes:
    """Build a valid PDF 1.4 byte buffer with exact fonts, sizes, coordinates, colors, and optional image.

    text_ops: list of (font_key, size_pt, x, y, text, (r, g, b))
    """
    fonts = fonts or {"/F1": "/Helvetica", "/F2": "/Helvetica-Bold"}
    stream_lines = []
    if extra_stream_ops:
        stream_lines.append(extra_stream_ops)
    for fkey, size, x, y, txt, rgb in text_ops:
        r, g, b = rgb
        stream_lines.append(
            f"{r:.3f} {g:.3f} {b:.3f} rg BT {fkey} {size:.1f} Tf 1 0 0 1 {x:.1f} {y:.1f} Tm ({_escape_pdf_str(txt)}) Tj ET"
        )
    stream_bytes = "\n".join(stream_lines).encode("latin-1", errors="replace")

    font_objs = []
    font_refs = []
    next_id = 4
    for fkey, basefont in fonts.items():
        obj_id = next_id
        next_id += 1
        font_refs.append(f"{fkey} {obj_id} 0 R")
        font_objs.append(
            (obj_id, f"<< /Type /Font /Subtype /Type1 /BaseFont {basefont} >>".encode("ascii"))
        )

    xobj_dict = ""
    img_obj = None
    if include_image:
        img_id = next_id
        next_id += 1
        xobj_dict = f"/XObject << /Im1 {img_id} 0 R >>"
        # Minimal 1x1 RGB image XObject
        img_stream = b"\xff\x00\x00"
        img_obj = (
            img_id,
            f"<< /Type /XObject /Subtype /Image /Width 1 /Height 1 /ColorSpace /DeviceRGB /BitsPerComponent 8 /Length {len(img_stream)} >>\nstream\n".encode("ascii")
            + img_stream
            + b"\nendstream",
        )

    content_id = next_id
    next_id += 1

    objs = [
        (1, b"<< /Type /Catalog /Pages 2 0 R >>"),
        (2, b"<< /Type /Pages /Kids [3 0 R] /Count 1 >>"),
        (
            3,
            f"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] /Resources << /Font << {' '.join(font_refs)} >> {xobj_dict} >> /Contents {content_id} 0 R >>".encode("ascii"),
        ),
    ]
    objs.extend(font_objs)
    if img_obj:
        objs.append(img_obj)
    objs.append(
        (
            content_id,
            f"<< /Length {len(stream_bytes)} >>\nstream\n".encode("ascii")
            + stream_bytes
            + b"\nendstream",
        )
    )

    out = bytearray(b"%PDF-1.4\n")
    offsets = [0]
    for oid, body in objs:
        offsets.append(len(out))
        out.extend(f"{oid} 0 obj\n".encode("ascii"))
        out.extend(body)
        out.extend(b"\nendobj\n")

    xref_pos = len(out)
    out.extend(f"xref\n0 {len(objs) + 1}\n".encode("ascii"))
    out.extend(b"0000000000 65535 f \n")
    for off in offsets[1:]:
        out.extend(f"{off:010d} 00000 n \n".encode("ascii"))
    out.extend(
        f"trailer\n<< /Size {len(objs) + 1} /Root 1 0 R >>\nstartxref\n{xref_pos}\n%%EOF\n".encode("ascii")
    )
    return bytes(out)


def build_good_pdf() -> bytes:
    """Single-column, standard Helvetica, 11pt body / 15pt headings, pure black, right-aligned dates, strong bullets."""
    black = (0.0, 0.0, 0.0)
    ops = [
        ("/F2", 16.0, 54, 740, "Riya Kapoor", black),
        ("/F1", 11.0, 54, 722, "riya.kapoor@example.com | +1 415-555-0192 | linkedin.com/in/riyakapoor | Seattle, WA", black),
        ("/F2", 15.0, 54, 692, "Professional Summary", black),
        ("/F1", 11.0, 54, 674, "Senior Software Engineer with 6+ years building scalable Python and FastAPI microservices,", black),
        ("/F1", 11.0, 54, 658, "PostgreSQL databases, Docker, Kubernetes, and AWS cloud architectures with CI/CD automation.", black),
        ("/F2", 15.0, 54, 628, "Work Experience", black),
        ("/F2", 11.5, 54, 610, "Senior Software Engineer - Acme Cloud", black),
        ("/F1", 11.0, 440, 610, "Jan 2022 - Present", black),
        ("/F1", 11.0, 64, 592, "- Architected Python and FastAPI microservices serving 2M+ daily requests with 99.95% uptime.", black),
        ("/F1", 11.0, 64, 576, "- Reduced PostgreSQL query latency by 42% through index tuning and Redis caching.", black),
        ("/F1", 11.0, 64, 560, "- Automated Docker and Kubernetes deployments via CI/CD pipelines, cutting release time by 60%.", black),
        ("/F2", 11.5, 54, 534, "Software Engineer - Beta Systems", black),
        ("/F1", 11.0, 440, 534, "Jun 2019 - Dec 2021", black),
        ("/F1", 11.0, 64, 516, "- Built REST APIs with Node.js and PostgreSQL supporting 150K+ active customers.", black),
        ("/F1", 11.0, 64, 500, "- Mentored 4 junior engineers and instituted Pytest regression suites achieving 92% coverage.", black),
        ("/F2", 15.0, 54, 468, "Skills", black),
        ("/F1", 11.0, 54, 450, "Languages & Frameworks: Python, FastAPI, Node.js, TypeScript, SQL, PostgreSQL, Redis", black),
        ("/F1", 11.0, 54, 434, "Cloud & DevOps: AWS, Docker, Kubernetes, Terraform, CI/CD, GitHub Actions, Pytest, Agile", black),
        ("/F2", 15.0, 54, 404, "Certifications", black),
        ("/F1", 11.0, 54, 386, "AWS Certified Solutions Architect - Associate (2023)", black),
        ("/F2", 15.0, 54, 356, "Education", black),
        ("/F1", 11.0, 54, 338, "B.S. in Computer Science, University of Washington", black),
        ("/F1", 11.0, 460, 338, "May 2019", black),
    ]
    return build_pdf_bytes(ops)


def build_broken_pdf() -> bytes:
    """Two-column, non-standard font, small 8.5pt font, colored sidebar, image, hidden white text, typos, out-of-order dates."""
    blue = (0.1, 0.35, 0.85)
    white = (1.0, 1.0, 1.0)
    black = (0.0, 0.0, 0.0)
    # Colored sidebar rectangle on left
    extra = "0.10 0.35 0.85 rg 20 20 180 750 re f"
    ops = [
        ("/F1", 18.0, 220, 740, "Alex Rivera", blue),
        ("/F1", 8.5, 220, 720, "alex@example.com | 555-123-4567", black),
        # Multi-column body lines side-by-side (left col x=30, right col x=230 at overlapping Y!)
        ("/F1", 10.0, 30, 680, "Superpowers", white),
        ("/F1", 10.0, 230, 680, "Career Story", blue),
        ("/F1", 8.5, 30, 660, "Python, SQL, Agile", white),
        ("/F1", 8.5, 230, 660, "Software Engineer - OldCo (Jan 2020 - Dec 2021)", black),
        ("/F1", 8.5, 30, 642, "Team player, Rockstar", white),
        ("/F1", 8.5, 230, 642, "- Responsible for managment of backend servers.", black),
        ("/F1", 8.5, 30, 624, "Communication, Synergy", white),
        ("/F1", 8.5, 230, 624, "Senior Engineer - NewCo (Feb 2022 - Present)", black),
        ("/F1", 8.5, 230, 606, "- Worked on cloud experiance and I built tools.", black),
        # Hidden white text on white background (x=250 is outside the sidebar x=20..200)
        ("/F1", 6.0, 250, 100, "Kubernetes Terraform AWS Python Java React", white),
    ]
    return build_pdf_bytes(
        ops,
        fonts={"/F1": "/ComicSansMS"},
        extra_stream_ops=extra,
        include_image=True,
    )


def build_scanned_pdf() -> bytes:
    """PDF with an embedded image and zero text operators (scanned image PDF)."""
    return build_pdf_bytes([], extra_stream_ops="q 500 0 0 700 50 50 cm /Im1 Do Q", include_image=True)


def build_docx_bytes(
    *,
    use_good_layout: bool = True,
) -> bytes:
    """Build a valid DOCX zip archive directly using OOXML."""
    content_types = """<?xml version="1.0" encoding="UTF-8" standalone="yes"?>
<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">
  <Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>
  <Default Extension="xml" ContentType="application/xml"/>
  <Override PartName="/word/document.xml" ContentType="application/vnd.openxmlformats-officedocument.wordprocessingml.document.main+xml"/>
  <Override PartName="/word/styles.xml" ContentType="application/vnd.openxmlformats-officedocument.wordprocessingml.styles+xml"/>
  <Override PartName="/word/header1.xml" ContentType="application/vnd.openxmlformats-officedocument.wordprocessingml.header+xml"/>
</Types>"""

    rels = """<?xml version="1.0" encoding="UTF-8" standalone="yes"?>
<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">
  <Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument" Target="word/document.xml"/>
</Relationships>"""

    doc_rels = """<?xml version="1.0" encoding="UTF-8" standalone="yes"?>
<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">
  <Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/styles" Target="styles.xml"/>
  <Relationship Id="rId2" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/header" Target="header1.xml"/>
</Relationships>"""

    styles = """<?xml version="1.0" encoding="UTF-8" standalone="yes"?>
<w:styles xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main">
  <w:docDefaults>
    <w:rPrDefault>
      <w:rPr>
        <w:rFonts w:ascii="Calibri" w:hAnsi="Calibri"/>
        <w:sz w:val="22"/>
      </w:rPr>
    </w:rPrDefault>
  </w:docDefaults>
</w:styles>"""

    def _p(text: str, size_half_pt: int = 22, font: str = "Calibri", color: str = "000000", bold: bool = False) -> str:
        b_xml = "<w:b/>" if bold else ""
        return f"""<w:p><w:r><w:rPr><w:rFonts w:ascii="{font}" w:hAnsi="{font}"/>{b_xml}<w:color w:val="{color}"/><w:sz w:val="{size_half_pt}"/></w:rPr><w:t>{text}</w:t></w:r></w:p>"""

    if use_good_layout:
        header_xml = """<?xml version="1.0" encoding="UTF-8" standalone="yes"?>
<w:hdr xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main"></w:hdr>"""
        body_xml = "\n".join([
            _p("Riya Kapoor", 32, bold=True),
            _p("riya.kapoor@example.com | 415-555-0192 | linkedin.com/in/riyakapoor"),
            _p("Professional Summary", 30, bold=True),
            _p("Backend Software Engineer with 5 years of experience designing Python, FastAPI, PostgreSQL, Docker, Kubernetes, and AWS services."),
            _p("Work Experience", 30, bold=True),
            _p("Senior Software Engineer | Acme Corp | Jan 2022 - Present", 22, bold=True),
            _p("• Engineered FastAPI microservices processing 1.5M+ daily events with 99.9% availability."),
            _p("• Reduced database CPU utilization by 38% via PostgreSQL query optimization and Redis caching."),
            _p("Software Engineer | Beta LLC | Jun 2019 - Dec 2021", 22, bold=True),
            _p("• Built REST APIs in Python and Docker, accelerating customer onboarding by 45%."),
            _p("Skills", 30, bold=True),
            _p("Python, FastAPI, PostgreSQL, Redis, Docker, Kubernetes, AWS, Terraform, CI/CD, Pytest"),
            _p("Education", 30, bold=True),
            _p("B.S. Computer Science, University of Washington | May 2019"),
        ])
        sect_pr = '<w:sectPr><w:cols w:num="1"/></w:sectPr>'
    else:
        # Contact trapped in header1.xml + table + textbox + drawing + 2-column + color + white text
        header_xml = f"""<?xml version="1.0" encoding="UTF-8" standalone="yes"?>
<w:hdr xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main">
  {_p("hidden.header@example.com | 555-999-1111")}
</w:hdr>"""
        body_xml = f"""
        <w:p><w:pPr><w:shd w:val="clear" w:fill="1D4ED8"/></w:pPr><w:r><w:rPr><w:rFonts w:ascii="Papyrus" w:hAnsi="Papyrus"/><w:color w:val="EF4444"/><w:sz w:val="18"/></w:rPr><w:t>Creative Profile</w:t></w:r></w:p>
        <w:tbl><w:tr><w:tc>{_p("Work Experience inside a layout table", 18)}</w:tc></w:tr></w:tbl>
        <w:p><w:r><w:drawing><w:inline/></w:drawing></w:r></w:p>
        <w:p><w:r><w:pict><w:txbxContent>{_p("Skills trapped in a floating text box")}</w:txbxContent></w:pict></w:r></w:p>
        <w:p><w:r><w:rPr><w:color w:val="FFFFFF"/><w:sz w:val="16"/></w:rPr><w:t>Hidden white keyword spam</w:t></w:r></w:p>
        """
        sect_pr = '<w:sectPr><w:cols w:num="2"/></w:sectPr>'

    document_xml = f"""<?xml version="1.0" encoding="UTF-8" standalone="yes"?>
<w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main">
  <w:body>
    {body_xml}
    {sect_pr}
  </w:body>
</w:document>"""

    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as zf:
        zf.writestr("[Content_Types].xml", content_types)
        zf.writestr("_rels/.rels", rels)
        zf.writestr("word/_rels/document.xml.rels", doc_rels)
        zf.writestr("word/styles.xml", styles)
        zf.writestr("word/header1.xml", header_xml)
        zf.writestr("word/document.xml", document_xml)
    return buf.getvalue()
