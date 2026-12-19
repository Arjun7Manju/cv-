"""Deep DOCX OOXML structural parser inspecting document.xml, styles.xml, headers, and footers."""

import io
import re
import zipfile
import xml.etree.ElementTree as ET
from typing import Dict, List, Optional, Tuple

from .base import PageMetrics, ParsedDocument, TextRun


W_NS = "http://schemas.openxmlformats.org/wordprocessingml/2006/main"
V_NS = "urn:schemas-microsoft-com:vml"
WPS_NS = "http://schemas.microsoft.com/office/word/2010/wordprocessingShape"


def _w(tag: str) -> str:
    return f"{{{W_NS}}}{tag}"


def _attr(elem: ET.Element, name: str) -> Optional[str]:
    return elem.attrib.get(_w(name)) or elem.attrib.get(name)


def _is_black_or_neutral_dark(hex_val: str) -> bool:
    h = hex_val.lstrip("#").lower()
    if h in ("auto", "000000", ""):
        return True
    if len(h) != 6:
        return True
    try:
        r, g, b = int(h[0:2], 16), int(h[2:4], 16), int(h[4:6], 16)
    except ValueError:
        return True
    return (max(r, g, b) - min(r, g, b)) <= 22 and max(r, g, b) <= 105


def _is_white_or_near_white(hex_val: str) -> bool:
    h = hex_val.lstrip("#").lower()
    if len(h) != 6:
        return False
    try:
        r, g, b = int(h[0:2], 16), int(h[2:4], 16), int(h[4:6], 16)
    except ValueError:
        return False
    return r >= 242 and g >= 242 and b >= 242


def _parse_styles(zf: zipfile.ZipFile) -> Tuple[Optional[str], Optional[float], Dict[str, Tuple[Optional[str], Optional[float], bool]]]:
    """Extract document default font/size and named style font/size/bold mapping."""
    default_font: Optional[str] = None
    default_size: Optional[float] = None
    styles_map: Dict[str, Tuple[Optional[str], Optional[float], bool]] = {}

    if "word/styles.xml" not in zf.namelist():
        return default_font, default_size, styles_map

    root = ET.fromstring(zf.read("word/styles.xml"))

    doc_defaults = root.find(_w("docDefaults"))
    if doc_defaults is not None:
        rpr = doc_defaults.find(f".//{_w('rPr')}")
        if rpr is not None:
            rfonts = rpr.find(_w("rFonts"))
            if rfonts is not None:
                default_font = _attr(rfonts, "ascii") or _attr(rfonts, "hAnsi") or _attr(rfonts, "cs")
            sz = rpr.find(_w("sz"))
            if sz is not None and _attr(sz, "val"):
                try:
                    default_size = float(_attr(sz, "val")) / 2.0
                except ValueError:
                    pass

    for style in root.findall(_w("style")):
        sid = _attr(style, "styleId")
        if not sid:
            continue
        rpr = style.find(_w("rPr"))
        font_name = None
        size_pt = None
        is_bold = False
        if rpr is not None:
            rfonts = rpr.find(_w("rFonts"))
            if rfonts is not None:
                font_name = _attr(rfonts, "ascii") or _attr(rfonts, "hAnsi")
            sz = rpr.find(_w("sz"))
            if sz is not None and _attr(sz, "val"):
                try:
                    size_pt = float(_attr(sz, "val")) / 2.0
                except ValueError:
                    pass
            if rpr.find(_w("b")) is not None:
                val = _attr(rpr.find(_w("b")), "val")
                is_bold = val not in ("0", "false")
        styles_map[sid] = (font_name, size_pt, is_bold)

    return default_font, default_size, styles_map


