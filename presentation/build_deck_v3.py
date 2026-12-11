# ruff: noqa: E501
"""Generate Logistics_Operations_AI_Presentation_v3.pptx (15 slides, 16:9, Projector-First).

Distinct Logistics Operations visual theme (Warm Mist canvas, Deep Navy Ink, Logistics Coral,
Tech Indigo, Verified Emerald) with embedded PowerPoint Speaker Notes on every slide and 100%
verified project metrics. Presented cleanly as one cohesive system (20 core AI capabilities,
133 automated tests, PostgreSQL, zero training/fine-tuning claims).
"""

from __future__ import annotations

from pathlib import Path

from pptx import Presentation
from pptx.dml.color import RGBColor
from pptx.enum.shapes import MSO_SHAPE
from pptx.enum.text import MSO_ANCHOR, PP_ALIGN
from pptx.util import Inches, Pt

OUT_PATH = Path(__file__).resolve().parent / "Logistics_Operations_AI_Presentation_v3.pptx"
FONT_MAIN = "Segoe UI"
TOTAL_SLIDES = 15

# --- Distinct Logistics Operations Palette ---
C_BG = RGBColor(0xF8, 0xF9, 0xFB)
C_WHITE = RGBColor(0xFF, 0xFF, 0xFF)
C_NAVY = RGBColor(0x0F, 0x17, 0x2A)
C_SLATE_DARK = RGBColor(0x1E, 0x29, 0x3B)
C_BODY = RGBColor(0x33, 0x41, 0x55)
C_MUTED = RGBColor(0x64, 0x74, 0x8B)
C_BORDER = RGBColor(0xE2, 0xE8, 0xF0)

C_CORAL = RGBColor(0xEA, 0x58, 0x0C)
C_CORAL_SOFT = RGBColor(0xFF, 0xF7, 0xED)
C_INDIGO = RGBColor(0x25, 0x63, 0xEB)
C_INDIGO_SOFT = RGBColor(0xEF, 0xF6, 0xFF)
C_EMERALD = RGBColor(0x05, 0x96, 0x69)
C_EMERALD_SOFT = RGBColor(0xEC, 0xFD, 0xF5)
C_AMBER = RGBColor(0xD9, 0x77, 0x06)
C_AMBER_SOFT = RGBColor(0xFF, 0xFB, 0xEB)
C_RED = RGBColor(0xDC, 0x26, 0x26)
C_RED_SOFT = RGBColor(0xFE, 0xF2, 0xF2)
C_PURPLE = RGBColor(0x7C, 0x3A, 0xED)
C_PURPLE_SOFT = RGBColor(0xF5, 0xF3, 0xFF)
C_TEAL = RGBColor(0x0D, 0x94, 0x88)


def _set_bg(slide, color: RGBColor = C_BG) -> None:
    fill = slide.background.fill
    fill.solid()
    fill.fore_color.rgb = color


def _set_notes(slide, text: str) -> None:
    """Embed ready-to-read speaker notes directly into the PowerPoint slide notes pane."""
    notes_slide = slide.notes_slide
    tf = notes_slide.notes_text_frame
    tf.text = text.strip()


def _add_rect(
    slide,
    left: float,
    top: float,
    width: float,
    height: float,
    *,
    fill: RGBColor = C_WHITE,
    border: RGBColor | None = C_BORDER,
    border_pt: float = 1.0,
    rounded: bool = True,
):
    shape_type = MSO_SHAPE.ROUNDED_RECTANGLE if rounded else MSO_SHAPE.RECTANGLE
    shp = slide.shapes.add_shape(
        shape_type, Inches(left), Inches(top), Inches(width), Inches(height)
    )
    if rounded:
        shp.adjustments[0] = 0.06
    shp.fill.solid()
    shp.fill.fore_color.rgb = fill
    if border is not None:
        shp.line.color.rgb = border
        shp.line.width = Pt(border_pt)
    else:
        shp.line.fill.background()
    shp.shadow.inherit = False
    return shp


def _add_text(
    slide,
    left: float,
    top: float,
    width: float,
    height: float,
    text: str,
    *,
    size: float = 12.0,
    bold: bool = False,
    italic: bool = False,
    color: RGBColor = C_BODY,
    align: PP_ALIGN = PP_ALIGN.LEFT,
    valign: MSO_ANCHOR = MSO_ANCHOR.TOP,
):
    tb = slide.shapes.add_textbox(Inches(left), Inches(top), Inches(width), Inches(height))
    tf = tb.text_frame
    tf.word_wrap = True
    tf.vertical_anchor = valign
    tf.margin_left = Inches(0.03)
    tf.margin_right = Inches(0.03)
    tf.margin_top = Inches(0.02)
    tf.margin_bottom = Inches(0.02)
    p = tf.paragraphs[0]
    p.alignment = align
    r = p.add_run()
    r.text = text
    r.font.name = FONT_MAIN
    r.font.size = Pt(size)
    r.font.bold = bold
    r.font.italic = italic
    r.font.color.rgb = color
    return tb


def _add_bullets(
    slide,
    left: float,
    top: float,
    width: float,
    height: float,
    items: list[tuple[str, str] | str],
    *,
    size: float = 11.5,
    color: RGBColor = C_BODY,
    lead_color: RGBColor = C_NAVY,
    space_after: float = 5.0,
    bullet_char: str = "• ",
):
    tb = slide.shapes.add_textbox(Inches(left), Inches(top), Inches(width), Inches(height))
    tf = tb.text_frame
    tf.word_wrap = True
    tf.margin_left = Inches(0.03)
    tf.margin_right = Inches(0.03)
    tf.margin_top = Inches(0.02)
    tf.margin_bottom = Inches(0.02)
    for idx, item in enumerate(items):
        p = tf.paragraphs[0] if idx == 0 else tf.add_paragraph()
        p.space_after = Pt(space_after)
        p.line_spacing = 1.15
        if isinstance(item, tuple):
            lead, rest = item
            r0 = p.add_run()
            r0.text = bullet_char + lead
            r0.font.name = FONT_MAIN
            r0.font.size = Pt(size)
            r0.font.bold = True
            r0.font.color.rgb = lead_color
            if rest:
                r1 = p.add_run()
                r1.text = rest
                r1.font.name = FONT_MAIN
                r1.font.size = Pt(size)
                r1.font.color.rgb = color
        else:
            r = p.add_run()
            r.text = bullet_char + item
            r.font.name = FONT_MAIN
            r.font.size = Pt(size)
            r.font.color.rgb = color
    return tb


def _add_pill(
    slide,
    left: float,
    top: float,
    width: float,
    height: float,
    text: str,
    *,
    bg: RGBColor = C_CORAL_SOFT,
    fg: RGBColor = C_CORAL,
    size: float = 9.5,
):
    shp = slide.shapes.add_shape(
        MSO_SHAPE.ROUNDED_RECTANGLE, Inches(left), Inches(top), Inches(width), Inches(height)
    )
    shp.adjustments[0] = 0.5
    shp.fill.solid()
    shp.fill.fore_color.rgb = bg
    shp.line.fill.background()
    shp.shadow.inherit = False
    tf = shp.text_frame
    tf.word_wrap = False
    tf.vertical_anchor = MSO_ANCHOR.MIDDLE
    tf.margin_left = Inches(0.08)
    tf.margin_right = Inches(0.08)
    tf.margin_top = Inches(0.0)
    tf.margin_bottom = Inches(0.0)
    p = tf.paragraphs[0]
    p.alignment = PP_ALIGN.CENTER
    r = p.add_run()
    r.text = text
    r.font.name = FONT_MAIN
    r.font.size = Pt(size)
    r.font.bold = True
    r.font.color.rgb = fg
    return shp


def _add_top_card(
    slide,
    left: float,
    top: float,
    width: float,
    height: float,
    *,
    accent: RGBColor = C_CORAL,
    fill: RGBColor = C_WHITE,
    border: RGBColor = C_BORDER,
):
    _add_rect(
        slide, left, top, width, height, fill=fill, border=border, border_pt=1.0, rounded=True
    )
    _add_rect(slide, left + 0.08, top, width - 0.16, 0.06, fill=accent, border=None, rounded=False)


def _add_left_card(
    slide,
    left: float,
    top: float,
    width: float,
    height: float,
    *,
    accent: RGBColor = C_INDIGO,
    fill: RGBColor = C_WHITE,
    border: RGBColor = C_BORDER,
):
    _add_rect(
        slide, left, top, width, height, fill=fill, border=border, border_pt=1.0, rounded=True
    )
    _add_rect(slide, left, top + 0.08, 0.07, height - 0.16, fill=accent, border=None, rounded=False)


def _add_num_badge(slide, left: float, top: float, num_str: str, accent: RGBColor = C_CORAL):
    c = slide.shapes.add_shape(
        MSO_SHAPE.OVAL, Inches(left), Inches(top), Inches(0.36), Inches(0.36)
    )
    c.fill.solid()
    c.fill.fore_color.rgb = accent
    c.line.fill.background()
    c.shadow.inherit = False
    tf = c.text_frame
    tf.vertical_anchor = MSO_ANCHOR.MIDDLE
    tf.margin_left = tf.margin_right = tf.margin_top = tf.margin_bottom = Inches(0)
    p = tf.paragraphs[0]
    p.alignment = PP_ALIGN.CENTER
    r = p.add_run()
    r.text = num_str
    r.font.name = FONT_MAIN
    r.font.size = Pt(10.5)
    r.font.bold = True
    r.font.color.rgb = C_WHITE


def _add_arrow_right(
    slide,
    left: float,
    top: float,
    width: float = 0.28,
    height: float = 0.22,
    color: RGBColor = C_MUTED,
):
    arr = slide.shapes.add_shape(
        MSO_SHAPE.RIGHT_ARROW, Inches(left), Inches(top), Inches(width), Inches(height)
    )
    arr.fill.solid()
    arr.fill.fore_color.rgb = color
    arr.line.fill.background()
    arr.shadow.inherit = False


def _add_arrow_down(
    slide,
    left: float,
    top: float,
    width: float = 0.24,
    height: float = 0.24,
    color: RGBColor = C_CORAL,
):
    arr = slide.shapes.add_shape(
        MSO_SHAPE.DOWN_ARROW, Inches(left), Inches(top), Inches(width), Inches(height)
    )
    arr.fill.solid()
    arr.fill.fore_color.rgb = color
    arr.line.fill.background()
    arr.shadow.inherit = False


def _add_header(
    slide,
    slide_num: int,
    eyebrow: str,
    title: str,
    subtitle: str | None = None,
    *,
    eyebrow_color: RGBColor = C_CORAL,
    eyebrow_bg: RGBColor = C_CORAL_SOFT,
) -> None:
    _set_bg(slide, C_BG)
    pill_w = max(1.65, min(3.5, len(eyebrow) * 0.11 + 0.45))
    _add_pill(slide, 0.55, 0.26, pill_w, 0.27, eyebrow, bg=eyebrow_bg, fg=eyebrow_color, size=9.0)
    # Single-line crisp title (<= 66 chars at 20.5pt guarantees zero overlap with subtitle)
    _add_text(slide, 0.55, 0.56, 12.23, 0.42, title, size=20.5, bold=True, color=C_NAVY)
    if subtitle:
        _add_text(slide, 0.55, 1.02, 12.23, 0.28, subtitle, size=10.8, color=C_MUTED)
        line_y = 1.34
    else:
        line_y = 1.08
    _add_rect(slide, 0.55, line_y, 1.65, 0.04, fill=C_CORAL, border=None, rounded=False)
    _add_rect(slide, 2.24, line_y + 0.015, 10.54, 0.015, fill=C_BORDER, border=None, rounded=False)

    # Progress bar & subtle footer
    prog_w = 12.23 * (slide_num / TOTAL_SLIDES)
    _add_rect(slide, 0.55, 7.08, 12.23, 0.025, fill=C_BORDER, border=None, rounded=False)
    _add_rect(slide, 0.55, 7.08, prog_w, 0.025, fill=C_CORAL, border=None, rounded=False)
    _add_text(
        slide,
        0.55,
        7.14,
        9.5,
        0.26,
        "Logistics Operations System · Giai đoạn 2: Trợ lý AI & Agent có Kiểm soát (Academic Prototype)",
        size=8.8,
        color=C_MUTED,
    )
    _add_text(
        slide,
        11.55,
        7.14,
        1.23,
        0.26,
        f"{slide_num} / {TOTAL_SLIDES}",
        size=9.2,
        bold=True,
        color=C_SLATE_DARK,
        align=PP_ALIGN.RIGHT,
    )


def _add_table(
    slide,
    left: float,
    top: float,
    width: float,
    height: float,
    headers: list[str],
    rows: list[list[str]],
    col_widths: list[float],
    *,
    header_bg: RGBColor = C_NAVY,
    font_size: float = 10.2,
    header_size: float = 10.5,
    highlight_rows: dict[int, RGBColor] | None = None,
):
    tbl_shp = slide.shapes.add_table(
        len(rows) + 1, len(headers), Inches(left), Inches(top), Inches(width), Inches(height)
    )
    tbl = tbl_shp.table
    for idx, cw in enumerate(col_widths):
        tbl.columns[idx].width = Inches(cw)

    for c_idx, h_text in enumerate(headers):
        cell = tbl.cell(0, c_idx)
        cell.fill.solid()
        cell.fill.fore_color.rgb = header_bg
        cell.vertical_anchor = MSO_ANCHOR.MIDDLE
        cell.margin_left = Inches(0.08)
        cell.margin_right = Inches(0.08)
        cell.margin_top = Inches(0.04)
        cell.margin_bottom = Inches(0.04)
        p = cell.text_frame.paragraphs[0]
        r = p.add_run()
        r.text = h_text
        r.font.name = FONT_MAIN
        r.font.size = Pt(header_size)
        r.font.bold = True
        r.font.color.rgb = C_WHITE

    for r_idx, row_vals in enumerate(rows):
        row_bg = (
            highlight_rows[r_idx]
            if highlight_rows and r_idx in highlight_rows
            else (C_WHITE if r_idx % 2 == 0 else C_BG)
        )
        for c_idx, val in enumerate(row_vals):
            cell = tbl.cell(r_idx + 1, c_idx)
            cell.fill.solid()
            cell.fill.fore_color.rgb = row_bg
            cell.vertical_anchor = MSO_ANCHOR.MIDDLE
            cell.margin_left = Inches(0.08)
            cell.margin_right = Inches(0.08)
            cell.margin_top = Inches(0.04)
            cell.margin_bottom = Inches(0.04)
            p = cell.text_frame.paragraphs[0]
            r = p.add_run()
            r.text = val
            r.font.name = FONT_MAIN
            r.font.size = Pt(font_size)
            r.font.bold = c_idx == 0
            r.font.color.rgb = C_NAVY if c_idx == 0 else C_BODY
    return tbl


