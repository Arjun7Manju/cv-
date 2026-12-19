"""Deep PDF structural parser using pypdf stream & coordinate inspection."""

import io
import math
import re
from typing import Dict, List, Optional, Tuple
import pypdf

from .base import PageMetrics, ParsedDocument, TextRun


SUBSET_PREFIX_RE = re.compile(r"^[A-Z]{6}\+")


def _normalize_font_name(raw_font: Optional[str]) -> Tuple[str, bool, bool]:
    """Normalize PDF /BaseFont to clean family name plus bold/italic flags."""
    if not raw_font:
        return ("Unknown", False, False)
    cleaned = raw_font.lstrip("/")
    cleaned = SUBSET_PREFIX_RE.sub("", cleaned)

    lower = cleaned.lower()
    is_bold = any(tok in lower for tok in ("bold", "black", "heavy", "semibold", "demibold", "-bd", "medi"))
    is_italic = any(tok in lower for tok in ("italic", "oblique", "-it"))

    # Strip common style suffixes for family grouping
    family = re.sub(
        r"([-,_](Bold|Italic|Oblique|Regular|Medium|Light|SemiBold|DemiBold|Black|Heavy|MT|PSMT|PS|Std|Pro|Reg|Bd|It))+$",
        "",
        cleaned,
        flags=re.IGNORECASE,
    )
    # Handle merged PostScript names like TimesNewRomanPSMT, ArialMT, Calibri-Bold
    family_map = {
        "timesnewromanpsmt": "Times New Roman",
        "timesnewromanps": "Times New Roman",
        "timesnewroman": "Times New Roman",
        "times-roman": "Times New Roman",
        "times": "Times New Roman",
        "arialmt": "Arial",
        "arial": "Arial",
        "calibri": "Calibri",
        "cambria": "Cambria",
        "helvetica": "Helvetica",
        "georgia": "Georgia",
        "garamond": "Garamond",
        "verdana": "Verdana",
        "tahoma": "Tahoma",
        "trebuchetms": "Trebuchet MS",
        "segoeui": "Segoe UI",
        "liberationsans": "Liberation Sans",
        "liberationserif": "Liberation Serif",
        "dejavusans": "DejaVu Sans",
        "courier": "Courier",
        "couriernew": "Courier New",
        "lato": "Lato",
        "roboto": "Roboto",
        "opensans": "Open Sans",
        "inter": "Inter",
        "sourcesanspro": "Source Sans Pro",
        "montserrat": "Montserrat",
    }
    compact = re.sub(r"[\s\-_]+", "", family).lower()
    for key, pretty in family_map.items():
        if compact == key or compact.startswith(key):
            return (pretty, is_bold, is_italic)

    # Insert spaces in CamelCase if needed
    pretty = re.sub(r"(?<=[a-z])(?=[A-Z])", " ", family).strip() or cleaned
    return (pretty, is_bold, is_italic)


def _rgb_to_hex(r: float, g: float, b: float) -> str:
    ri = max(0, min(255, int(round(r * 255))))
    gi = max(0, min(255, int(round(g * 255))))
    bi = max(0, min(255, int(round(b * 255))))
    return f"#{ri:02x}{gi:02x}{bi:02x}"


def _cmyk_to_rgb(c: float, m: float, y: float, k: float) -> Tuple[float, float, float]:
    r = (1.0 - c) * (1.0 - k)
    g = (1.0 - m) * (1.0 - k)
    b = (1.0 - y) * (1.0 - k)
    return (r, g, b)


def _is_white_or_near_white(hex_color: str) -> bool:
    r = int(hex_color[1:3], 16)
    g = int(hex_color[3:5], 16)
    b = int(hex_color[5:7], 16)
    return r >= 242 and g >= 242 and b >= 242


def _is_black_or_neutral_dark(hex_color: str) -> bool:
    r = int(hex_color[1:3], 16)
    g = int(hex_color[3:5], 16)
    b = int(hex_color[5:7], 16)
    spread = max(r, g, b) - min(r, g, b)
    return spread <= 22 and max(r, g, b) <= 105


def _transform_point(cm: List[float], x: float, y: float) -> Tuple[float, float]:
    if not cm or len(cm) < 6:
        return (x, y)
    return (cm[0] * x + cm[2] * y + cm[4], cm[1] * x + cm[3] * y + cm[5])


