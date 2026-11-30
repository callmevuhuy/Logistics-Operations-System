"""Quote PDF generation using ReportLab with embedded Vietnamese Unicode font (SAL-04)."""

import io
from datetime import date, datetime
from decimal import Decimal
from pathlib import Path

from reportlab.lib.pagesizes import A4
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.pdfgen import canvas

_FONT_CANDIDATES = (
    Path("/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf"),
    Path("C:/Windows/Fonts/arial.ttf"),
    Path("C:/Windows/Fonts/tahoma.ttf"),
)
_REGISTERED_FONT: str | None = None


def _get_unicode_font() -> str:
    global _REGISTERED_FONT
    if _REGISTERED_FONT is not None:
        return _REGISTERED_FONT
    for candidate in _FONT_CANDIDATES:
        if candidate.is_file():
            pdfmetrics.registerFont(TTFont("VietUnicode", str(candidate)))
            _REGISTERED_FONT = "VietUnicode"
            return _REGISTERED_FONT
    _REGISTERED_FONT = "Helvetica"
    return _REGISTERED_FONT


def _fmt_vnd(amount: int) -> str:
    return f"{amount:,} VND".replace(",", ".")


def render_quote_pdf(
    *,
    quote_code: str,
    version_no: int,
    service_type: str,
    customer_name: str,
    contact_person: str,
    valid_until: date,
    planned_start_at: datetime,
    planned_end_at: datetime | None,
    lines: list[tuple[int, str, str, Decimal, int, int]],
    total_amount: int,
    terms_and_conditions: str | None,
    company_contacts: list[str],
) -> bytes:
    """Generate an immutable Quote PDF supporting full Vietnamese Unicode text."""
    font_name = _get_unicode_font()
    buf = io.BytesIO()
    pdf = canvas.Canvas(buf, pagesize=A4)
    _, height = A4

    y = height - 48
    pdf.setFont(font_name, 16)
    pdf.drawString(48, y, f"BÁO GIÁ DỊCH VỤ ({quote_code} - Phiên bản v{version_no})")
    y -= 24

    pdf.setFont(font_name, 10)
    pdf.drawString(48, y, f"Loại dịch vụ: {service_type} | Hiệu lực đến: {valid_until.isoformat()}")
    y -= 16
    pdf.drawString(48, y, f"Khách hàng: {customer_name} | Người liên hệ: {contact_person}")
    y -= 16
    end_str = planned_end_at.isoformat() if planned_end_at else "-"
    pdf.drawString(48, y, f"Thời gian dự kiến: {planned_start_at.isoformat()} -> {end_str}")
    y -= 24

    pdf.setFont(font_name, 10)
    pdf.drawString(48, y, "STT | Hạng mục | ĐVT | SL | Đơn giá | Thành tiền")
    y -= 14
    pdf.line(48, y, 548, y)
    y -= 16

    for line_no, desc, unit_label, qty, unit_price, line_total in lines:
        if y < 90:
            pdf.showPage()
            pdf.setFont(font_name, 10)
            y = height - 48
        row_text = (
            f"{line_no}. {desc[:45]} | {unit_label} | {qty} | "
            f"{_fmt_vnd(unit_price)} | {_fmt_vnd(line_total)}"
        )
        pdf.drawString(48, y, row_text)
        y -= 16

    y -= 8
    pdf.line(48, y, 548, y)
    y -= 18
    pdf.setFont(font_name, 12)
    pdf.drawString(48, y, f"TỔNG CỘNG: {_fmt_vnd(total_amount)}")
    y -= 22

    if terms_and_conditions:
        pdf.setFont(font_name, 9)
        pdf.drawString(48, y, f"Điều khoản: {terms_and_conditions[:110]}")
        y -= 16

    if company_contacts:
        pdf.setFont(font_name, 9)
        pdf.drawString(48, y, f"Liên hệ công ty: {' | '.join(company_contacts[:3])}")

    pdf.save()
    return buf.getvalue()