# ===========================================================================
# SLIDES 1 .. 15 (each with embedded PowerPoint Speaker Notes)
# ===========================================================================


def build_slide_01(prs: Presentation) -> None:
    slide = prs.slides.add_slide(prs.slide_layouts[6])
    _set_bg(slide, C_BG)

    _add_rect(slide, 0.0, 0.0, 13.333, 0.14, fill=C_CORAL, border=None, rounded=False)
    _add_rect(slide, 0.55, 0.55, 12.23, 3.85, fill=C_NAVY, border=None, rounded=True)
    _add_rect(slide, 0.55, 0.55, 0.16, 3.85, fill=C_CORAL, border=None, rounded=False)

    _add_pill(
        slide,
        0.95,
        0.88,
        3.95,
        0.34,
        "GIAI ĐOẠN 2 · AI ENHANCEMENT & AGENTS",
        bg=C_CORAL,
        fg=C_WHITE,
        size=10.0,
    )
    _add_text(
        slide,
        0.95,
        1.38,
        11.4,
        1.30,
        "Hệ thống Trợ lý AI & Agent có Kiểm soát\ncho Vận hành Logistics Doanh nghiệp",
        size=32.0,
        bold=True,
        color=C_WHITE,
    )
    _add_text(
        slide,
        0.95,
        2.78,
        11.2,
        0.75,
        "Kiến trúc lớp AI tách biệt (Loopback Gateway) · Gemini API + Hybrid RAG + Xử lý Tiếng Việt theo Quy tắc\nVận hành trên nền Phần mềm lõi Giai đoạn 1 (PostgreSQL) · Nguyên tắc A0/A1: AI gợi ý — Con người quyết định",
        size=13.0,
        color=RGBColor(0xCB, 0xD5, 0xE1),
    )
    _add_pill(
        slide,
        0.95,
        3.78,
        3.15,
        0.34,
        "Trạng thái: Academic Prototype",
        bg=C_SLATE_DARK,
        fg=RGBColor(0xFD, 0xBA, 0x74),
        size=10.0,
    )
    _add_pill(
        slide,
        4.25,
        3.78,
        4.10,
        0.34,
        "Dual-Backend: gemini-3.5-flash-lite + rule offline",
        bg=C_SLATE_DARK,
        fg=RGBColor(0x93, 0xC5, 0xFD),
        size=10.0,
    )

    kpis = [
        (
            "20",
            "Năng lực AI đã triển khai",
            "Phủ đủ 6 nhóm nghiệp vụ & 5 Agent WAA-01..05",
            C_CORAL,
        ),
        (
            "133 kiểm thử",
            "Kiểm thử tự động đạt chuẩn",
            "94 Phase 1 (unit/DB/race) + 39 Stage 2",
            C_EMERALD,
        ),
        (
            "0",
            "Quyền ghi trực tiếp DB lõi",
            "100% qua phê duyệt A1 + Idempotency + Audit",
            C_INDIGO,
        ),
        (
            "192 mẫu",
            "Holdout viết tay khóa SHA-256",
            "Đo kiểm trung thực kèm 95% Wilson CI",
            C_PURPLE,
        ),
    ]
    cw = 2.90
    gap = 0.21
    for i, (num, title, desc, accent) in enumerate(kpis):
        x = 0.55 + i * (cw + gap)
        _add_top_card(slide, x, 4.72, cw, 1.92, accent=accent)
        _add_text(slide, x + 0.16, 4.92, cw - 0.32, 0.58, num, size=25.0, bold=True, color=accent)
        _add_text(slide, x + 0.16, 5.56, cw - 0.32, 0.34, title, size=12.0, bold=True, color=C_NAVY)
        _add_text(slide, x + 0.16, 5.92, cw - 0.32, 0.58, desc, size=10.2, color=C_MUTED)

    _add_text(
        slide,
        0.55,
        6.92,
        12.23,
        0.32,
        "Kho mã nguồn: Logistics-Operations-System · Stack: Python 3.12 · FastAPI · PostgreSQL · Gemini API · Pydantic v2",
        size=10.0,
        color=C_MUTED,
        align=PP_ALIGN.CENTER,
    )

    _set_notes(
        slide,
        """Kính chào Quý Thầy/Cô và Hội đồng. Hôm nay em xin trình bày kết quả Giai đoạn 2 của đồ án: xây dựng Hệ thống Trợ lý AI và Agent có Kiểm soát cho Vận hành Logistics Doanh nghiệp.

Trong phạm vi buổi báo cáo hôm nay, phần mềm quản lý lõi ở Giai đoạn 1 được coi là nền tảng đã hoàn thiện sẵn trên PostgreSQL. Trọng tâm của em là cách tích hợp lớp AI — kết hợp Gemini API, Hybrid RAG và xử lý tiếng Việt theo quy tắc — sao cho hỗ trợ thực tế được nhân viên nhưng tuyệt đối an toàn.

Hệ thống hiện triển khai 20 năng lực AI (gồm trọn bộ 5 Agent từ WAA-01 đến WAA-05), vượt qua 133 kiểm thử tự động với 0 lỗi, giữ nguyên tắc 0 quyền ghi trực tiếp vào cơ sở dữ liệu lõi, và được đánh giá trung thực trên 192 mẫu holdout tiếng Việt viết tay khóa bằng mã băm SHA-256.

Trước hết, em xin điểm qua bài toán nghiệp vụ và 4 điểm nghẽn vận hành thực tế.""",
    )


def build_slide_02(prs: Presentation) -> None:
    slide = prs.slides.add_slide(prs.slide_layouts[6])
    _add_header(
        slide,
        2,
        "BÀI TOÁN & BỐI CẢNH",
        "Nền tảng Giai đoạn 1 & 4 Điểm nghẽn Vận hành cần AI hỗ trợ",
        "Coi Giai đoạn 1 là hệ thống gốc có sẵn (Vận tải · Thuê xe tự lái · Kho trung chuyển · 7 vai trò phân quyền).",
    )

    _add_left_card(slide, 0.55, 1.50, 12.23, 0.92, accent=C_NAVY, fill=C_WHITE)
    _add_text(
        slide,
        0.78,
        1.58,
        11.8,
        0.28,
        "Nền tảng Giai đoạn 1 có sẵn (PostgreSQL — 50 bảng · 32 triggers · 10 views · 0 thư viện AI)",
        size=12.4,
        bold=True,
        color=C_NAVY,
    )
    _add_text(
        slide,
        0.78,
        1.90,
        11.8,
        0.44,
        "Đã bảo vệ cứng ở tầng cơ sở dữ liệu: chặn trùng lịch xe dùng chung (EXCLUDE USING gist), chặn âm tồn kho (sổ cái bất biến trg_whs_post), chặn thu vượt công nợ (CHECK collected ≤ receivable), và lưu nhật ký kiểm toán bất biến (BR-17).",
        size=10.8,
        color=C_BODY,
    )

    cards = [
        (
            "01",
            "Tiếp nhận yêu cầu thủ công & thiếu dữ liệu",
            C_CORAL,
            [
                (
                    "Thực tế: ",
                    "Khách nhắn tự do qua Zalo/Email, thiếu dấu, viết tắt, trộn SĐT/CCCD và biển số xe.",
                ),
                (
                    "Giải pháp AI: ",
                    "Chuẩn hóa tiếng Việt, bóc tách trường tự động, che PII cục bộ, phát hiện trùng & sinh câu hỏi thiếu trường (SRI-01..05, WAA-01).",
                ),
            ],
        ),
        (
            "02",
            "Tra cứu chính sách công khai & SOP nhiều phiên bản",
            C_INDIGO,
            [
                (
                    "Thực tế: ",
                    "Khách hàng hỏi quy định liên tục; nhân viên dễ dùng nhầm SOP hết hiệu lực (v1.0) hoặc lộ tài liệu nội bộ.",
                ),
                (
                    "Giải pháp AI: ",
                    "Cổng tra cứu /policies (5 tài liệu công khai) + RAG phân quyền BR-18 & tự động loại tài liệu hết hiệu lực (OKA-01/02/04).",
                ),
            ],
        ),
        (
            "03",
            "Xử lý sự cố, khiếu nại & đề nghị thay đổi nhạy cảm",
            C_AMBER,
            [
                (
                    "Thực tế: ",
                    "Sự cố/khiếu nại có cảm xúc gay gắt, dễ hứa bồi thường sai quy định hoặc vi phạm luật khóa đơn/trùng lịch.",
                ),
                (
                    "Giải pháp AI: ",
                    "Đối chiếu sự thật từ DB & POD, chống hứa tiền, tính phụ phí bằng quy tắc VNĐ & chặn BR-15/BR-09 (WAA-02/03/04).",
                ),
            ],
        ),
        (
            "04",
            "Đối soát cuối ngày & theo dõi rủi ro phân tán",
            C_EMERALD,
            [
                (
                    "Thực tế: ",
                    "Cuối ngày Manager/Finance phải dò từng bảng đơn nợ quá hạn, lịch xe quay đầu gấp và phiếu kho ghi lùi.",
                ),
                (
                    "Giải pháp AI: ",
                    "Bản chụp đối soát chống trùng chia 5 bộ phận kèm nút mở thẳng dòng lỗi (WAA-05) & Hỏi đáp số liệu SQL thật (MAA-01/02).",
                ),
            ],
        ),
    ]
    cw, ch = 5.96, 2.06
    for idx, (num, heading, accent, bullets) in enumerate(cards):
        col = idx % 2
        row = idx // 2
        x = 0.55 + col * (cw + 0.31)
        y = 2.62 + row * (ch + 0.22)
        _add_top_card(slide, x, y, cw, ch, accent=accent)
        _add_num_badge(slide, x + 0.16, y + 0.20, num, accent=accent)
        _add_text(
            slide, x + 0.62, y + 0.22, cw - 0.78, 0.34, heading, size=12.8, bold=True, color=C_NAVY
        )
        _add_bullets(
            slide, x + 0.18, y + 0.66, cw - 0.36, ch - 0.74, bullets, size=10.8, space_after=6.0
        )

    _set_notes(
        slide,
        """Nền tảng Giai đoạn 1 của doanh nghiệp vận hành 3 dịch vụ dùng chung đội xe và kho: Vận tải hàng hóa, Cho thuê xe tải không tài xế và Kho trung chuyển. Tầng cơ sở dữ liệu PostgreSQL đã bảo vệ rất chặt các quy tắc nghiệp vụ như chống trùng lịch xe, chống âm tồn kho và chống thu vượt công nợ.

Tuy nhiên, trong vận hành hằng ngày, nhân sự vẫn vướng 4 điểm nghẽn tốn công sức nhất:
- Thứ nhất, khách hàng nhắn tin đặt dịch vụ rất lộn xộn, viết tắt, không dấu và trộn lẫn số điện thoại, căn cước, biển số xe.
- Thứ hai, khách hàng thường xuyên hỏi chính sách công khai, còn nhân viên nội bộ rất dễ tra nhầm quy trình phiên bản cũ đã hết hiệu lực.
- Thứ ba, khi phát sinh sự cố vận tải, khiếu nại gay gắt hay yêu cầu đổi đơn, nhân viên dễ bị áp lực cảm xúc dẫn đến hứa bồi thường sai quy định hoặc vi phạm luật khóa đơn.
- Và thứ tư, cuối ngày Manager và Finance phải mở nhiều màn hình để tự đối soát đơn nợ quá hạn, lịch xe quay đầu gấp và phiếu kho ghi lùi.

Lớp AI Giai đoạn 2 được thiết kế để giải quyết đúng 4 điểm nghẽn này mà không phá vỡ bất kỳ quy tắc lõi nào.""",
    )