def _detect_columns_on_page(
    runs: List[TextRun], page_width: float
) -> Tuple[int, List[str]]:
    """Detect true multi-column layouts using vertical overlap of horizontal clusters.

    Single-line header splits (e.g. Company on left, Dates on right) are normal
    single-column formatting and are NOT flagged unless >= 3 distinct Y bands
    contain multi-line left/right blocks separated by a real vertical gutter.
    """
    positioned = [
        r for r in runs if r.x0 is not None and r.y0 is not None and r.text.strip()
    ]
    if len(positioned) < 6:
        return (1, [])

    # Cluster runs into visual lines by y0 (within 3.5pt)
    positioned.sort(key=lambda r: (-r.y0, r.x0))
    y_bands: List[List[TextRun]] = []
    for run in positioned:
        if not y_bands or abs(y_bands[-1][0].y0 - run.y0) > 3.5:
            y_bands.append([run])
        else:
            y_bands[-1].append(run)

    split_bands = []
    for band in y_bands:
        if len(band) < 2:
            continue
        band_sorted = sorted(band, key=lambda r: r.x0)
        # Look for a substantial horizontal gap (> 28pt) between text runs
        for idx in range(len(band_sorted) - 1):
            left = band_sorted[idx]
            right = band_sorted[idx + 1]
            left_end = left.x1 if left.x1 is not None else left.x0 + 20
            gap = right.x0 - left_end
            if gap >= 28.0:
                left_text = " ".join(r.text.strip() for r in band_sorted[: idx + 1]).strip()
                right_text = " ".join(r.text.strip() for r in band_sorted[idx + 1 :]).strip()
                # Ignore typical single-column "Role/Company ... Jan 2022 - Present" or "City, ST" right-aligned metadata
                date_or_loc_like = bool(
                    re.search(
                        r"(?:19|20)\d{2}|present|current|jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec",
                        right_text,
                        re.IGNORECASE,
                    )
                    and len(right_text.split()) <= 5
                )
                if not date_or_loc_like and len(left_text) >= 4 and len(right_text) >= 4:
                    split_bands.append((left_text, right_text, round(gap, 1), round(left.y0, 1)))
                    break

    # Require >= 3 split content bands to confirm true multi-column layout
    if len(split_bands) >= 3:
        evidence = [
            f"Y={b[3]}pt: '{b[0][:32]}' | (gap {b[2]}pt) | '{b[1][:32]}'"
            for b in split_bands[:4]
        ]
        return (2, evidence)
    return (1, [])