def parse_docx(filename: str, content: bytes) -> ParsedDocument:
    """Parse a DOCX file's OOXML directly to uncover tables, text boxes, images, columns, headers, fonts, and colors."""
    try:
        zf = zipfile.ZipFile(io.BytesIO(content))
    except zipfile.BadZipFile as exc:
        raise ValueError("Uploaded .docx file is corrupted or not a valid Office Open XML archive.") from exc

    with zf:
        if "word/document.xml" not in zf.namelist():
            raise ValueError("Invalid .docx file: missing word/document.xml.")

        default_font, default_size, styles_map = _parse_styles(zf)
        doc_root = ET.fromstring(zf.read("word/document.xml"))

        # Check multi-column section properties (<w:cols w:num="2">)
        multi_col_pages: List[int] = []
        column_evidence: List[str] = []
        for cols in doc_root.findall(f".//{_w('cols')}"):
            num_str = _attr(cols, "num")
            if num_str and num_str.isdigit() and int(num_str) > 1:
                multi_col_pages.append(1)
                column_evidence.append(f"DOCX section defines {num_str} columns (<w:cols w:num=\"{num_str}\">)")

        # Check tables (<w:tbl>)
        tables = doc_root.findall(f".//{_w('tbl')}")
        tables_count = len(tables)
        table_snippets: List[str] = []
        for tbl in tables[:5]:
            tbl_text = " ".join(t.text for t in tbl.findall(f".//{_w('t')}") if t.text).strip()
            if tbl_text:
                table_snippets.append(tbl_text[:120])

        # Check text boxes (<w:txbxContent>, VML <v:textbox>, <wps:txbx>)
        txbx_nodes = (
            doc_root.findall(f".//{_w('txbxContent')}")
            + doc_root.findall(f".//{{{V_NS}}}textbox")
            + doc_root.findall(f".//{{{WPS_NS}}}txbx")
        )
        text_boxes_count = len(txbx_nodes)
        textbox_snippets: List[str] = []
        for tb in txbx_nodes[:5]:
            tb_text = " ".join(t.text for t in tb.findall(f".//{_w('t')}") if t.text).strip()
            if tb_text:
                textbox_snippets.append(tb_text[:120])

        # Check embedded images / drawings (<w:drawing> without textboxes, or <w:pict> with imagedata)
        real_drawings = [
            d
            for d in doc_root.findall(f".//{_w('drawing')}")
            if d.find(f".//{{{WPS_NS}}}txbx") is None and d.find(f".//{_w('txbxContent')}") is None
        ]
        real_picts = [
            p
            for p in doc_root.findall(f".//{_w('pict')}")
            if p.find(f".//{{{V_NS}}}imagedata") is not None
        ]
        media_files = [n for n in zf.namelist() if n.startswith("word/media/")]
        images_count = max(len(real_drawings) + len(real_picts), len(media_files))

        # Check background shading / fill colors (<w:shd>)
        decorative_elements_count = 0
        colors_found: List[str] = []
        for shd in doc_root.findall(f".//{_w('shd')}"):
            fill = (_attr(shd, "fill") or "").lower()
            if fill and fill not in ("auto", "ffffff", "none", "clear"):
                decorative_elements_count += 1
                colors_found.append(f"#{fill}")

        runs: List[TextRun] = []
        hidden_white_runs: List[str] = []
        body_lines: List[str] = []

        # Collect elements inside textboxes / tables so we can tag runs accurately
        textbox_text_ids = {id(t) for tb in txbx_nodes for t in tb.findall(f".//{_w('t')}")}
        table_text_ids = {id(t) for tbl in tables for t in tbl.findall(f".//{_w('t')}")}

        def extract_from_xml(root_elem: ET.Element, in_hf: bool = False) -> List[str]:
            extracted_lines: List[str] = []
            for p in root_elem.findall(f".//{_w('p')}"):
                p_style_el = p.find(f"{_w('pPr')}/{_w('pStyle')}")
                p_style_id = _attr(p_style_el, "val") if p_style_el is not None else None
                style_font, style_size, style_bold = styles_map.get(p_style_id or "", (None, None, False))

                # Check paragraph background shading
                p_shd = p.find(f"{_w('pPr')}/{_w('shd')}")
                p_bg_fill = (_attr(p_shd, "fill") or "").lower() if p_shd is not None else ""

                line_parts: List[str] = []
                for r in p.findall(f".//{_w('r')}"):
                    t_elems = r.findall(_w("t"))
                    if not t_elems:
                        continue
                    r_text = "".join(t.text or "" for t in t_elems)
                    if not r_text.strip():
                        if r_text:
                            line_parts.append(r_text)
                        continue
                    line_parts.append(r_text)

                    rpr = r.find(_w("rPr"))
                    r_font = style_font or default_font or "Calibri"
                    r_size = style_size or default_size or 11.0
                    r_bold = style_bold
                    r_italic = False
                    r_color = "#000000"

                    if rpr is not None:
                        rfonts = rpr.find(_w("rFonts"))
                        if rfonts is not None:
                            r_font = _attr(rfonts, "ascii") or _attr(rfonts, "hAnsi") or r_font
                        sz = rpr.find(_w("sz"))
                        if sz is not None and _attr(sz, "val"):
                            try:
                                r_size = float(_attr(sz, "val")) / 2.0
                            except ValueError:
                                pass
                        if rpr.find(_w("b")) is not None:
                            bval = _attr(rpr.find(_w("b")), "val")
                            r_bold = bval not in ("0", "false")
                        if rpr.find(_w("i")) is not None:
                            ival = _attr(rpr.find(_w("i")), "val")
                            r_italic = ival not in ("0", "false")
                        col = rpr.find(_w("color"))
                        if col is not None and _attr(col, "val"):
                            cval = _attr(col, "val")
                            if cval.lower() not in ("auto", ""):
                                r_color = f"#{cval.lower()}"
                                if _is_white_or_near_white(r_color):
                                    if not p_bg_fill or p_bg_fill in ("ffffff", "auto", "none"):
                                        hidden_white_runs.append(r_text.strip())
                                elif not _is_black_or_neutral_dark(r_color):
                                    colors_found.append(r_color)

                    in_tbx = any(id(t) in textbox_text_ids for t in t_elems)
                    in_tbl = any(id(t) in table_text_ids for t in t_elems)

                    runs.append(
                        TextRun(
                            text=r_text.strip(),
                            page=1,
                            font_name=r_font,
                            font_size_pt=r_size,
                            color_hex=r_color,
                            is_bold=r_bold,
                            is_italic=r_italic,
                            in_header_footer=in_hf,
                            in_table=in_tbl,
                            in_textbox=in_tbx,
                        )
                    )
                joined = "".join(line_parts).strip()
                if joined:
                    extracted_lines.append(joined)
            return extracted_lines

        body_elem = doc_root.find(_w("body"))
        if body_elem is not None:
            body_lines = extract_from_xml(body_elem, in_hf=False)

        # Parse headers and footers separately
        hf_lines: List[str] = []
        for name in sorted(zf.namelist()):
            if re.match(r"^word/(header|footer)\d*\.xml$", name):
                hf_root = ET.fromstring(zf.read(name))
                hf_lines.extend(extract_from_xml(hf_root, in_hf=True))

        # Estimate page count from explicit page breaks / rendered page breaks or word count
        explicit_breaks = len(doc_root.findall(f".//{_w('lastRenderedPageBreak')}")) + len(
            [br for br in doc_root.findall(f".//{_w('br')}") if _attr(br, "type") == "page"]
        )
        word_count = len(" ".join(body_lines).split())
        est_pages = max(1, explicit_breaks + 1) if explicit_breaks > 0 else max(1, (word_count + 475) // 500)

        raw_text = "\n".join(body_lines)
        unique_colors = sorted(set(colors_found))

        return ParsedDocument(
            filename=filename,
            file_type="docx",
            file_size_bytes=len(content),
            page_count=est_pages,
            raw_text=raw_text,
            lines=body_lines,
            runs=runs,
            pages=[PageMetrics(page_number=1, text_length=len(raw_text), images_count=images_count, detected_columns=2 if multi_col_pages else 1)],
            tables_count=tables_count,
            images_count=images_count,
            text_boxes_count=text_boxes_count,
            decorative_elements_count=decorative_elements_count,
            header_footer_text=" | ".join(hf_lines),
            hidden_white_text_runs=hidden_white_runs,
            colors_detected=unique_colors,
            is_scanned_pdf=False,
            multi_column_pages=sorted(set(multi_col_pages)),
            column_evidence=column_evidence,
            table_snippets=table_snippets,
            textbox_snippets=textbox_snippets,
        )