def build_slide_03(prs: Presentation) -> None:
    slide = prs.slides.add_slide(prs.slide_layouts[6])
    _add_header(
        slide,
        3,
        "KIẾN TRÚC & GATEWAY",
        "Kiến trúc Tách biệt & AI Gateway Loopback (:8000 ↔ :8100)",
        "Trình duyệt chỉ giao tiếp Phase 1 (:8000); AI chạy môi trường ảo riêng, không kết nối trực tiếp PostgreSQL lõi.",
        eyebrow_color=C_INDIGO,
        eyebrow_bg=C_INDIGO_SOFT,
    )

    _add_rect(slide, 0.55, 2.55, 1.75, 1.25, fill=C_WHITE, border=C_SLATE_DARK, border_pt=1.5)
    _add_text(
        slide,
        0.63,
        2.75,
        1.59,
        0.35,
        "Trình duyệt",
        size=13.0,
        bold=True,
        color=C_NAVY,
        align=PP_ALIGN.CENTER,
    )
    _add_text(
        slide,
        0.63,
        3.12,
        1.59,
        0.55,
        "Web UI (:8000)\nKhách & 6 vai trò",
        size=10.2,
        color=C_MUTED,
        align=PP_ALIGN.CENTER,
    )

    _add_arrow_right(slide, 2.38, 3.06, 0.32, 0.22, C_INDIGO)

    _add_rect(slide, 2.78, 1.55, 2.75, 1.50, fill=C_INDIGO_SOFT, border=C_INDIGO, border_pt=1.8)
    _add_text(
        slide,
        2.90,
        1.68,
        2.51,
        0.34,
        "Phase 1 App (FastAPI)",
        size=13.5,
        bold=True,
        color=C_INDIGO,
        align=PP_ALIGN.CENTER,
    )
    _add_text(
        slide,
        2.90,
        2.05,
        2.51,
        0.90,
        "Cổng 8000 · .venv sạch (0 AI lib)\nPure-HTTP Proxy (/ui/ai/*)\nCấp Delegation JWT ≤ 60s\nLọc XSS nh3 · Fail-Closed 3s",
        size=10.0,
        color=C_SLATE_DARK,
        align=PP_ALIGN.CENTER,
    )

    _add_arrow_right(slide, 5.62, 2.18, 0.34, 0.22, C_NAVY)

    _add_rect(slide, 6.04, 1.55, 2.60, 1.50, fill=C_WHITE, border=C_RED, border_pt=1.6)
    _add_text(
        slide,
        6.14,
        1.68,
        2.40,
        0.34,
        "PostgreSQL (CSDL Lõi)",
        size=13.0,
        bold=True,
        color=C_NAVY,
        align=PP_ALIGN.CENTER,
    )
    _add_pill(
        slide,
        6.24,
        2.08,
        2.20,
        0.28,
        "AI KHÔNG kết nối trực tiếp",
        bg=C_RED_SOFT,
        fg=C_RED,
        size=9.2,
    )
    _add_text(
        slide,
        6.14,
        2.44,
        2.40,
        0.52,
        "50 bảng · 32 triggers · 10 views\napp_rw · app_ro_analytics",
        size=9.8,
        color=C_MUTED,
        align=PP_ALIGN.CENTER,
    )

    _add_arrow_down(slide, 3.98, 3.16, 0.26, 0.42, C_CORAL)
    _add_text(
        slide,
        4.32,
        3.16,
        3.60,
        0.48,
        "X-Delegation JWT (ký roles + feature_key + JTI)\nAPI chỉ-đọc (PHASE1_SERVICE_KEY · read:*)",
        size=9.4,
        bold=True,
        color=C_CORAL,
    )

    _add_rect(slide, 2.78, 3.72, 2.75, 1.75, fill=C_CORAL_SOFT, border=C_CORAL, border_pt=1.8)
    _add_text(
        slide,
        2.90,
        3.84,
        2.51,
        0.34,
        "AI Gateway (FastAPI)",
        size=13.5,
        bold=True,
        color=C_CORAL,
        align=PP_ALIGN.CENTER,
    )
    _add_text(
        slide,
        2.90,
        4.20,
        2.51,
        1.15,
        "127.0.0.1:8100 (Loopback-only)\nai_enhancement/.venv riêng\n100% route bắt buộc JWT\nPII Masker · RAG · Agents WAA",
        size=10.0,
        color=C_SLATE_DARK,
        align=PP_ALIGN.CENTER,
    )

    _add_arrow_right(slide, 5.62, 4.05, 0.34, 0.22, C_EMERALD)
    _add_arrow_right(slide, 5.62, 4.95, 0.34, 0.22, C_AMBER)

    _add_rect(slide, 6.04, 3.68, 2.60, 0.90, fill=C_EMERALD_SOFT, border=C_EMERALD, border_pt=1.4)
    _add_text(
        slide,
        6.14,
        3.76,
        2.40,
        0.30,
        "AI Database (SQLite WAL)",
        size=12.0,
        bold=True,
        color=C_EMERALD,
        align=PP_ALIGN.CENTER,
    )
    _add_text(
        slide,
        6.14,
        4.08,
        2.40,
        0.44,
        "13 bảng độc lập · Trace · JTI\nPending Actions · Cases · EOD",
        size=9.6,
        color=C_SLATE_DARK,
        align=PP_ALIGN.CENTER,
    )

    _add_rect(slide, 6.04, 4.70, 2.60, 0.80, fill=C_AMBER_SOFT, border=C_AMBER, border_pt=1.4)
    _add_text(
        slide,
        6.14,
        4.78,
        2.40,
        0.30,
        "Google Gemini Developer API",
        size=11.8,
        bold=True,
        color=C_AMBER,
        align=PP_ALIGN.CENTER,
    )
    _add_text(
        slide,
        6.14,
        5.10,
        2.40,
        0.34,
        "gemini-3.5-flash-lite + Failover",
        size=9.6,
        color=C_SLATE_DARK,
        align=PP_ALIGN.CENTER,
    )

    _add_top_card(slide, 8.92, 1.55, 3.86, 1.85, accent=C_AMBER)
    _add_text(
        slide,
        9.10,
        1.72,
        3.50,
        0.30,
        "Gói LLM mô-đun (ai_enhancement/llm/)",
        size=12.0,
        bold=True,
        color=C_NAVY,
    )
    _add_bullets(
        slide,
        9.10,
        2.06,
        3.50,
        1.25,
        [
            "4 module sạch: budget · schema · failover · client.",
            "Dual-Backend: gemini (Online) & rule (Offline 0 ms).",
            "Timeout 8s · attempts=1 · Multi-hop failover.",
        ],
        size=10.2,
        space_after=4.0,
    )

    _add_top_card(slide, 8.92, 3.58, 3.86, 1.92, accent=C_EMERALD)
    _add_text(
        slide,
        9.10,
        3.74,
        3.50,
        0.30,
        "13 Bảng trong AI Database (tách rời lõi)",
        size=12.0,
        bold=True,
        color=C_NAVY,
    )
    _add_bullets(
        slide,
        9.10,
        4.08,
        3.50,
        1.35,
        [
            (
                "Giám sát & An ninh: ",
                "ai_runs, ai_feedback, ai_jti_seen, ai_registry, ai_eval_runs, ai_outbox_offset.",
            ),
            ("Agent & HITL: ", "ai_pending_actions, ai_agent_runs, ai_agent_steps."),
            (
                "Hồ sơ nghiệp vụ AI: ",
                "ai_complaint_cases, ai_change_analyses, ai_eod_reconciliations, ai_eod_issues.",
            ),
        ],
        size=9.8,
        space_after=4.0,
    )

    _add_left_card(slide, 0.55, 5.76, 12.23, 1.08, accent=C_CORAL, fill=C_WHITE)
    _add_text(
        slide,
        0.78,
        5.88,
        11.8,
        0.28,
        "Bảo mật Ủy quyền Tức thì & Chống Truy cập Trực tiếp",
        size=12.2,
        bold=True,
        color=C_CORAL,
    )
    _add_text(
        slide,
        0.78,
        6.18,
        11.8,
        0.56,
        "Mọi truy cập thẳng vào http://127.0.0.1:8100 không có JWT đều nhận 401 missing_delegation. Quyền hiệu lực luôn bằng [vai trò sống của người dùng ∩ scope read:*]. Mỗi token có mã JTI dùng 1 lần (lưu < 1 ms) — tắt ai.enabled hoặc khóa tài khoản ở Phase 1 sẽ chặn AI ngay lập tức.",
        size=10.8,
        color=C_BODY,
    )

    _set_notes(
        slide,
        """Về kiến trúc, điểm quan trọng nhất em muốn nhấn mạnh là sự tách biệt hoàn toàn giữa Phần mềm lõi và Dịch vụ AI.

Như Quý Thầy/Cô thấy trên sơ đồ: Trình duyệt của người dùng chỉ bao giờ giao tiếp với App chính ở cổng 8000 — vốn chạy trong môi trường Python sạch, không cài bất kỳ thư viện AI nào. Còn AI Gateway ở cổng 8100 chạy trong môi trường ảo riêng, chỉ lắng nghe trên địa chỉ nội bộ loopback 127.0.0.1 và tuyệt đối không có kết nối trực tiếp tới cơ sở dữ liệu PostgreSQL lõi.

Mỗi khi cần AI hỗ trợ, App chính mới cấp một mã ủy quyền JWT sống tối đa 60 giây, trong đó ký cứng vai trò của người dùng và mã dùng một lần JTI để chống phát lại. Dữ liệu riêng của AI — như nhật ký chạy, bản nháp chờ duyệt, hồ sơ khiếu nại hay đối soát cuối ngày — được lưu tách rời trong 13 bảng của AI Database. Nếu có ai cố truy cập thẳng vào cổng 8100 mà không đi qua App chính, hệ thống lập tức chặn với lỗi 401.""",
    )


def build_slide_04(prs: Presentation) -> None:
    slide = prs.slides.add_slide(prs.slide_layouts[6])
    _add_header(
        slide,
        4,
        "PHẠM VI TRIỂN KHAI",
        "Bản đồ 20 Năng lực AI Đã Triển khai Theo 6 Nhóm Nghiệp vụ",
        "Phủ trọn từ Khách hàng công khai (/policies), 5 Agent nghiệp vụ (WAA-01 → WAA-05) đến Điều hành & Quản trị (MAA).",
    )

    cards = [
        (
            "1. Tiếp nhận & Chuẩn hóa (5)",
            "SRI-01..05 · Sales & Manager",
            C_CORAL,
            [
                "Chuẩn hóa tin nhắn tiếng Việt, bảo toàn mã & biển số (SRI-01).",
                "Phát hiện yêu cầu trùng lặp & phân loại 3 dịch vụ (SRI-02/03).",
                "Bóc tách trường tự động & sinh câu hỏi thiếu trường (SRI-04/05).",
            ],
        ),
        (
            "2. Tri thức & Chính sách (3)",
            "OKA-01/02/04 · Khách hàng & Nội bộ",
            C_INDIGO,
            [
                "Tra cứu 5 chính sách công khai (/policies) + chặn BR-18 (OKA-01).",
                "Tìm đúng SOP & biểu mẫu bản ACTIVE, bỏ bản cũ (OKA-02).",
                "Giải thích ngữ cảnh đơn hàng kèm trích dẫn nguyên văn (OKA-04).",
            ],
        ),
        (
            "3. Chứng từ & Quét Rủi ro (4)",
            "IDP-02/04 · PAD-04/05 · Vận hành",
            C_AMBER,
            [
                "Đối chiếu chứng từ pod.pdf, quá tải & lệch khối lượng (IDP-02).",
                "Tóm tắt sự cố khách quan & nhắc chứng từ hiện trường (IDP-04).",
                "Quét phiếu kho ghi lùi (PAD-04) & xe quay đầu < 60p (PAD-05).",
            ],
        ),
        (
            "4. Agent Tuyến đầu (3)",
            "WAA-01 · WAA-02 · WAA-03",
            C_PURPLE,
            [
                "WAA-01: Tiếp nhận tin nhắn lộn xộn, che PII & đề xuất bản nháp.",
                "WAA-02: Lập hồ sơ sự cố vận tải TPL-TRN-001, chống hứa bồi thường.",
                "WAA-03: Phân luồng khiếu nại 7 công cụ, đối chiếu pod.pdf & nháp lịch sự.",
            ],
        ),
        (
            "5. Agent Vận hành & Đối soát (2)",
            "WAA-04 · WAA-05 · Finance & MGR",
            C_TEAL,
            [
                "WAA-04: Quét toàn bộ đơn rủi ro, tính phụ phí VNĐ & duyệt gia hạn PAY-04.",
                "WAA-05: Đối soát cuối ngày 6 công cụ, chia 5 bộ phận, nút Xem chi tiết.",
                "100% dừng phê duyệt A1, ghi người xử lý & chống trùng idempotency.",
            ],
        ),
        (
            "6. Số liệu SQL & Quản trị (3)",
            "MAA-01 · MAA-02 · MAA-05 · MGR/ADM",
            C_EMERALD,
            [
                "Hỏi đáp KPI công nợ, doanh thu trực tiếp từ SQL thật (MAA-01).",
                "Bản tin tổng hợp tình trạng vận hành theo từng vai trò (MAA-02).",
                "Giám sát lượt chạy/độ trễ (MAA-05), đổi nóng Gemini & Kill Switch.",
            ],
        ),
    ]

    cw, ch = 3.86, 2.52
    gap_x, gap_y = 0.325, 0.22
    for idx, (c_title, role_badge, accent, bullets) in enumerate(cards):
        col, row = idx % 3, idx // 3
        x = 0.55 + col * (cw + gap_x)
        y = 1.50 + row * (ch + gap_y)
        _add_top_card(slide, x, y, cw, ch, accent=accent)
        _add_text(
            slide, x + 0.16, y + 0.14, cw - 0.32, 0.30, c_title, size=12.2, bold=True, color=C_NAVY
        )
        _add_pill(
            slide,
            x + 0.16,
            y + 0.48,
            cw - 0.32,
            0.25,
            role_badge,
            bg=C_BG,
            fg=accent,
            size=8.8,
        )
        _add_bullets(
            slide, x + 0.16, y + 0.82, cw - 0.32, ch - 0.90, bullets, size=9.8, space_after=5.0
        )

    _set_notes(
        slide,
        """Hệ thống triển khai trọn vẹn 20 năng lực AI phủ đều 6 nhóm nghiệp vụ cốt lõi cho cả khách hàng lẫn toàn bộ 6 vai trò nội bộ:

- Nhóm 1 gồm 5 năng lực SRI-01 đến SRI-05: chuẩn hóa tin nhắn tiếng Việt, cảnh báo hồ sơ trùng lặp, phân loại dịch vụ, bóc tách trường tự động và sinh câu hỏi bổ sung trường còn thiếu.
- Nhóm 2 gồm 3 năng lực tri thức OKA: cổng tra cứu 5 chính sách công khai cho khách hàng trên trang /policies có chặn lộ tài liệu nội bộ, tìm đúng quy trình bản hiệu lực mới nhất và giải thích ngữ cảnh đơn hàng.
- Nhóm 3 gồm 4 năng lực chứng từ và quét rủi ro IDP-02, IDP-04, PAD-04 và PAD-05: đối chiếu chứng từ giao nhận pod.pdf, tóm tắt sự cố chống hứa bồi thường, phát hiện phiếu kho ghi lùi và cảnh báo xe quay đầu gấp dưới 60 phút.
- Nhóm 4 và Nhóm 5 là trọn bộ 5 Workflow Agent từ WAA-01 đến WAA-05: bao quát toàn bộ quy trình tiếp nhận, sự cố, khiếu nại 7 công cụ, thay đổi đơn hàng và đối soát cuối ngày 6 công cụ.
- Cuối cùng là Nhóm 6 gồm MAA-01, MAA-02 và MAA-05 phục vụ hỏi đáp số liệu trực tiếp từ SQL, tổng hợp KPI theo vai trò và giám sát sức khỏe AI cho Quản lý và Quản trị viên.""",
    )