def parse_pdf(filename: str, content: bytes) -> ParsedDocument:
    """Parse a PDF resume deeply: text stream, coordinates, fonts, colors, graphics, images."""
    reader = pypdf.PdfReader(io.BytesIO(content))
    if reader.is_encrypted:
        try:
            reader.decrypt("")
        except Exception as exc:
            raise ValueError("Uploaded PDF is password-protected/encrypted and cannot be parsed by ATS.") from exc

    all_runs: List[TextRun] = []
    pages_metrics: List[PageMetrics] = []
    page_texts: List[str] = []
    header_footer_fragments: List[str] = []
    hidden_white_runs: List[str] = []
    non_neutral_colors: List[str] = []
    total_images = 0
    total_tables_or_boxes = 0
    total_decorative = 0
    multi_col_pages: List[int] = []
    column_evidence: List[str] = []

    for page_idx, page in enumerate(reader.pages, start=1):
        media_box = page.mediabox
        page_w = float(media_box.width) if media_box else 612.0
        page_h = float(media_box.height) if media_box else 792.0

        # Track graphics state during extraction
        state = {
            "fill_hex": "#000000",
            "stroke_hex": "#000000",
            "stack": [],
            "path_points": [],
            "pending_rects": [],
            "filled_bg_rects": [],  # (x0, y0, x1, y1, hex)
            "h_rules": 0,
            "v_rules": 0,
            "boxes": 0,
            "filled_shapes": 0,
            "last_text_tm": None,
            "last_text_cm": None,
        }
        page_runs: List[TextRun] = []

        def visitor_operand_before(op, args, cm, tm):
            try:
                if op == b"q":
                    state["stack"].append((state["fill_hex"], state["stroke_hex"]))
                elif op == b"Q" and state["stack"]:
                    state["fill_hex"], state["stroke_hex"] = state["stack"].pop()
                elif op == b"rg" and len(args) >= 3:
                    state["fill_hex"] = _rgb_to_hex(float(args[0]), float(args[1]), float(args[2]))
                elif op == b"RG" and len(args) >= 3:
                    state["stroke_hex"] = _rgb_to_hex(float(args[0]), float(args[1]), float(args[2]))
                elif op == b"g" and len(args) >= 1:
                    v = float(args[0])
                    state["fill_hex"] = _rgb_to_hex(v, v, v)
                elif op == b"G" and len(args) >= 1:
                    v = float(args[0])
                    state["stroke_hex"] = _rgb_to_hex(v, v, v)
                elif op == b"k" and len(args) >= 4:
                    r, g, b = _cmyk_to_rgb(*(float(a) for a in args[:4]))
                    state["fill_hex"] = _rgb_to_hex(r, g, b)
                elif op == b"K" and len(args) >= 4:
                    r, g, b = _cmyk_to_rgb(*(float(a) for a in args[:4]))
                    state["stroke_hex"] = _rgb_to_hex(r, g, b)
                elif op in (b"scn", b"sc"):
                    nums = [float(a) for a in args if isinstance(a, (int, float))]
                    if len(nums) == 3:
                        state["fill_hex"] = _rgb_to_hex(*nums)
                    elif len(nums) == 1:
                        state["fill_hex"] = _rgb_to_hex(nums[0], nums[0], nums[0])
                    elif len(nums) == 4:
                        state["fill_hex"] = _rgb_to_hex(*_cmyk_to_rgb(*nums))
                elif op == b"re" and len(args) >= 4:
                    rx, ry, rw, rh = [float(a) for a in args[:4]]
                    px0, py0 = _transform_point(cm, rx, ry)
                    px1, py1 = _transform_point(cm, rx + rw, ry + rh)
                    x0, x1 = min(px0, px1), max(px0, px1)
                    y0, y1 = min(py0, py1), max(py0, py1)
                    state["pending_rects"].append((x0, y0, x1, y1))
                elif op in (b"m", b"l") and len(args) >= 2:
                    px, py = _transform_point(cm, float(args[0]), float(args[1]))
                    state["path_points"].append((op, px, py))
                elif op in (b"f", b"F", b"f*", b"B", b"B*", b"b", b"b*", b"S", b"s"):
                    is_fill = op in (b"f", b"F", b"f*", b"B", b"B*", b"b", b"b*")
                    for x0, y0, x1, y1 in state["pending_rects"]:
                        w = x1 - x0
                        h = y1 - y0
                        # Ignore full-page white background canvas
                        is_full_page = w > page_w * 0.88 and h > page_h * 0.88
                        if h <= 3.0 and w >= 40.0:
                            state["h_rules"] += 1
                        elif w <= 3.0 and h >= 20.0:
                            state["v_rules"] += 1
                        elif w >= 12.0 and h >= 12.0 and not (is_full_page and _is_white_or_near_white(state["fill_hex"])):
                            if is_fill and not _is_white_or_near_white(state["fill_hex"]):
                                state["filled_shapes"] += 1
                                state["filled_bg_rects"].append((x0, y0, x1, y1, state["fill_hex"]))
                                if not _is_black_or_neutral_dark(state["fill_hex"]):
                                    non_neutral_colors.append(state["fill_hex"])
                            else:
                                state["boxes"] += 1
                    # Also detect drawn line segments (m followed by l)
                    pts = state["path_points"]
                    for i in range(len(pts) - 1):
                        if pts[i][0] == b"m" and pts[i + 1][0] == b"l":
                            dx = abs(pts[i + 1][1] - pts[i][1])
                            dy = abs(pts[i + 1][2] - pts[i][2])
                            if dy <= 2.0 and dx >= 40.0:
                                state["h_rules"] += 1
                            elif dx <= 2.0 and dy >= 20.0:
                                state["v_rules"] += 1
                    state["pending_rects"].clear()
                    state["path_points"].clear()
                elif op == b"n":
                    state["pending_rects"].clear()
                    state["path_points"].clear()
                elif op in (b"Tj", b"TJ", b"'", b'"'):
                    state["last_text_tm"] = list(tm) if tm else None
                    state["last_text_cm"] = list(cm) if cm else None
            except Exception:
                pass

        def visitor_text(text, cm, tm, font_dict, font_size):
            if not text or not text.strip():
                return
            raw_font = None
            if font_dict and "/BaseFont" in font_dict:
                raw_font = str(font_dict["/BaseFont"])
            family, is_bold, is_italic = _normalize_font_name(raw_font)

            eff_tm = tm
            eff_cm = cm
            if (
                eff_tm
                and len(eff_tm) >= 6
                and eff_tm[4] == 0.0
                and eff_tm[5] == 0.0
                and state["last_text_tm"] is not None
            ):
                eff_tm = state["last_text_tm"]
                if state["last_text_cm"] is not None:
                    eff_cm = state["last_text_cm"]

            # Effective point size on page
            try:
                tm_scale = math.hypot(eff_tm[2], eff_tm[3]) or math.hypot(eff_tm[0], eff_tm[1]) or 1.0
                cm_scale = math.hypot(eff_cm[2], eff_cm[3]) or math.hypot(eff_cm[0], eff_cm[1]) or 1.0
                eff_size = round(abs(float(font_size) * tm_scale * cm_scale), 1)
            except Exception:
                eff_size = float(font_size) if font_size else 11.0

            tx = float(eff_tm[4]) if eff_tm and len(eff_tm) >= 6 else 0.0
            ty = float(eff_tm[5]) if eff_tm and len(eff_tm) >= 6 else 0.0
            x0, y0 = _transform_point(eff_cm, tx, ty)
            est_width = max(8.0, len(text.strip()) * eff_size * 0.48)
            x1 = x0 + est_width
            y1 = y0 + eff_size

            # Margin heuristic for header/footer trap (extreme top <22pt or bottom <22pt)
            in_margin_hf = y0 > (page_h - 22.0) or y0 < 22.0

            fill_hex = state["fill_hex"]
            # Check if white text is actually sitting on a dark filled banner vs hidden on white background
            if _is_white_or_near_white(fill_hex):
                on_dark_bg = any(
                    (bx0 - 4 <= x0 <= bx1 + 4 and by0 - 4 <= y0 <= by1 + 4)
                    for bx0, by0, bx1, by1, _ in state["filled_bg_rects"]
                )
                if not on_dark_bg:
                    hidden_white_runs.append(text.strip())
            elif not _is_black_or_neutral_dark(fill_hex):
                non_neutral_colors.append(fill_hex)

            run = TextRun(
                text=text.strip(),
                page=page_idx,
                x0=x0,
                y0=y0,
                x1=x1,
                y1=y1,
                font_name=family,
                font_size_pt=eff_size,
                color_hex=fill_hex,
                is_bold=is_bold,
                is_italic=is_italic,
                in_header_footer=in_margin_hf,
            )
            page_runs.append(run)
            if in_margin_hf:
                header_footer_fragments.append(text.strip())

        extracted = page.extract_text(
            visitor_operand_before=visitor_operand_before,
            visitor_text=visitor_text,
        ) or ""
        page_texts.append(extracted)

        # Embedded images on page
        try:
            img_count = len(page.images)
        except Exception:
            img_count = 0

        col_count, col_ev = _detect_columns_on_page(page_runs, page_w)
        if col_count > 1:
            multi_col_pages.append(page_idx)
            column_evidence.extend([f"Page {page_idx}: {e}" for e in col_ev])

        # Vertical rules + boxes indicate tables/grid structures (plain horizontal rules alone are fine)
        table_box_signals = state["boxes"] + (1 if state["v_rules"] >= 2 else 0)
        total_images += img_count
        total_tables_or_boxes += table_box_signals
        total_decorative += state["filled_shapes"]
        all_runs.extend(page_runs)

        pages_metrics.append(
            PageMetrics(
                page_number=page_idx,
                width_pt=page_w,
                height_pt=page_h,
                text_length=len(extracted.strip()),
                images_count=img_count,
                vector_boxes_count=state["boxes"],
                horizontal_rules_count=state["h_rules"],
                vertical_rules_count=state["v_rules"],
                filled_shapes_count=state["filled_shapes"],
                detected_columns=col_count,
                column_evidence=col_ev,
            )
        )

    raw_text = "\n".join(page_texts).strip()
    lines = [ln.strip() for ln in raw_text.splitlines() if ln.strip()]
    is_scanned = len(raw_text) < 80 and total_images > 0

    unique_colors = sorted(set(non_neutral_colors))

    return ParsedDocument(
        filename=filename,
        file_type="pdf",
        file_size_bytes=len(content),
        page_count=len(reader.pages),
        raw_text=raw_text,
        lines=lines,
        runs=all_runs,
        pages=pages_metrics,
        tables_count=total_tables_or_boxes,
        images_count=total_images,
        text_boxes_count=0,
        decorative_elements_count=total_decorative,
        header_footer_text=" | ".join(header_footer_fragments),
        hidden_white_text_runs=hidden_white_runs,
        colors_detected=unique_colors,
        is_scanned_pdf=is_scanned,
        multi_column_pages=multi_col_pages,
        column_evidence=column_evidence,
    )