def build_slide_05(prs: Presentation) -> None:
    slide = prs.slides.add_slide(prs.slide_layouts[6])
    _add_header(
        slide,
        5,
        "XỬ LÝ NGÔN NGỮ & BẢO MẬT PII",
        "Chuẩn hóa Tiếng Việt, Vietnamese Tokenization & Che PII Cục bộ",
        "Toàn bộ bước tiền xử lý chạy cục bộ bằng quy tắc (vn_nlp.py & pii_masker.py) TRƯỚC KHI gửi dữ liệu ra LLM ngoài.",
    )

    tech_cards = [
        (
            "1",
            "Chuẩn hóa & Vietnamese Tokenization (vn_nlp.py)",
            C_CORAL,
            [
                (
                    "Unicode NFD + Bỏ dấu: ",
                    "Chuyển chữ thường, đ → d, tách mệnh đề đa ý (split_vietnamese_clauses).",
                ),
                (
                    "Word + Char 3-gram Subword: ",
                    "Lọc 31 từ dừng tiếng Việt + sinh 3-gram ký tự cho từ ≥ 4 chữ → bắt trúng từ viết tắt/thiếu dấu.",
                ),
                (
                    "Chuẩn hóa số liệu VN: ",
                    "Hiểu dấu chấm hàng nghìn (2.500 kg → 2500.0 kg), tự quy đổi tấn ↔ kg.",
                ),
            ],
        ),
        (
            "2",
            "Bảo toàn Định danh Nghiệp vụ & Che PII Cục bộ",
            C_INDIGO,
            [
                (
                    "Giữ nguyên 100%: ",
                    "Mã 6 chữ số (REQ/ORD/TRP/LOT/DOC-000001) và biển số xe (51D-100.01) không bao giờ bị làm hỏng.",
                ),
                (
                    "Che cục bộ trước LLM: ",
                    "Email → [EMAIL_1], SĐT → [PHONE_1], CCCD/CMND → [ID_1], Tên → [NAME_1], Địa chỉ → [ADDR_1], khóa API/JWT.",
                ),
            ],
        ),
        (
            "3",
            "Tường lửa Injection & Cảnh báo Mơ hồ — Không Đoán Bừa",
            C_EMERALD,
            [
                (
                    "30+ mẫu Safety Firewall: ",
                    "Chặn prompt injection tiếng Việt/Anh (đòi danh sách tài khoản, mật khẩu, bỏ qua phê duyệt) ngay trước khi gọi LLM.",
                ),
                (
                    "Ngưỡng tin cậy < 70%: ",
                    "Khi câu mơ hồ ('vài chục thùng', thiếu mã đơn), bật cảnh báo độ tin cậy thấp và hỏi lại khách hàng.",
                ),
            ],
        ),
    ]
    y = 1.50
    hs = [1.78, 1.66, 1.66]
    for (num, heading, accent, bullets), h in zip(tech_cards, hs, strict=True):
        _add_left_card(slide, 0.55, y, 7.10, h, accent=accent)
        _add_num_badge(slide, 0.76, y + 0.14, num, accent=accent)
        _add_text(slide, 1.22, y + 0.16, 6.28, 0.30, heading, size=12.4, bold=True, color=C_NAVY)
        _add_bullets(slide, 0.78, y + 0.54, 6.70, h - 0.60, bullets, size=10.3, space_after=4.0)
        y += h + 0.14

    _add_rect(slide, 7.92, 1.50, 4.86, 5.38, fill=C_SLATE_DARK, border=None, rounded=True)
    _add_pill(
        slide,
        8.14,
        1.68,
        3.05,
        0.30,
        "VÍ DỤ XỬ LÝ THỰC TẾ (WAA-01 / 03)",
        bg=C_CORAL,
        fg=C_WHITE,
        size=9.2,
    )

    _add_text(
        slide,
        8.14,
        2.08,
        4.42,
        0.24,
        "Đầu vào gốc (Raw Text từ khách hàng):",
        size=10.2,
        bold=True,
        color=RGBColor(0xFD, 0xBA, 0x74),
    )
    _add_rect(
        slide, 8.14, 2.36, 4.42, 1.05, fill=C_NAVY, border=RGBColor(0x33, 0x41, 0x55), border_pt=1.0
    )
    _add_text(
        slide,
        8.26,
        2.44,
        4.18,
        0.90,
        '"Lô LOT-000001 (ORD-000007) của anh Hùng CCCD 079090001234 SĐT 0909222333 cần chở 2.500 kg, ưu tiên xe 51D-100.01..."',
        size=10.0,
        italic=True,
        color=RGBColor(0xF1, 0xF5, 0xF9),
    )

    _add_arrow_down(slide, 10.22, 3.47, 0.24, 0.22, C_CORAL)

    _add_text(
        slide,
        8.14,
        3.72,
        4.42,
        0.24,
        "Sau che PII & bảo toàn mã (gửi ra LLM):",
        size=10.2,
        bold=True,
        color=RGBColor(0x6E, 0xE7, 0xB7),
    )
    _add_rect(slide, 8.14, 4.00, 4.42, 1.10, fill=C_NAVY, border=C_EMERALD, border_pt=1.2)
    _add_text(
        slide,
        8.26,
        4.08,
        4.18,
        0.95,
        '"Lô LOT-000001 (ORD-000007) của anh [NAME_1] CCCD [ID_1] SĐT [PHONE_1] cần chở 2.500 kg, ưu tiên xe 51D-100.01..."',
        size=10.0,
        color=RGBColor(0xD1, 0xFA, 0xE5),
    )

    _add_arrow_down(slide, 10.22, 5.16, 0.24, 0.22, C_AMBER)

    _add_rect(
        slide,
        8.14,
        5.44,
        4.42,
        1.26,
        fill=RGBColor(0x27, 0x35, 0x48),
        border=C_AMBER,
        border_pt=1.0,
    )
    _add_text(
        slide,
        8.26,
        5.51,
        4.18,
        0.24,
        "Kết quả trích xuất cục bộ đạt chuẩn:",
        size=10.2,
        bold=True,
        color=RGBColor(0xFC, 0xD3, 0x4D),
    )
    _add_text(
        slide,
        8.26,
        5.77,
        4.18,
        0.88,
        "• Mã bảo toàn 100%: LOT-000001, ORD-000007, 51D-100.01\n• Khối lượng chuẩn hóa: 2500.0 kg (xử lý dấu chấm hàng nghìn)\n• Dữ liệu nhạy cảm rò rỉ ra LLM / Trace: 0%",
        size=9.8,
        color=RGBColor(0xE2, 0xE8, 0xF0),
    )

    _set_notes(
        slide,
        """Để trả lời câu hỏi dữ liệu tiếng Việt được xử lý ra sao trước khi gọi LLM, em xây dựng trọn bộ tầng tiền xử lý cục bộ bằng Python kết hợp với Gemini API.

Cụ thể có 3 công đoạn chính:
- Thứ nhất là chuẩn hóa và tách từ tiếng Việt (Vietnamese Tokenization): văn bản được chuẩn hóa Unicode NFD, bỏ dấu, chuyển đ thành d, lọc 31 từ dừng tiếng Việt, rồi sinh thêm các đoạn 3 ký tự (char 3-gram) cho từ dài để nhận diện tốt ngay cả khi khách viết tắt hoặc thiếu dấu. Hệ thống cũng hiểu đúng dấu chấm hàng nghìn kiểu Việt Nam như 2.500 kg thành 2500.0 kg.
- Thứ hai là che thông tin cá nhân cục bộ trước khi gửi ra ngoài: như ví dụ ở khung màu tối bên phải, tên khách, số căn cước và số điện thoại đều được thay thành [NAME_1], [ID_1], [PHONE_1], nhưng mã nghiệp vụ LOT-000001, ORD-000007 và biển số 51D-100.01 được bảo toàn 100%.
- Thứ ba là tường lửa hơn 30 mẫu chặn Prompt Injection ngay từ cửa vào, cùng cơ chế cảnh báo khi độ tin cậy dưới 70% để AI không tự suy diễn.""",
    )


def build_slide_06(prs: Presentation) -> None:
    slide = prs.slides.add_slide(prs.slide_layouts[6])
    _add_header(
        slide,
        6,
        "CHUNKING, BĂM & HYBRID RAG",
        "Quy trình Chunking, Băm (Hashing) & Chỉ mục RAG Phân quyền",
        "Kết hợp Gemini API với Hybrid RAG theo quy tắc chuẩn xác, chống lộ tài liệu nội bộ (BR-18) và Hot-Rollback < 1 giây.",
        eyebrow_color=C_INDIGO,
        eyebrow_bg=C_INDIGO_SOFT,
    )

    steps = [
        (
            "1. Corpus 13 Tài liệu",
            "5 Public (POL-PUB-*)\n7 Nội bộ ACTIVE\n1 bản cũ SUPERSEDED",
            C_INDIGO,
        ),
        (
            "2. Chunking H2 (##)",
            "Cắt theo ranh giới ##\n38 Chunks tách biệt\nKhông trộn phiên bản",
            C_CORAL,
        ),
        (
            "3. MD5 Hashing 1024d",
            "Word + Char 3-gram\nBoost ×3.0 mã/luật\nlog1p(tf) + L2 Norm",
            C_PURPLE,
        ),
        (
            "4. SHA-256 & Rollback",
            "IndexBundle SHA-256\nactive_index.json\nHot-rollback < 1 giây",
            C_EMERALD,
        ),
        (
            "5. Lọc quyền & Ground",
            "Lọc RBAC trước truy hồi\nLoại bản hết hiệu lực\nTrích dẫn bắt buộc",
            C_AMBER,
        ),
    ]
    sw = 2.24
    gap = 0.255
    for idx, (st_title, st_body, accent) in enumerate(steps):
        x = 0.55 + idx * (sw + gap)
        _add_top_card(slide, x, 1.52, sw, 1.65, accent=accent)
        _add_text(
            slide, x + 0.12, 1.68, sw - 0.24, 0.34, st_title, size=11.4, bold=True, color=accent
        )
        _add_text(slide, x + 0.12, 2.06, sw - 0.24, 1.02, st_body, size=9.9, color=C_BODY)
        if idx < 4:
            _add_arrow_right(slide, x + sw + 0.03, 2.26, 0.19, 0.18, C_MUTED)

    _add_text(
        slide,
        0.55,
        3.38,
        6.20,
        0.30,
        "Thống kê Kho Tri thức Thực tế (business_docs/)",
        size=12.5,
        bold=True,
        color=C_NAVY,
    )
    _add_table(
        slide,
        0.55,
        3.72,
        6.35,
        2.35,
        ["Phân tầng quyền", "Số file", "Số Chunks", "Vai trò được đọc"],
        [
            ["public (ACTIVE)", "5 tài liệu", "15 chunks", "Khách (GST) + Toàn bộ nội bộ"],
            ["staff (ACTIVE)", "6 tài liệu", "21 chunks", "SAL, DSP, WHS, FIN, MGR, ADM"],
            ["mgr_admin (ACTIVE)", "1 tài liệu", "2 chunks", "Chỉ MGR & ADM (GUIDE-INT-001)"],
            ["SUPERSEDED (v1.0)", "1 tài liệu", "1 chunk", "Bị loại tự động (POL-TRN-001 v1.0)"],
        ],
        [1.75, 1.05, 1.10, 2.45],
        header_bg=C_NAVY,
        font_size=10.0,
        highlight_rows={3: C_RED_SOFT},
    )
    _add_text(
        slide,
        0.55,
        6.18,
        6.35,
        0.64,
        "Tổng cộng: 13 tệp Markdown → 38 chunks gắn đủ metadata (doc_id, version, status, access_level, section, char_offset).",
        size=10.2,
        bold=True,
        color=C_SLATE_DARK,
    )

    _add_top_card(slide, 7.15, 3.38, 5.63, 3.44, accent=C_EMERALD)
    _add_text(
        slide,
        7.35,
        3.56,
        5.23,
        0.32,
        "Cơ chế Truy hồi Lai & Chống Lộ Nội bộ (BR-18)",
        size=12.8,
        bold=True,
        color=C_NAVY,
    )
    _add_bullets(
        slide,
        7.35,
        3.96,
        5.23,
        2.70,
        [
            (
                "Lọc phân quyền trước truy hồi: ",
                "Khách (GST) chỉ tìm trên 15 chunks public; hỏi GUIDE-INT-001 → chặn cứng ngay lập tức, 0% rò rỉ.",
            ),
            (
                "Boost ×3.0 mã nghiệp vụ: ",
                "MD5 hashing 1024 chiều kết hợp so khớp từ vựng giúp bắt chuẩn mã POL-TRN-001, BR-09, SOP-WHS-001.",
            ),
            (
                "Chống trộn phiên bản: ",
                "Bộ kiểm tra phiên bản tự loại POL-TRN-001 v1.0 hết hiệu lực, chỉ trích dẫn v2.0 đang áp dụng.",
            ),
            (
                "Kết quả kiểm định (36 câu viết tay): ",
                "OKA-01 đạt 0.972 (từ chối đúng 1.000 vs baseline 0.000); OKA-02 đạt 0.909.",
            ),
        ],
        size=10.5,
        space_after=6.5,
    )

    _set_notes(
        slide,
        """Tiếp theo là công đoạn xây dựng kho tri thức RAG cho tra cứu chính sách và quy trình.

Kho tài liệu hiện gồm 13 tệp Markdown chia thành 3 tầng quyền rõ ràng: 5 tài liệu công khai cho khách hàng, 7 tài liệu nội bộ đang hiệu lực cho nhân viên và quản lý, cộng thêm 1 tài liệu phiên bản cũ đã hết hiệu lực để kiểm chứng khả năng lọc phiên bản.

Quá trình lập chỉ mục đi qua 5 bước:
1. Cắt đoạn (Chunking) theo đúng tiêu đề cấp 2 (##) thành 38 chunks tách biệt, tuyệt đối không trộn hai tài liệu hay hai phiên bản vào nhau.
2. Băm đặc trưng bằng MD5 (MD5 Feature Hashing) vào không gian 1024 chiều từ từ đơn và 3-gram ký tự, đồng thời nhân trọng số gấp 3 lần cho mã quy trình và mã luật như BR-09 hay POL-TRN-001, rồi chuẩn hóa L2 để tính Cosine Similarity.
3. Đóng gói chỉ mục kèm mã kiểm tra toàn vẹn SHA-256 và tệp con trỏ active_index.json, cho phép quay về phiên bản chỉ mục trước đó dưới 1 giây.
4. Khi truy vấn, hệ thống lọc phân quyền trước khi tìm kiếm: khách vãng lai chỉ được tìm trên 15 chunks công khai. Nếu cố hỏi tài liệu nội bộ, hệ thống chặn cứng với tỷ lệ rò rỉ bằng 0%.""",
    )


def build_slide_07(prs: Presentation) -> None:
    slide = prs.slides.add_slide(prs.slide_layouts[6])
    _add_header(
        slide,
        7,
        "CHỨC NĂNG AI (1 / 2)",
        "Cổng Khách hàng (/policies) & 3 Agent Tiếp nhận – Sự cố – Khiếu nại",
        "Triển khai 100% trên Web UI gọn sạch, văn phong nhã nhặn, minh bạch và luôn dừng chờ phê duyệt A1.",
    )

    items = [
        (
            "OKA-01 · Tra cứu Chính sách Khách hàng",
            "Khách công khai (GST) · /policies",
            C_INDIGO,
            [
                (
                    "Nghiệp vụ: ",
                    "Khách hỏi trực tiếp quy định vận tải, thuê xe tự lái, lưu kho, thanh toán từ 5 tài liệu công khai.",
                ),
                (
                    "Điểm nhấn: ",
                    "Hỗ trợ câu hỏi ghép nhiều ý; kèm thẻ trích dẫn bấm mở xem nguyên văn đối chiếu; chặn cứng BR-18 nếu hỏi SOP nội bộ.",
                ),
            ],
        ),
        (
            "WAA-01 · Tiếp nhận & Nháp Yêu cầu (REQ)",
            "Sales, Manager · /internal/ai Tab 1 & Dashboard",
            C_CORAL,
            [
                (
                    "Nghiệp vụ: ",
                    "Nhận tin nhắn lộn xộn → che PII cục bộ → chuẩn hóa → bóc tách trường → cảnh báo hồ sơ trùng REQ-000004.",
                ),
                (
                    "Điểm nhấn: ",
                    "Tạo bản nháp REQ hoặc nhật ký làm rõ thiếu trường, gợi ý phản hồi khách lịch sự; dừng A1 chờ Sales xác nhận.",
                ),
            ],
        ),
        (
            "WAA-02 · Hỗ trợ Xử lý Sự cố Vận tải",
            "Dispatcher, Manager · /internal/ai Tab 2 & Chuyến đi",
            C_AMBER,
            [
                (
                    "Nghiệp vụ: ",
                    "Truy xuất POL-TRN-001 v2.0 (bỏ v1.0), liệt kê chứng từ thiếu (ảnh, biên bản, POD) và lập nháp báo cáo TPL-TRN-001.",
                ),
                (
                    "Điểm nhấn: ",
                    "Chặn hứa bồi thường 100%; ca nghiêm trọng (tai nạn CSGT/mất hàng) yêu cầu Manager xem xét & xử lý (DSP bị 403).",
                ),
            ],
        ),
        (
            "WAA-03 · Tiếp nhận & Phân luồng Khiếu nại",
            "5 Vai trò Vận hành · /internal/ai Tab 3",
            C_PURPLE,
            [
                (
                    "Nghiệp vụ: ",
                    "Chuỗi 7 công cụ tự che PII, đối chiếu DB & pod.pdf (chứng minh ORD-000001 giao ĐÚNG HẠN); cảm xúc gay gắt KHÔNG quyết định đúng/sai.",
                ),
                (
                    "Điểm nhấn: ",
                    "Che sạch CCCD/SĐT; ca đòi bồi thường/pháp lý yêu cầu Manager xử lý; soạn phản hồi nhã nhặn lưu nhật ký liên hệ (0 tự gửi ngoài).",
                ),
            ],
        ),
    ]
    cw, ch = 5.96, 2.56
    for idx, (title, role, accent, bullets) in enumerate(items):
        col, row = idx % 2, idx // 2
        x = 0.55 + col * (cw + 0.31)
        y = 1.50 + row * (ch + 0.22)
        _add_top_card(slide, x, y, cw, ch, accent=accent)
        _add_text(
            slide, x + 0.18, y + 0.16, cw - 0.36, 0.32, title, size=13.0, bold=True, color=C_NAVY
        )
        _add_pill(
            slide,
            x + 0.18,
            y + 0.52,
            min(4.3, len(role) * 0.095 + 0.4),
            0.26,
            role,
            bg=C_BG,
            fg=accent,
            size=9.0,
        )
        _add_bullets(
            slide, x + 0.18, y + 0.88, cw - 0.36, ch - 0.96, bullets, size=10.6, space_after=6.0
        )

    _set_notes(
        slide,
        """Đi vào các chức năng AI cụ thể trên giao diện Web, ở trang đầu tiên là 4 năng lực tuyến đầu giao tiếp với khách hàng và xử lý sự cố:
- Với Khách hàng công khai trên trang /policies, trợ lý OKA-01 trả lời ngay các câu hỏi chính sách — kể cả câu hỏi ghép nhiều ý — kèm thẻ trích dẫn để khách bấm mở xem nguyên văn quy định.
- Với Sales, WAA-01 phân tích tin nhắn tự do, cảnh báo hồ sơ trùng lặp như REQ-000004, kiểm tra trường còn thiếu và soạn sẵn bản nháp yêu cầu chờ nhân viên xác nhận.
- Với Điều phối viên, WAA-02 tra đúng quy trình sự cố phiên bản mới nhất v2.0, nhắc các chứng từ hiện trường còn thiếu và chặn tuyệt đối việc hứa bồi thường; riêng ca nghiêm trọng như va chạm cần CSGT hay mất hàng sẽ yêu cầu Manager xem xét và xử lý.
- Và với WAA-03 Phân luồng Khiếu nại, AI tách bạch hoàn toàn cảm xúc và sự thật: dù khách nhắn rất gay gắt tố giao trễ, AI vẫn đối chiếu dữ liệu vận hành và chứng từ pod.pdf để chứng minh đơn giao đúng hạn, sau đó soạn phản hồi nhã nhặn, trấn an khách chờ kết quả và chuyển Manager duyệt — tuyệt đối không tự gửi email ra ngoài.""",
    )


def build_slide_08(prs: Presentation) -> None:
    slide = prs.slides.add_slide(prs.slide_layouts[6])
    _add_header(
        slide,
        8,
        "CHỨC NĂNG AI (2 / 2)",
        "Thay đổi Đơn (WAA-04), Đối soát (WAA-05), Chứng từ & Số liệu",
        "Mọi phép tính tiền VNĐ và chỉ số điều hành đều lấy từ quy tắc chuẩn & SQL Phase 1 — không để LLM tự tính toán.",
    )

    items = [
        (
            "WAA-04 · Quét Rủi ro & Phân tích Thay đổi Đơn",
            "5 Vai trò Vận hành · /internal/ai Tab 4",
            C_CORAL,
            [
                (
                    "Quét chủ động (4A): ",
                    "Tự phát hiện 4 đơn rủi ro thật trong DB (ORD-000010 & ORD-000001 quá hạn, ORD-000011/TRP-000005 quay đầu 30p, ORD-000003 đã có phụ phí phát sinh).",
                ),
                (
                    "Phân tích & Khuyến nghị Staff: ",
                    "4B tính phụ phí 100% từ quy tắc VNĐ (+700k · MGR duyệt SAL-08); 4D gia hạn hạn thanh toán (Finance duyệt PAY-04 vào DB thật); 4C chặn cứng BR-15/BR-09.",
                ),
            ],
        ),
        (
            "WAA-05 · Đối soát Cuối ngày (Idempotency)",
            "6 Vai trò Nội bộ · /internal/ai Tab 5",
            C_EMERALD,
            [
                (
                    "Bản chụp 6 công cụ: ",
                    "Gắn rule_version=EOD-RULE-v2.0, kiểm tra toàn vẹn sổ cái/công nợ/lịch xe và phân bổ ngoại lệ thực tế về đúng 5 bộ phận (FIN, DSP, WHS, SAL, MGR/ADM).",
                ),
                (
                    "Tương tác & Chống trùng: ",
                    "Nút 'Xem chi tiết' nhảy thẳng đến đúng dòng tô sáng; đóng mục hiện rõ người xử lý + ghi Audit Log; chạy lại giữ nguyên trạng thái đóng.",
                ),
            ],
        ),
        (
            "IDP-02 / IDP-04 · Chứng từ & Tóm tắt Sự cố",
            "Dispatcher, Sales, Manager · Dashboard & Tab 6",
            C_INDIGO,
            [
                (
                    "Đối chiếu chứng từ thật: ",
                    "Đọc tệp PDF đính kèm (pod.pdf) qua API /attachments có kiểm quyền; bắt thiếu POD, quá tải xe, lệch khối lượng > 25%, công-tơ-mét giật lùi.",
                ),
                (
                    "Tóm tắt khách quan: ",
                    "Hiển thị Kết luận nhanh cho từng chuyến/đơn ngay trên Dashboard; không tạo cảnh báo sự cố giả trên chuyến đã hoàn thành đúng quy trình.",
                ),
            ],
        ),
        (
            "MAA-01 / 02 / 05 · Số liệu SQL & Giám sát AI",
            "Manager, Admin & Nội bộ · Dashboard & Tab 6",
            C_PURPLE,
            [
                (
                    "Số liệu SQL thật (MAA-01/02): ",
                    "100% KPI phải thu, đã thu, còn nợ, số đơn quá hạn lấy trực tiếp từ SQL /api/v1/metrics & /dashboard.",
                ),
                (
                    "Giám sát AI (MAA-05): ",
                    "Thống kê tổng lượt chạy, tỷ lệ lỗi/fallback, độ trễ p95 theo từng tính năng; Admin xem riêng phạm vi quản trị trên Tab 6.",
                ),
            ],
        ),
    ]
    cw, ch = 5.96, 2.56
    for idx, (title, role, accent, bullets) in enumerate(items):
        col, row = idx % 2, idx // 2
        x = 0.55 + col * (cw + 0.31)
        y = 1.50 + row * (ch + 0.22)
        _add_top_card(slide, x, y, cw, ch, accent=accent)
        _add_text(
            slide, x + 0.18, y + 0.16, cw - 0.36, 0.32, title, size=13.0, bold=True, color=C_NAVY
        )
        _add_pill(
            slide,
            x + 0.18,
            y + 0.52,
            min(4.3, len(role) * 0.095 + 0.4),
            0.26,
            role,
            bg=C_BG,
            fg=accent,
            size=9.0,
        )
        _add_bullets(
            slide, x + 0.18, y + 0.88, cw - 0.36, ch - 0.96, bullets, size=10.5, space_after=6.0
        )

    _set_notes(
        slide,
        """Nhóm thứ hai là 4 năng lực hỗ trợ vận hành, tài chính và đối soát:
- WAA-04 vừa có chế độ quét chủ động toàn bộ đơn hàng — phát hiện ngay 4 đơn rủi ro thật như đơn quá hạn công nợ, chuyến quay đầu sát giờ 30 phút hay đơn đã có phụ phí phát sinh — vừa phân tích từng đề nghị thay đổi và đưa ra khuyến nghị hướng xử lý cụ thể cho nhân viên. Mọi phép tính phụ phí đều chạy 100% bằng quy tắc số nguyên VNĐ; ca gia hạn hạn thanh toán chuyển đúng quyền cho Finance duyệt cập nhật vào cơ sở dữ liệu thật; còn các yêu cầu phạm luật như hủy đơn đã hoàn thành hay dời giờ đè lịch xe bị chặn cứng ngay.
- WAA-05 Đối soát cuối ngày tạo bản chụp chuẩn, chia ngoại lệ thực tế về đúng 5 bộ phận, cho phép bấm mở thẳng tới dòng dữ liệu đang tô sáng, và chạy lại nhiều lần không bao giờ tạo trùng nhờ cơ chế idempotency.
- Bên cạnh đó, IDP-02 và IDP-04 kiểm tra chứng từ đính kèm pod.pdf ngay trên từng chuyến đi, còn MAA-01, MAA-02 và MAA-05 truy vấn số liệu trực tiếp từ SQL và giám sát sức khỏe AI theo thời gian thực.""",
    )


def build_slide_09(prs: Presentation) -> None:
    slide = prs.slides.add_slide(prs.slide_layouts[6])
    _add_header(
        slide,
        9,
        "KIẾN TRÚC WORKFLOW AGENT",
        "Điều phối Agent (WAA-01 → WAA-05) & Chống Thao tác Đồng thời",
        "Mọi Agent đều chạy qua Orchestrator giới hạn bước, kiểm định JSON Schema, lưu Trace và khóa chống tranh chấp dữ liệu.",
        eyebrow_color=C_PURPLE,
        eyebrow_bg=C_PURPLE_SOFT,
    )

    # Left: Bounded Workflow Orchestrator architecture
    _add_top_card(slide, 0.55, 1.50, 5.95, 4.16, accent=C_CORAL)
    _add_pill(
        slide,
        0.75,
        1.68,
        2.95,
        0.28,
        "BỘ ĐIỀU PHỐI AGENT CÓ BIÊN CỨNG",
        bg=C_CORAL_SOFT,
        fg=C_CORAL,
        size=9.2,
    )
    _add_text(
        slide,
        0.75,
        2.04,
        5.55,
        0.34,
        "Orchestrator · Tool Dispatcher · Agent Trace",
        size=13.8,
        bold=True,
        color=C_NAVY,
    )
    _add_bullets(
        slide,
        0.75,
        2.46,
        5.55,
        3.05,
        [
            (
                "Trần bước & Ngân sách cứng: ",
                "Mỗi workflow giới hạn tối đa 6–10 bước (max_steps), tối đa 2 lần thử lại và cache kết quả tool tránh gọi lặp.",
            ),
            (
                "Tool Dispatcher kiểm JSON Schema: ",
                "Mọi tham số gọi công cụ đều qua kiểm định Draft 2020-12 + danh sách công cụ cho phép theo đúng vai trò.",
            ),
            (
                "Điểm dừng A1 bắt buộc: ",
                "Không bao giờ tự ghi Phase 1 — luôn sinh bản nháp pending_action chờ đúng vai trò (MGR/FIN/SAL/DSP) duyệt.",
            ),
            (
                "Nhật ký Agent Execution Trace: ",
                "Lưu chi tiết từng bước vào ai_agent_runs & ai_agent_steps (đã che PII); hiển thị thu gọn riêng cho Manager & Admin.",
            ),
        ],
        size=10.6,
        space_after=6.5,
    )

    # Right: Concurrency & Duplicate Prevention across Phase 1 + AI
    _add_top_card(slide, 6.83, 1.50, 5.95, 4.16, accent=C_INDIGO)
    _add_pill(
        slide,
        7.03,
        1.68,
        3.25,
        0.28,
        "CHỐNG TRÙNG LẶP & THAO TÁC ĐỒNG THỜI",
        bg=C_INDIGO_SOFT,
        fg=C_INDIGO,
        size=9.2,
    )
    _add_text(
        slide,
        7.03,
        2.04,
        5.55,
        0.34,
        "Khi 2 nhân viên cùng thao tác 1 đơn hàng / bản nháp",
        size=13.5,
        bold=True,
        color=C_NAVY,
    )
    _add_bullets(
        slide,
        7.03,
        2.46,
        5.55,
        3.05,
        [
            (
                "Phê duyệt AI nguyên tử (Atomic SQL): ",
                "UPDATE ... WHERE status='PENDING' — kiểm chứng đua 8 luồng song song: đúng 1 người thắng, 7 luồng nhận idempotency.",
            ),
            (
                "Chống bấm đúp & Retry (Idempotency-Key): ",
                "Khóa pg_advisory_xact_lock + ràng buộc UNIQUE đảm bảo gửi lại cùng key không tạo bản ghi trùng.",
            ),
            (
                "Sửa đè cùng 1 đơn (Optimistic Lock): ",
                "Kiểm tra cột version trả HTTP 409 khi dữ liệu cũ, buộc tải lại — không mất sửa đổi của người trước.",
            ),
            (
                "Khóa cứng ở PostgreSQL: ",
                "SELECT FOR UPDATE + EXCLUDE USING gist (lịch xe) + CHECK (tiền & tồn kho) chặn mọi tranh chấp mức DB.",
            ),
        ],
        size=10.6,
        space_after=6.5,
    )

    # Bottom takeaway bar
    _add_rect(slide, 0.55, 5.84, 12.23, 1.00, fill=C_NAVY, border=None, rounded=True)
    _add_text(
        slide,
        0.80,
        5.96,
        11.73,
        0.28,
        "Giá trị thực tế của kiến trúc Agent có kiểm soát:",
        size=11.8,
        bold=True,
        color=RGBColor(0xFD, 0xBA, 0x74),
    )
    _add_text(
        slide,
        0.80,
        6.26,
        11.73,
        0.50,
        "• Mỗi Agent kết hợp nhiều bước đọc API, tra cứu RAG, kiểm tra luật nghiệp vụ và đề xuất hành động — không phải gọi LLM trả lời rời rạc.\n"
        "• Dù nhiều nhân viên mở cùng một hồ sơ hay bấm duyệt đồng thời trên nhiều tab, dữ liệu vận hành và công nợ luôn nhất quán tuyệt đối.",
        size=10.4,
        color=RGBColor(0xE2, 0xE8, 0xF0),
    )

    _set_notes(
        slide,
        """Ở slide này, em trình bày rõ cách 5 Agent từ WAA-01 đến WAA-05 được điều phối bên trong và cách hệ thống xử lý tình huống nhiều nhân viên thao tác cùng lúc.

Ở cột bên trái, mỗi Agent không phải là một câu gọi LLM đơn lẻ mà chạy qua Bộ điều phối có biên cứng: giới hạn tối đa 6 đến 10 bước, mọi công cụ gọi ra đều qua kiểm định JSON Schema và kiểm quyền theo vai trò, dừng bắt buộc ở bản nháp pending_action, và ghi lại toàn bộ từng bước thực thi vào Agent Execution Trace để Manager và Admin có thể mở xem lại.

Ở cột bên phải là bài toán thực tế rất hay gặp: nếu hai nhân viên cùng thao tác trên một đơn hàng hoặc cùng bấm Phê duyệt một bản nháp AI thì sao?
- Ở tầng AI, lệnh chốt dùng câu lệnh SQL nguyên tử chỉ cập nhật khi trạng thái đang PENDING — đã kiểm thử đua 8 luồng đồng thời, chỉ đúng 1 luồng thành công.
- Ở tầng Phần mềm lõi, hệ thống kết hợp Idempotency-Key kèm khóa giao dịch chống bấm đúp, kiểm tra cột version trả lỗi 409 nếu có người vừa sửa trước, và các ràng buộc cứng trong PostgreSQL cho lịch xe, tồn kho và thu tiền.""",
    )


def build_slide_10(prs: Presentation) -> None:
    slide = prs.slides.add_slide(prs.slide_layouts[6])
    _add_header(
        slide,
        10,
        "THỰC NGHIỆM CHỌN MODEL LLM",
        "Đo đạc Thực nghiệm 12 Model Gemini & Chọn Model 'Chuẩn'",
        "Quét thực tế 21 model trên API key sống, tắt retry ngầm (attempts=1) để đo độ trễ thật & độ ổn định phản hồi.",
        eyebrow_color=C_AMBER,
        eyebrow_bg=C_AMBER_SOFT,
    )

    _add_table(
        slide,
        0.55,
        1.50,
        7.55,
        4.12,
        ["Model Gemini (đo thực tế)", "1-Token", "Độ trễ", "JSON / Tool", "Chẩn đoán thực nghiệm"],
        [
            [
                "gemini-3.5-flash-lite ★",
                "OK",
                "886.8 ms",
                "OK",
                "CHỌN MẶC ĐỊNH — Nhanh nhất, ổn định cao",
            ],
            [
                "gemini-3.5-flash",
                "OK",
                "1,125.8 ms",
                "OK",
                "Dự phòng Hop 1 (+27% độ trễ so với lite)",
            ],
            [
                "gemini-3.6-flash",
                "OK",
                "1,216.6 ms",
                "OK",
                "Dự phòng Hop 2 (+37% độ trễ so với lite)",
            ],
            [
                "gemini-4-hydrogen / omni",
                "FAIL",
                "124–304 ms",
                "—",
                "HTTP 429 RESOURCE_EXHAUSTED (hết quota)",
            ],
            [
                "gemini-3.1 / 3.7 / 3.8",
                "FAIL",
                "961–2,779 ms",
                "—",
                "HTTP 503 UNAVAILABLE (quá tải cao điểm)",
            ],
            [
                "gemini-2.5-* / 2.0-flash",
                "FAIL",
                "106–207 ms",
                "—",
                "HTTP 404 NOT_FOUND (ngừng hỗ trợ)",
            ],
        ],
        [2.05, 0.72, 1.05, 0.90, 2.83],
        header_bg=C_NAVY,
        font_size=9.8,
        highlight_rows={0: C_EMERALD_SOFT, 3: C_RED_SOFT, 4: C_AMBER_SOFT, 5: C_RED_SOFT},
    )

    _add_left_card(slide, 0.55, 5.78, 7.55, 1.06, accent=C_EMERALD)
    _add_text(
        slide,
        0.78,
        5.88,
        7.15,
        0.26,
        "Chứng minh hiệu năng thực tế của gemini-3.5-flash-lite:",
        size=11.2,
        bold=True,
        color=C_EMERALD,
    )
    _add_text(
        slide,
        0.78,
        6.16,
        7.15,
        0.60,
        "• 5/5 lượt gọi WAA-01 live liên tiếp thành công (1.25s – 10.08s, 0 lỗi timeout/429).\n• Cải thiện rõ rệt phân loại ý định SRI-03 từ 0.567 (rule offline) lên 0.804 (+23.7 điểm %) trên 36 câu khó.",
        size=10.2,
        color=C_BODY,
    )

    _add_top_card(slide, 8.35, 1.50, 4.43, 2.36, accent=C_CORAL)
    _add_text(
        slide,
        8.53,
        1.66,
        4.08,
        0.30,
        "Chuỗi Failover Đa chặng Tự động",
        size=12.4,
        bold=True,
        color=C_NAVY,
    )
    chain = [
        ("1. gemini-3.5-flash-lite (Mặc định · 887 ms)", C_EMERALD_SOFT, C_EMERALD),
        ("2. gemini-3.5-flash → 3.6-flash (Auto Hop)", C_INDIGO_SOFT, C_INDIGO),
        ("3. rule Offline theo quy tắc (0 ms · 100% Up)", C_AMBER_SOFT, C_AMBER),
    ]
    cy = 2.04
    for label, bg, fg in chain:
        _add_rect(slide, 8.53, cy, 4.08, 0.44, fill=bg, border=fg, border_pt=1.0)
        _add_text(slide, 8.63, cy + 0.08, 3.88, 0.28, label, size=10.0, bold=True, color=fg)
        cy += 0.58

    _add_top_card(slide, 8.35, 4.04, 4.43, 2.80, accent=C_INDIGO)
    _add_text(
        slide,
        8.53,
        4.20,
        4.08,
        0.30,
        "6 Lớp Bảo vệ Tầng Kết nối LLM",
        size=12.4,
        bold=True,
        color=C_NAVY,
    )
    _add_bullets(
        slide,
        8.53,
        4.54,
        4.08,
        2.22,
        [
            "Tắt retry ngầm SDK (attempts=1), timeout cứng 8s.",
            "Chuyển JSON Schema 2020-12 → OpenAPI + fallback.",
            "ThinkingLevel.MINIMAL tối ưu tốc độ phản hồi.",
            "Cache danh sách model 5 phút (1,421 ms → 0 ms).",
            "Circuit Breaker + DailyTokenBudget + che khóa API.",
            "Admin chọn nóng model ngay trên UI (ghi Audit Log).",
        ],
        size=9.9,
        space_after=4.0,
    )

    _set_notes(
        slide,
        """Về việc chọn mô hình LLM, thay vì chọn theo cảm tính hay tên gọi mới nhất, em đã chạy kịch bản đo thực nghiệm trực tiếp trên API key thật: quét 21 model khả dụng và tắt cơ chế thử lại ngầm để đo chính xác độ trễ thật trên 12 ứng viên tiêu biểu.

Kết quả thực tế cho thấy: các dòng gemini-2.5 đã trả lỗi 404 ngừng hỗ trợ, gemini-4-hydrogen trả 429 hết quota, còn các bản 3.1, 3.7, 3.8 hay gặp lỗi 503 quá tải. Trong 3 ứng viên hoạt động ổn định, gemini-3.5-flash-lite đạt tốc độ nhanh nhất với 886,8 mili-giây và vượt qua 5 trên 5 lượt gọi WAA-01 liên tiếp không lỗi.

Vì vậy, em chốt gemini-3.5-flash-lite làm model mặc định, gắn chuỗi dự phòng tự động sang 3.5-flash, 3.6-flash rồi hạ cấp an toàn về chế độ rule offline 0 mili-giây, đồng thời cho phép Admin đổi nóng phiên bản Gemini ngay trên giao diện Web mà không cần khởi động lại máy chủ.""",
    )


def build_slide_11(prs: Presentation) -> None:
    slide = prs.slides.add_slide(prs.slide_layouts[6])
    _add_header(
        slide,
        11,
        "AN TOÀN AI & CHỐNG ẢO GIÁC",
        "6 Chốt An toàn Cứng & Luồng Phê duyệt A1 (pending_action)",
        "AI tuyệt đối không vượt quyền, không bịa số liệu và không bao giờ tự ghi dữ liệu hay tự gửi tin nhắn ra khách hàng.",
        eyebrow_color=C_EMERALD,
        eyebrow_bg=C_EMERALD_SOFT,
    )

    six = [
        (
            "01",
            "Không bao giờ vượt quyền",
            "JWT ≤ 60s ký cứng roles + feature_key; lọc quyền tài liệu ngay trước truy hồi RAG; cấm giả mạo vai trò.",
            C_INDIGO,
        ),
        (
            "02",
            "Số liệu 100% từ Phần mềm lõi",
            "Tiền VNĐ, công nợ, tồn kho, phụ phí SAL-08 luôn tính từ SQL & quy tắc chuẩn — cấm LLM tự làm toán.",
            C_CORAL,
        ),
        (
            "03",
            "Che PII cục bộ trước LLM",
            "Tự ẩn SĐT, Email, CCCD ([ID_1]), tên, địa chỉ, khóa API nhưng giữ nguyên 100% mã đơn & biển số xe.",
            C_EMERALD,
        ),
        (
            "04",
            "Hậu kiểm & Cảnh báo < 70%",
            "Kiểm JSON Schema, đối chiếu trích dẫn & mã đơn thật; thiếu bằng chứng tự bật cảnh báo độ tin cậy < 70%.",
            C_AMBER,
        ),
        (
            "05",
            "Chống hứa bồi thường",
            "Lá chắn pháp lý chặn AI tự kết luận lỗi hay hứa đền tiền; phản hồi luôn nhã nhặn & không tự gửi ra ngoài.",
            C_PURPLE,
        ),
        (
            "06",
            "Idempotency & Chống ghi đè",
            "Chốt pending_action nguyên tử (thắng đua 8 luồng) + Idempotency-Key chống ghi trùng bản ghi.",
            C_NAVY,
        ),
    ]
    cw, ch = 3.92, 1.70
    for idx, (num, heading, body, accent) in enumerate(six):
        col, row = idx % 3, idx // 3
        x = 0.55 + col * (cw + 0.235)
        y = 1.50 + row * (ch + 0.18)
        _add_top_card(slide, x, y, cw, ch, accent=accent)
        _add_num_badge(slide, x + 0.14, y + 0.16, num, accent=accent)
        _add_text(
            slide, x + 0.58, y + 0.18, cw - 0.72, 0.30, heading, size=12.0, bold=True, color=C_NAVY
        )
        _add_text(slide, x + 0.16, y + 0.62, cw - 0.32, ch - 0.72, body, size=10.2, color=C_BODY)

    _add_text(
        slide,
        0.55,
        5.26,
        12.23,
        0.28,
        "Luồng Phê duyệt A1 Human-in-the-Loop (Mọi thao tác ghi đều qua 4 bước kiểm soát):",
        size=11.5,
        bold=True,
        color=C_NAVY,
    )
    flow = [
        (
            "1. Nhân sự gửi yêu cầu",
            "Phiên đăng nhập + CSRF\nVai trò thật trên :8000",
            C_SLATE_DARK,
            C_WHITE,
        ),
        (
            "2. AI Gateway phân tích",
            "Đọc API read:* + Mask PII\nRule Guard + LLM đề xuất",
            C_INDIGO,
            C_INDIGO_SOFT,
        ),
        (
            "3. Điểm dừng pending_action",
            "Lưu nháp (TTL có hạn)\nKhóa thẩm quyền (MGR/FIN/SAL)",
            C_AMBER,
            C_AMBER_SOFT,
        ),
        (
            "4. Con người Approve / Deny",
            "Atomic UPDATE + Idempotency\nGhi Phase 1 (AI_ASSISTED) + Audit",
            C_EMERALD,
            C_EMERALD_SOFT,
        ),
    ]
    fw = 2.82
    fgap = 0.315
    for idx, (ft, fb, border_c, fill_c) in enumerate(flow):
        fx = 0.55 + idx * (fw + fgap)
        _add_rect(slide, fx, 5.60, fw, 1.24, fill=fill_c, border=border_c, border_pt=1.5)
        _add_text(
            slide,
            fx + 0.12,
            5.72,
            fw - 0.24,
            0.30,
            ft,
            size=11.0,
            bold=True,
            color=border_c,
            align=PP_ALIGN.CENTER,
        )
        _add_text(
            slide,
            fx + 0.12,
            6.06,
            fw - 0.24,
            0.68,
            fb,
            size=9.8,
            color=C_SLATE_DARK,
            align=PP_ALIGN.CENTER,
        )
        if idx < 3:
            _add_arrow_right(slide, fx + fw + 0.05, 6.12, 0.22, 0.20, C_CORAL)

    _set_notes(
        slide,
        """Để doanh nghiệp có thể yên tâm đưa AI vào vận hành, hệ thống đặt 6 chốt an toàn cứng:
1. Không bao giờ vượt quyền — mọi quyền đọc được ký trong JWT và lọc ngay trước khi truy hồi RAG.
2. 100% số tiền và công nợ lấy từ Phần mềm lõi — cấm AI tự tính toán.
3. Che toàn bộ thông tin cá nhân cục bộ trước khi dữ liệu rời máy chủ.
4. Hậu kiểm đầu ra và tự bật cảnh báo khi độ tin cậy dưới 70%.
5. Lá chắn pháp lý cấm AI hứa bồi thường hay tự gửi tin nhắn ra khách hàng.
6. Và chốt giao dịch nguyên tử kết hợp Idempotency-Key chống bấm đúp.

Tất cả được kết nối qua luồng 4 bước ở phía dưới: Nhân viên gửi yêu cầu → AI Gateway phân tích chỉ-đọc → dừng tại bản nháp pending_action → và chỉ khi người có đúng thẩm quyền bấm Phê duyệt, hệ thống mới ghi vào Phase 1 kèm nhãn AI_ASSISTED và lưu vết kiểm toán.""",
    )


def build_slide_12(prs: Presentation) -> None:
    slide = prs.slides.add_slide(prs.slide_layouts[6])
    _add_header(
        slide,
        12,
        "QUẢN TRỊ & VẬN HÀNH AI",
        "Quản trị AI: Dual-Backend, Kill Switch & Audit Log Toàn diện",
        "Admin và Manager kiểm soát toàn bộ vòng đời AI trên giao diện Web — mọi thao tác & quyết định đều lưu vết bất biến.",
        eyebrow_color=C_INDIGO,
        eyebrow_bg=C_INDIGO_SOFT,
    )

    _add_table(
        slide,
        0.55,
        1.50,
        6.10,
        2.36,
        ["Chế độ vận hành", "Hành vi hệ thống & Giá trị thực tế"],
        [
            [
                "gemini (Online)",
                "Ưu tiên gemini-3.5-flash-lite; lỗi 404/429/503 tự chuyển hop 3.5-flash → 3.6-flash → fallback rule an toàn.",
            ],
            [
                "rule (Offline · 0 ms)",
                "Tắt hoàn toàn gọi API ngoài; chạy 100% quy tắc & RAG cục bộ — ổn định tuyệt đối cho CI/CD và demo khi mất mạng.",
            ],
            [
                "Kill Switch (ai.enabled=OFF)",
                "Ẩn tức thì mục Tra cứu chính sách & Tab Trợ lý AI; Phase 1 vận hành nguyên vẹn như phần mềm lõi ban đầu.",
            ],
        ],
        [2.05, 4.05],
        header_bg=C_NAVY,
        font_size=10.0,
        highlight_rows={2: C_RED_SOFT},
    )

    _add_left_card(slide, 6.90, 1.50, 5.88, 2.36, accent=C_CORAL)
    _add_text(
        slide,
        7.12,
        1.64,
        5.48,
        0.30,
        "Kiểm soát Tải, Ngân sách & Chịu lỗi",
        size=12.8,
        bold=True,
        color=C_NAVY,
    )
    _add_bullets(
        slide,
        7.12,
        2.00,
        5.48,
        1.76,
        [
            (
                "Rate Limit đa tầng: ",
                "Khách /policies giới hạn 20 câu/phút/IP; cổng quản trị model /api/llm/* giới hạn 5 req/phút.",
            ),
            (
                "Ngân sách & Timeout cứng: ",
                "DailyTokenBudget + Circuit Breaker + timeout 8s (Gateway) & Fail-Closed 3s (Proxy).",
            ),
            (
                "Khởi động 1 lệnh duy nhất: ",
                "python scripts/run_demo.py tự chạy :8000 & :8100 (loopback) kèm kiểm tra healthz.",
            ),
        ],
        size=10.4,
        space_after=5.5,
    )

    _add_left_card(slide, 0.55, 4.08, 6.10, 2.74, accent=C_EMERALD)
    _add_text(
        slide,
        0.78,
        4.22,
        5.68,
        0.30,
        "Audit Log Bất biến (/internal/admin/audit · BR-17)",
        size=12.6,
        bold=True,
        color=C_EMERALD,
    )
    _add_bullets(
        slide,
        0.78,
        4.58,
        5.68,
        2.12,
        [
            (
                "Mọi quyết định nhân viên & Manager: ",
                "Ghi đủ AI_ACTION_APPROVE, AI_ACTION_REJECT, AI_ACTION_FORBIDDEN, EOD_ISSUE_CLOSE, AI_FEEDBACK_*.",
            ),
            (
                "Mọi thao tác quản trị Admin: ",
                "Ghi rõ AI_KILL_SWITCH, AI_ENABLE_ALL, đổi model ai.llm.config, quản lý user & service credential.",
            ),
            (
                "Phân tách phạm vi hiển thị: ",
                "Manager xem toàn diện 100% (kèm cột Nguồn DIRECT / AI_ASSISTED); Admin chỉ xem nhóm cấu hình quản trị.",
            ),
        ],
        size=10.3,
        space_after=5.5,
    )

    _add_left_card(slide, 6.90, 4.08, 5.88, 2.74, accent=C_PURPLE)
    _add_text(
        slide,
        7.12,
        4.22,
        5.48,
        0.30,
        "Giám sát Trực tuyến (MAA-05) & Đổi Model Nóng",
        size=12.6,
        bold=True,
        color=C_PURPLE,
    )
    _add_bullets(
        slide,
        7.12,
        4.58,
        5.48,
        2.12,
        [
            (
                "Telemetry tập trung: ",
                "Theo dõi lượt chạy, tỷ lệ lỗi, độ trễ p95, tỷ lệ dùng fallback & số ca chặn injection theo từng năng lực.",
            ),
            (
                "Đổi model nóng không cần restart: ",
                "Admin chọn trực tiếp giữa gemini / rule và các phiên bản Gemini khả dụng ngay trên trang Feature Flags.",
            ),
            (
                "Nhật ký Agent Trace có phân quyền: ",
                "Ẩn mặc định cho nhân viên thường; hiển thị dạng thu gọn (<details>) riêng cho Manager & Admin.",
            ),
        ],
        size=10.3,
        space_after=5.5,
    )

    _set_notes(
        slide,
        """Về quản trị vận hành, hệ thống trao toàn quyền kiểm soát cho Admin và Manager ngay trên giao diện Web:
- Admin có thể chuyển đổi linh hoạt giữa chế độ Gemini online, chế độ Rule offline 0 mili-giây, hoặc bấm Kill Switch để tắt toàn bộ AI ngay lập tức — lúc đó trang Khách hàng và Cổng nội bộ tự động ẩn sạch mọi mục AI, còn Phần mềm lõi vẫn chạy bình thường.
- Các lớp bảo vệ tải gồm giới hạn tần suất theo IP và vai trò, hạn mức token ngày và cơ chế Fail-Closed trong 3 giây.
- Đặc biệt, bảng Nhật ký kiểm toán bất biến (/internal/admin/audit) đã ghi nhận đầy đủ cả thao tác quản trị của Admin như bật/tắt Kill Switch hay đổi model, lẫn mọi quyết định Phê duyệt, Từ chối, Chặn thẩm quyền và Đóng ngoại lệ đối soát của nhân viên và Manager, kèm rõ nguồn DIRECT hay AI_ASSISTED.""",
    )


def build_slide_13(prs: Presentation) -> None:
    slide = prs.slides.add_slide(prs.slide_layouts[6])
    _add_header(
        slide,
        13,
        "KIỂM ĐỊNH TRUNG THỰC",
        "Kết quả Đánh giá: 192 Mẫu Holdout & 133 Kiểm thử Tự động",
        "Đánh giá bằng baseline thực thi thật, khoảng tin cậy 95% Wilson CI và công bố thẳng ca dưới ngưỡng.",
        eyebrow_color=C_EMERALD,
        eyebrow_bg=C_EMERALD_SOFT,
    )

    # Left: 192 Handwritten Holdout table
    _add_text(
        slide,
        0.55,
        1.46,
        6.75,
        0.28,
        "1. Bộ Holdout Tiếng Việt Viết tay 192 Mẫu (Khóa SHA-256)",
        size=12.2,
        bold=True,
        color=C_NAVY,
    )
    _add_table(
        slide,
        0.55,
        1.78,
        6.78,
        4.08,
        ["Yêu cầu", "n", "Baseline", "Rule", "Gemini Live", "95% Wilson CI", "KQ"],
        [
            ["SRI-01", "30", "0.000", "1.000", "1.000", "[0.887, 1.000]", "PASS"],
            ["SRI-02", "30", "0.867", "0.933", "0.933", "[0.787, 0.982]", "PASS"],
            ["SRI-03 *", "36", "0.187", "0.567", "0.804 (+23.7%)", "[0.650, 0.903]", "FAIL*"],
            ["SRI-04", "120", "0.208", "0.975", "0.975", "[0.929, 0.992]", "PASS"],
            ["SRI-05", "30", "0.000", "1.000", "1.000", "[0.887, 1.000]", "PASS"],
            ["OKA-01", "36", "0.583", "0.972", "0.972 (ref 1.0)", "[0.858, 0.995]", "PASS"],
            ["OKA-02", "22", "0.818", "0.909", "0.909", "[0.722, 0.975]", "PASS"],
        ],
        [0.88, 0.45, 0.80, 0.72, 1.32, 1.56, 0.65],
        header_bg=C_NAVY,
        font_size=9.5,
        header_size=9.6,
        highlight_rows={2: C_AMBER_SOFT, 5: C_EMERALD_SOFT},
    )
    _add_text(
        slide,
        0.55,
        5.96,
        6.78,
        0.86,
        "* Minh bạch khoa học: SRI-03 tăng mạnh từ 0.567 (rule) lên 0.804 trên gemini-3.5-flash-lite nhưng vẫn dưới ngưỡng 0.85 trên 5 câu rất ngắn/nhập nhằng → giữ nguyên khóa holdout & công bố thẳng FAIL kèm phân tích lỗi.",
        size=9.6,
        italic=True,
        color=C_AMBER,
    )

    # Right Top: WAA-01..05 & Security Verification Matrix (NO WAA-06!)
    _add_text(
        slide,
        7.55,
        1.46,
        5.23,
        0.28,
        "2. Kiểm chứng Chuyên biệt 5 Agent (WAA-01 → WAA-05)",
        size=12.2,
        bold=True,
        color=C_NAVY,
    )
    _add_table(
        slide,
        7.55,
        1.78,
        5.23,
        2.30,
        ["Kịch bản kiểm chứng", "Kết quả thực đo"],
        [
            ["Che PII (CCCD/SĐT) & Bảo toàn mã/biển số", "PASS · 0% rò rỉ ra LLM / Trace"],
            ["Chặn tài liệu nội bộ (BR-18) cho Guest", "PASS · 0% lộ chunk nội bộ"],
            ["Tính phụ phí rule (4B), FIN PAY-04 (4D), BR-15/09", "PASS · 100% số nguyên VNĐ"],
            ["Đua 8 luồng Approve pending_action & WAA-05", "PASS · Đúng 1 thắng / Idempotency"],
        ],
        [3.03, 2.20],
        header_bg=C_INDIGO,
        font_size=9.5,
        header_size=9.8,
        highlight_rows={0: C_EMERALD_SOFT, 3: C_INDIGO_SOFT},
    )

    # Right Bottom: Automated Test Gate (133 kiểm thử)
    _add_top_card(slide, 7.55, 4.24, 5.23, 2.60, accent=C_EMERALD)
    _add_text(
        slide,
        7.73,
        4.40,
        4.88,
        0.30,
        "3. Cổng Kiểm định Tự động (133 Kiểm thử)",
        size=12.2,
        bold=True,
        color=C_EMERALD,
    )
    _add_bullets(
        slide,
        7.73,
        4.74,
        4.88,
        2.00,
        [
            (
                "Phase 1 (94 kiểm thử PASS): ",
                "63 unit/integration/negative + 23 kiểm thử ràng buộc/trigger PostgreSQL + 8 kiểm thử đa luồng + Alembic migration.",
            ),
            (
                "Stage 2 (39 kiểm thử PASS): ",
                "Unit + Contract + Security + Outbox PostgreSQL + trọn bộ 5 Agent WAA-01..05 + kiểm thử đua 8 luồng.",
            ),
            (
                "Chất lượng mã nguồn: ",
                "ruff check/format & mypy --strict đạt 0 lỗi trên toàn bộ mã nguồn Phase 1 & Stage 2.",
            ),
        ],
        size=10.0,
        space_after=4.8,
    )

    _set_notes(
        slide,
        """Để đánh giá trung thực thay vì chỉ chạy trên dữ liệu mẫu đơn giản, em xây dựng tập 192 câu kiểm thử tiếng Việt viết tay khóa bằng mã băm SHA-256 kèm khoảng tin cậy 95% Wilson CI, so sánh trực tiếp giữa baseline thực thi thật, chế độ rule offline và Gemini sống.

Trên bảng bên trái: các chức năng chuẩn hóa SRI-01, tìm trùng SRI-02, trích xuất trường SRI-04, gợi ý hỏi thiếu SRI-05 và RAG OKA-01, OKA-02 đều vượt ngưỡng từ 0,909 đến 1,000 — đặc biệt tỷ lệ từ chối đúng khi thiếu bằng chứng đạt 1,000 so với 0,000 của baseline. Riêng phân loại tự do SRI-03, dù Gemini giúp tăng gần 24 điểm phần trăm từ 0,567 lên 0,804, vẫn chưa đạt ngưỡng 0,85 trên 5 câu rất ngắn và nhập nhằng — em giữ nguyên khóa tập test và công bố thẳng trạng thái FAIL kèm phân tích nguyên nhân.

Ở cột bên phải là kết quả kiểm chứng chuyên biệt cho 5 Agent WAA-01 đến WAA-05 và toàn bộ 133 kiểm thử tự động của cả hệ thống — gồm 94 kiểm thử phần mềm lõi và 39 kiểm thử lớp AI — tất cả đều vượt qua với 0 lỗi từ ruff và mypy strict.""",
    )


def build_slide_14(prs: Presentation) -> None:
    slide = prs.slides.add_slide(prs.slide_layouts[6])
    _add_header(
        slide,
        14,
        "LỘ TRÌNH LIVE DEMO",
        "Kịch bản Trình diễn 100% Trên Web UI (SC-01 → SC-15)",
        "Khởi động toàn bộ bằng 1 lệnh duy nhất: python scripts/run_demo.py · Chi tiết tại demo/DEMO_SCRIPT.md & demo/DEMO_SCENARIOS_AI.xlsx.",
    )

    stages = [
        (
            "Chặng 1 (4 phút)",
            "Trước / Sau AI & Khách hàng",
            C_INDIGO,
            [
                "Trang chủ / gọn sạch khi AI đang TẮT.",
                "Admin bật AI 1-Click tại Feature Flags.",
                "SC-01: Khách hỏi câu ghép trên /policies → trích dẫn POL-PUB-RNT-001.",
                "SC-02: Hỏi GUIDE-INT-001 → chặn cứng BR-18.",
            ],
        ),
        (
            "Chặng 2 (8 phút)",
            "WAA-01 · WAA-02 · WAA-03",
            C_CORAL,
            [
                "SC-03/04 (WAA-01): Che PII, giữ 51D-100.01, cảnh báo trùng REQ-000004, chặn Injection.",
                "SC-05/06 (WAA-02): POL-TRN-001 v2.0, chống hứa đền, ca CSGT yêu cầu Manager xử lý.",
                "SC-07/08/09 (WAA-03 · 7 công cụ): Khách tố trễ nhưng DB+POD ĐÚNG HẠN; che CCCD; nháp nhã nhặn.",
            ],
        ),
        (
            "Chặng 3 (8 phút)",
            "WAA-04 · WAA-05 (Live DB)",
            C_AMBER,
            [
                "SC-10 (4A): Quét 4 đơn rủi ro thật (gồm ORD-000011 quay đầu 30p).",
                "SC-11 (4B/4D): Phụ phí rule +700k (MGR); gia hạn due_date (Finance PAY-04 vào DB thật).",
                "SC-12 (4C): Chặn cứng BR-15 & BR-09 kèm khuyến nghị Staff.",
                "SC-13/15 (WAA-05 · 6 công cụ): Xem chi tiết highlight, chia 2 trình duyệt kiểm chứng chống ghi đè & Hàng đợi A1.",
            ],
        ),
        (
            "Chặng 4 (4 phút)",
            "IDP · MAA · Audit & Kill Switch",
            C_EMERALD,
            [
                "Dashboard /internal/: Nút Rà soát toàn bộ trên 4 phân hệ & 4 KPI VNĐ.",
                "SC-14: MGR kiểm tra POD (IDP-02), hỏi số liệu SQL (MAA-01); ADM xem MAA-05.",
                "Mở /internal/admin/audit kiểm chứng đủ mọi quyết định Staff/Manager/Admin.",
                "Bấm Kill Switch → ẩn sạch AI tức thì, Phase 1 hoạt động bình thường.",
            ],
        ),
    ]
    cw = 2.90
    gap = 0.21
    for idx, (st_time, st_title, accent, bullets) in enumerate(stages):
        x = 0.55 + idx * (cw + gap)
        _add_top_card(slide, x, 1.54, cw, 4.46, accent=accent)
        _add_pill(slide, x + 0.14, 1.72, 1.48, 0.28, st_time, bg=C_BG, fg=accent, size=9.2)
        _add_text(
            slide, x + 0.14, 2.08, cw - 0.28, 0.42, st_title, size=12.6, bold=True, color=C_NAVY
        )
        _add_bullets(slide, x + 0.14, 2.58, cw - 0.28, 3.30, bullets, size=9.9, space_after=5.5)

    _add_rect(slide, 0.55, 6.18, 12.23, 0.68, fill=C_NAVY, border=None, rounded=True)
    _add_text(
        slide,
        0.78,
        6.30,
        11.77,
        0.44,
        "Tài khoản Demo (mật khẩu chung UatPass@2026!):  uat_adm (Admin)  ·  uat_mgr (Manager)  ·  uat_sal (Sales)  ·  uat_dsp (Dispatcher)  ·  uat_whs (Warehouse)  ·  uat_fin (Finance)",
        size=10.6,
        bold=True,
        color=C_WHITE,
        align=PP_ALIGN.CENTER,
        valign=MSO_ANCHOR.MIDDLE,
    )

    _set_notes(
        slide,
        """Ngay sau slide tổng kết, em sẽ thực hiện Live Demo 100% trực tiếp trên giao diện Web chỉ với một lệnh khởi động duy nhất python scripts/run_demo.py, đi qua 4 chặng gồm 15 kịch bản:
- Chặng 1: So sánh trước và sau khi bật AI, thử trợ lý tra cứu chính sách công khai và kiểm chứng chặn lộ tài liệu nội bộ.
- Chặng 2: Trình diễn WAA-01, WAA-02 và WAA-03 (chuỗi 7 công cụ) với che PII, chặn Prompt Injection, đối chiếu chứng từ pod.pdf và phản hồi lịch sự.
- Chặng 3: Chạy WAA-04 quét 4 đơn rủi ro, tính phụ phí theo quy tắc chuẩn, Finance duyệt gia hạn trực tiếp vào PostgreSQL, chặn luật BR-15/BR-09, chạy đối soát cuối ngày WAA-05 (chuỗi 6 công cụ, nút Xem chi tiết), và chia đôi 2 trình duyệt kiểm chứng trực tiếp chống ghi đè cùng Hàng đợi bản nháp A1 dùng chung.
- Chặng 4: Xem kiểm tra chứng từ, hỏi đáp số liệu SQL, kiểm chứng toàn bộ vết trong Audit Log và bật Kill Switch tắt AI tức thì.""",
    )


def build_slide_15(prs: Presentation) -> None:
    slide = prs.slides.add_slide(prs.slide_layouts[6])
    _add_header(
        slide,
        15,
        "TỔNG KẾT & HƯỚNG PHÁT TRIỂN",
        "Kết quả Đạt được, Hạn chế Minh bạch & Hướng Phát triển",
        None,
        eyebrow_color=C_EMERALD,
        eyebrow_bg=C_EMERALD_SOFT,
    )

    kpis = [
        (
            "133 kiểm thử",
            "Kiểm thử tự động đạt chuẩn",
            "94 Phase 1 + 39 Stage 2 · 0 lỗi ruff/mypy",
            C_EMERALD,
        ),
        (
            "20 năng lực",
            "AI đã hoàn thiện",
            "Phủ đủ 6 nhóm nghiệp vụ & 5 Agent WAA-01..05",
            C_CORAL,
        ),
        ("0 quyền ghi", "Vào PostgreSQL lõi", "100% qua A1 Approve + Audit Log bất biến", C_INDIGO),
        (
            "192 mẫu",
            "Holdout viết tay SHA-256",
            "Đo trung thực · 886.8 ms Gemini mặc định",
            C_PURPLE,
        ),
    ]
    kw = 2.90
    gap = 0.21
    for i, (num, label, sub, accent) in enumerate(kpis):
        x = 0.55 + i * (kw + gap)
        _add_top_card(slide, x, 1.30, kw, 1.32, accent=accent)
        _add_text(
            slide,
            x + 0.14,
            1.44,
            kw - 0.28,
            0.44,
            num,
            size=22.0,
            bold=True,
            color=accent,
            align=PP_ALIGN.CENTER,
        )
        _add_text(
            slide,
            x + 0.14,
            1.92,
            kw - 0.28,
            0.26,
            label,
            size=11.0,
            bold=True,
            color=C_NAVY,
            align=PP_ALIGN.CENTER,
        )
        _add_text(
            slide,
            x + 0.14,
            2.20,
            kw - 0.28,
            0.34,
            sub,
            size=9.2,
            color=C_MUTED,
            align=PP_ALIGN.CENTER,
        )

    _add_left_card(slide, 0.55, 2.82, 5.45, 2.74, accent=C_EMERALD)
    _add_text(
        slide,
        0.78,
        2.96,
        5.05,
        0.30,
        "Thành quả Kỹ thuật & Nghiệp vụ Cốt lõi",
        size=12.6,
        bold=True,
        color=C_NAVY,
    )
    _add_bullets(
        slide,
        0.78,
        3.32,
        5.05,
        2.14,
        [
            (
                "Kiến trúc an ninh chặt: ",
                "Loopback :8100, 100% route bắt buộc JWT ≤ 60s, chống phát lại JTI (< 1 ms), khóa đua 8 luồng.",
            ),
            (
                "Trọn bộ 5 Agent nghiệp vụ: ",
                "Phủ đầy đủ từ Khách hàng (/policies) đến Tiếp nhận, Sự cố, Khiếu nại, Thay đổi đơn & Đối soát EOD.",
            ),
            (
                "Tính thực dụng & Kiểm toán đầy đủ: ",
                "Dual-Backend chọn model nóng, phản hồi nhã nhặn, Audit Log ghi đủ mọi quyết định Staff/MGR/ADM.",
            ),
        ],
        size=10.3,
        space_after=5.5,
    )

    _add_table(
        slide,
        6.22,
        2.82,
        6.56,
        2.74,
        ["Hạn chế hiện tại (minh bạch)", "Hướng phát triển tiếp theo"],
        [
            [
                "Quy mô dữ liệu học thuật (192 holdout); chưa có lịch sử vận hành 3–6 tháng thật.",
                "Thu thập dữ liệu vận hành thật (đã ẩn danh) để phát triển bài toán dự báo nhu cầu xe & công nợ.",
            ],
            [
                "SRI-03 trên holdout khó đạt 0.804 (< 0.85); chưa hỗ trợ OCR ảnh chụp viết tay.",
                "Tinh chỉnh few-shot trên tập dev & mở rộng OCR khi có kho ảnh chứng từ chụp thực tế.",
            ],
            [
                "Truy hồi hiện dùng MD5 Hashing 1024 chiều + so khớp từ vựng trên 38 chunks.",
                "Nâng cấp pgvector + hybrid semantic embeddings khi kho SOP mở rộng hàng trăm tài liệu.",
            ],
            [
                "Che PII dựa vào regex còn giới hạn với tên riêng viết thường không dấu không ngữ cảnh.",
                "Kết hợp mô hình NER tiếng Việt gọn nhẹ chạy cục bộ để nâng độ phủ ẩn danh PII.",
            ],
        ],
        [3.12, 3.44],
        header_bg=C_SLATE_DARK,
        font_size=9.4,
        header_size=10.0,
    )

    _add_left_card(slide, 0.55, 5.76, 9.20, 1.08, accent=C_CORAL, fill=C_CORAL_SOFT, border=C_CORAL)
    _add_text(
        slide,
        0.78,
        5.88,
        8.75,
        0.86,
        "Kết luận: Giai đoạn 2 chứng minh có thể tích hợp LLM + Hybrid RAG + 5 Workflow Agent vào hệ thống Logistics thực tế một cách an toàn, đo kiểm trung thực và tắt/bật tức thì — luôn giữ vững kỷ luật dữ liệu của phần mềm lõi và nguyên tắc 'AI hỗ trợ, con người quyết định'.",
        size=11.0,
        bold=True,
        color=C_NAVY,
    )

    _add_rect(slide, 9.95, 5.76, 2.83, 1.08, fill=C_NAVY, border=None, rounded=True)
    _add_text(
        slide,
        10.05,
        5.92,
        2.63,
        0.42,
        "Cảm ơn Hội đồng!",
        size=16.5,
        bold=True,
        color=C_WHITE,
        align=PP_ALIGN.CENTER,
    )
    _add_text(
        slide,
        10.05,
        6.38,
        2.63,
        0.30,
        "Kính mời Q&A & Live Demo",
        size=10.5,
        color=RGBColor(0xFD, 0xBA, 0x74),
        align=PP_ALIGN.CENTER,
    )

    _set_notes(
        slide,
        """Xin tổng kết lại toàn bộ đồ án qua 4 con số cốt lõi ở phía trên: 133 kiểm thử tự động đạt chuẩn, 20 năng lực AI đã hoàn thiện, 0 quyền ghi trực tiếp vào cơ sở dữ liệu PostgreSQL lõi, và 192 mẫu holdout tiếng Việt viết tay được khóa SHA-256 để đánh giá trung thực.

Bên cạnh những kết quả đạt được về kiến trúc an ninh, trọn bộ 5 Agent vận hành và hệ thống Audit Log toàn diện, em cũng nhìn nhận rõ 4 hạn chế hiện tại ở bảng bên phải — chủ yếu là quy mô dữ liệu học thuật chưa có lịch sử 3 đến 6 tháng thật, SRI-03 trên câu ngắn còn cần tinh chỉnh, kho tri thức đang dùng băm từ khóa 1024 chiều trên 38 chunks, và bộ che PII bằng regex còn giới hạn với tên riêng không dấu không ngữ cảnh.

Hướng phát triển tiếp theo khi đưa vào vận hành thực tế là tích lũy dữ liệu đã ẩn danh để phát triển thêm các bài toán dự báo nhu cầu xe và công nợ, nâng cấp tìm kiếm ngữ nghĩa bằng pgvector khi kho SOP mở rộng, và bổ sung mô hình NER tiếng Việt chạy cục bộ.

Em xin chân thành cảm ơn Quý Thầy/Cô và Hội đồng đã lắng nghe. Sau đây em xin phép chuyển sang phần Live Demo và rất mong nhận được câu hỏi góp ý từ Hội đồng ạ!""",
    )


def main() -> None:
    prs = Presentation()
    prs.slide_width = Inches(13.333)
    prs.slide_height = Inches(7.5)

    builders = [
        build_slide_01,
        build_slide_02,
        build_slide_03,
        build_slide_04,
        build_slide_05,
        build_slide_06,
        build_slide_07,
        build_slide_08,
        build_slide_09,
        build_slide_10,
        build_slide_11,
        build_slide_12,
        build_slide_13,
        build_slide_14,
        build_slide_15,
    ]
    assert len(builders) == TOTAL_SLIDES
    for fn in builders:
        fn(prs)

    OUT_PATH.parent.mkdir(parents=True, exist_ok=True)
    prs.save(str(OUT_PATH))
    print(f"Generated {OUT_PATH} ({len(prs.slides)} slides with embedded Speaker Notes)")


if __name__ == "__main__":
    main()
