"""Build the slimmed-down, Stage 2 AI & ReAct Agent deck (v2, synced with overhaul-v1.0.0).

Run with python-pptx installed.
"""

from pathlib import Path
import re

from pptx import Presentation
from pptx.dml.color import RGBColor
from pptx.enum.shapes import MSO_SHAPE
from pptx.enum.text import MSO_ANCHOR, PP_ALIGN
from pptx.util import Emu, Inches, Pt

OUT = Path(__file__).parent / "Logistics_Operations_AI_Presentation_v2.pptx"
NOTES = Path(__file__).parent / "SPEAKER_NOTES_v2.md"

TEAL = RGBColor(0x0D, 0x94, 0x88)
NAVY = RGBColor(0x0F, 0x25, 0x44)
NAVY2 = RGBColor(0x1E, 0x3A, 0x5F)
AMBER = RGBColor(0xD9, 0x77, 0x06)
RED = RGBColor(0xDC, 0x26, 0x26)
LIGHT = RGBColor(0xF0, 0xFD, 0xFA)
GREY = RGBColor(0x64, 0x74, 0x8B)
LINE = RGBColor(0xCB, 0xD5, 0xE1)
WHITE = RGBColor(0xFF, 0xFF, 0xFF)
FONT = "Calibri"

prs = Presentation()
prs.slide_width = Emu(12191695)
prs.slide_height = Emu(6858000)
W, H = prs.slide_width, prs.slide_height
BLANK = prs.slide_layouts[6]
TOTAL = 11


def box(s, x, y, w, h, fill=None, line=None, shape=MSO_SHAPE.RECTANGLE):
    sh = s.shapes.add_shape(shape, Inches(x), Inches(y), Inches(w), Inches(h))
    if fill is None:
        sh.fill.background()
    else:
        sh.fill.solid()
        sh.fill.fore_color.rgb = fill
    if line is None:
        sh.line.fill.background()
    else:
        sh.line.color.rgb = line
        sh.line.width = Pt(1.25)
    sh.shadow.inherit = False
    return sh


def text(
    s,
    x,
    y,
    w,
    h,
    t,
    size=18,
    bold=False,
    color=NAVY,
    align=PP_ALIGN.LEFT,
    anchor=MSO_ANCHOR.TOP,
    shape=None,
):
    tb = shape or s.shapes.add_textbox(Inches(x), Inches(y), Inches(w), Inches(h))
    tf = tb.text_frame
    tf.word_wrap = True
    tf.vertical_anchor = anchor
    tf.margin_left = tf.margin_right = Inches(0.08)
    lines = t if isinstance(t, list) else [t]
    for i, ln in enumerate(lines):
        p = tf.paragraphs[0] if i == 0 else tf.add_paragraph()
        p.alignment = align
        r = p.add_run()
        r.text = ln
        r.font.name = FONT
        r.font.size = Pt(size)
        r.font.bold = bold
        r.font.color.rgb = color
    return tb


def card(
    s,
    x,
    y,
    w,
    h,
    big,
    small,
    fill=NAVY2,
    bigsize=32,
    smallsize=14,
    bigcolor=WHITE,
    smallcolor=RGBColor(0xCB, 0xD5, 0xE1),
):
    sh = box(s, x, y, w, h, fill, shape=MSO_SHAPE.ROUNDED_RECTANGLE)
    sh.adjustments[0] = 0.08
    tf = sh.text_frame
    tf.word_wrap = True
    tf.vertical_anchor = MSO_ANCHOR.MIDDLE
    p = tf.paragraphs[0]
    p.alignment = PP_ALIGN.CENTER
    r = p.add_run()
    r.text = big
    r.font.name = FONT
    r.font.size = Pt(bigsize)
    r.font.bold = True
    r.font.color.rgb = bigcolor
    for part in small.split("\n"):
        p2 = tf.add_paragraph()
        p2.alignment = PP_ALIGN.CENTER
        r2 = p2.add_run()
        r2.text = part
        r2.font.name = FONT
        r2.font.size = Pt(smallsize)
        r2.font.color.rgb = smallcolor
    return sh


def base(n, title, sub=None):
    s = prs.slides.add_slide(BLANK)
    box(s, 0, 0, 13.333, 0.12, TEAL)
    text(s, 0.6, 0.3, 12.1, 0.7, title, 30, True, NAVY)
    if sub:
        text(s, 0.6, 0.98, 12.1, 0.4, sub, 15, False, GREY)
    box(s, 0.6, 1.45, 12.1, 0.02, LINE)
    text(
        s,
        0.6,
        7.1,
        9.5,
        0.3,
        "Hệ thống Quản lý Vận hành Logistics · Stage 2 AI & ReAct Agent (overhaul-v1.0.0)",
        11,
        False,
        GREY,
    )
    text(s, 11.2, 7.1, 1.5, 0.3, f"{n} / {TOTAL}", 11, False, GREY, PP_ALIGN.RIGHT)
    return s


def arrow(s, x, y, w, h, color=TEAL, shape=MSO_SHAPE.RIGHT_ARROW):
    return box(s, x, y, w, h, color, shape=shape)


# ---------------------------------------------------------------- 1 Title
s = prs.slides.add_slide(BLANK)
box(s, 0, 0, 0.28, 7.5, TEAL)
pill = box(s, 0.9, 0.85, 6.4, 0.45, TEAL, shape=MSO_SHAPE.ROUNDED_RECTANGLE)
text(
    s,
    0,
    0,
    0,
    0,
    "ĐỒ ÁN HỌC THUẬT · STAGE 2 AI & REACT AGENT · ACADEMIC PROTOTYPE",
    13,
    True,
    WHITE,
    PP_ALIGN.CENTER,
    MSO_ANCHOR.MIDDLE,
    shape=pill,
)
text(
    s,
    0.9,
    1.65,
    11.6,
    1.8,
    ["Trợ lý AI & Dynamic Agent", "an toàn cho vận hành Logistics"],
    50,
    True,
    NAVY,
)
text(
    s,
    0.9,
    3.65,
    11.5,
    0.65,
    "AI chỉ đọc, suy luận và soạn nháp — con người luôn là người bấm xác nhận.",
    21,
    False,
    GREY,
)
card(s, 0.9, 4.95, 3.6, 1.45, "19 năng lực", "18 chức năng lõi + WAA-06 ReAct", NAVY2, 34, 14)
card(s, 4.8, 4.95, 3.6, 1.45, "0 quyền ghi", "AI không ghi trực tiếp vào CSDL", NAVY2, 34, 14)
card(
    s,
    8.7,
    4.95,
    3.6,
    1.45,
    "128 test xanh",
    "93 Phase 1 + 35 Stage 2 (P0–P5)",
    NAVY2,
    34,
    14,
)

# ---------------------------------------------------------------- 2 Problem
s = base(
    2,
    "Bài toán & Bối cảnh: nút thắt vận hành Logistics",
    "3 mảng dùng chung nguồn lực — Stage 1 khóa dữ liệu, Stage 2 giải bài toán tốc độ & điều tra",
)
for i, (t, d) in enumerate(
    [("Vận tải", "hàng hóa"), ("Thuê xe", "không tài xế"), ("Kho", "trung chuyển")]
):
    card(s, 0.6 + i * 4.1, 1.8, 3.9, 1.3, t, d, TEAL, 30, 16, WHITE, WHITE)
text(s, 0.6, 3.4, 12, 0.5, "4 nút thắt nghiệp vụ mà Stage 2 cần giải quyết", 22, True, NAVY)
risks = [
    "Tiếp nhận thiếu trường\n& lỗi chính tả",
    "Tra cứu SOP nhiều\nphiên bản dễ nhầm",
    "Đối chiếu chứng từ &\nbất thường thủ công",
    "Điều tra sự cố liên đơn\nqua nhiều màn hình",
]
for i, r in enumerate(risks):
    sh = box(
        s,
        0.6 + i * 3.07,
        4.0,
        2.9,
        1.3,
        RGBColor(0xFF, 0xFB, 0xEB),
        AMBER,
        MSO_SHAPE.ROUNDED_RECTANGLE,
    )
    text(
        s,
        0,
        0,
        0,
        0,
        r.split("\n"),
        16,
        True,
        AMBER,
        PP_ALIGN.CENTER,
        MSO_ANCHOR.MIDDLE,
        shape=sh,
    )
text(
    s,
    0.6,
    5.7,
    12.1,
    0.9,
    [
        "→ Cách tiếp cận: Stage 1 là nền tảng có sẵn (System of Record); Stage 2 bổ sung lớp AI & Agent độc lập."
    ],
    18,
    True,
    TEAL,
)

# ---------------------------------------------------------------- 3 Stage 1 baseline
s = base(
    3,
    "Nền tảng Stage 1 có sẵn & Hợp đồng tích hợp",
    "System of Record độc lập — 0 thư viện AI, cung cấp 9 điểm kết nối (H-01..H-09)",
)
for i, (b, sm) in enumerate(
    [
        ("40 / 40", "user stories lõi"),
        ("50 bảng", "32 triggers · PostgreSQL 16"),
        ("93 / 93", "test xanh (8 test đua luồng)"),
        ("9 hooks", "H-01..H-09 cho Stage 2"),
    ]
):
    card(s, 0.6 + i * 3.07, 1.8, 2.9, 1.6, b, sm, NAVY2, 34, 14)
text(s, 0.6, 3.8, 12, 0.5, "Bất biến dữ liệu do PostgreSQL tự bảo vệ", 22, True, NAVY)
for i, (t, d) in enumerate(
    [
        ("Không trùng lịch xe", "EXCLUDE USING gist"),
        ("Không âm kho", "chỉ DB trigger sửa on_hand"),
        ("Không thu vượt", "CHECK trên công nợ đơn hàng"),
    ]
):
    sh = box(s, 0.6 + i * 4.1, 4.5, 3.9, 1.45, LIGHT, TEAL, MSO_SHAPE.ROUNDED_RECTANGLE)
    text(s, 0, 0, 0, 0, [t, d], 19, True, NAVY, PP_ALIGN.CENTER, MSO_ANCHOR.MIDDLE, shape=sh)
    sh.text_frame.paragraphs[1].runs[0].font.size = Pt(14)
    sh.text_frame.paragraphs[1].runs[0].font.bold = False
    sh.text_frame.paragraphs[1].runs[0].font.color.rgb = GREY
text(
    s,
    0.6,
    6.25,
    12.1,
    0.55,
    "Ổ cắm sẵn cho AI: Proxy /ui/ai/* (fail-closed 3s, lọc nh3), JWT ủy quyền ≤60s, outbox_events, Kill Switch.",
    15,
    False,
    GREY,
)

# ---------------------------------------------------------------- 4 Architecture + P0
s = base(
    4,
    "Kiến trúc Stage 2 & Gia cố bảo mật (P0)",
    "AI là dịch vụ vệ tinh loopback-only — 15/15 route xác thực JWT ký cứng",
)
a = box(s, 0.6, 2.25, 2.6, 1.55, NAVY, shape=MSO_SHAPE.ROUNDED_RECTANGLE)
text(
    s,
    0,
    0,
    0,
    0,
    ["Người dùng", "trình duyệt"],
    20,
    True,
    WHITE,
    PP_ALIGN.CENTER,
    MSO_ANCHOR.MIDDLE,
    shape=a,
)
arrow(s, 3.3, 2.85, 0.7, 0.4)
b = box(s, 4.1, 2.25, 3.2, 1.55, NAVY2, shape=MSO_SHAPE.ROUNDED_RECTANGLE)
text(
    s,
    0,
    0,
    0,
    0,
    ["Phase 1 App", "127.0.0.1:8000"],
    19,
    True,
    WHITE,
    PP_ALIGN.CENTER,
    MSO_ANCHOR.MIDDLE,
    shape=b,
)
arrow(s, 7.4, 2.85, 0.7, 0.4)
c = box(s, 8.2, 2.25, 4.5, 1.55, TEAL, shape=MSO_SHAPE.ROUNDED_RECTANGLE)
text(
    s,
    0,
    0,
    0,
    0,
    ["AI Gateway (Loopback)", "127.0.0.1:8100 · .venv riêng"],
    19,
    True,
    WHITE,
    PP_ALIGN.CENTER,
    MSO_ANCHOR.MIDDLE,
    shape=c,
)
db = box(s, 4.1, 4.45, 3.2, 0.95, RGBColor(0xEF, 0xF6, 0xFF), NAVY2, MSO_SHAPE.ROUNDED_RECTANGLE)
text(s, 0, 0, 0, 0, "PostgreSQL 16", 18, True, NAVY, PP_ALIGN.CENTER, MSO_ANCHOR.MIDDLE, shape=db)
text(
    s,
    7.5,
    3.9,
    5.3,
    0.6,
    "JWT ủy quyền ≤60s · ký roles + feature_key · chặn JTI replay",
    13,
    True,
    TEAL,
    PP_ALIGN.CENTER,
)
for i, (t, d) in enumerate(
    [
        ("15/15 route có Auth", "bỏ qua ?roles= · JTI commit <1ms"),
        ("Quyền = vai trò ∩ scope", "0 quyền ghi · /api/llm ADM-only"),
        ("AI sập ≠ hệ thống sập", "loopback-only · fail-closed 3s"),
    ]
):
    x = 0.6 + i * 4.1
    sh = box(s, x, 5.75, 3.9, 1.1, LIGHT, TEAL, MSO_SHAPE.ROUNDED_RECTANGLE)
    text(s, 0, 0, 0, 0, [t, d], 17, True, NAVY, PP_ALIGN.CENTER, MSO_ANCHOR.MIDDLE, shape=sh)
    p = sh.text_frame.paragraphs[1].runs[0]
    p.font.size = Pt(13)
    p.font.bold = False
    p.font.color.rgb = GREY

# ---------------------------------------------------------------- 5 Scope
s = base(
    5,
    "Phạm vi Stage 2: 19 năng lực AI & 10 chức năng hoãn",
    "18 chức năng lõi + WAA-06 Dynamic ReAct Agent · chủ động hoãn phần chưa đủ dữ liệu",
)
groups = [
    ("SRI", "5", "Tiếp nhận thông minh"),
    ("OKA", "3", "Hỏi đáp tri thức (RAG)"),
    ("IDP", "2", "Đọc & kiểm chứng từ"),
    ("PAD", "2", "Phát hiện bất thường"),
    ("WAA", "4", "3 Workflow + WAA-06 ReAct"),
    ("MAA", "3", "Phân tích & giám sát AI"),
]
for i, (code, n, d) in enumerate(groups):
    x = 0.6 + (i % 3) * 4.1
    y = 1.8 + (i // 3) * 1.9
    sh = box(s, x, y, 3.9, 1.7, TEAL, shape=MSO_SHAPE.ROUNDED_RECTANGLE)
    text(
        s,
        0,
        0,
        0,
        0,
        [f"{code} · {n}", d],
        28,
        True,
        WHITE,
        PP_ALIGN.CENTER,
        MSO_ANCHOR.MIDDLE,
        shape=sh,
    )
    r = sh.text_frame.paragraphs[1].runs[0]
    r.font.size = Pt(15)
    r.font.bold = False
sh = box(s, 0.6, 5.7, 12.1, 1.2, RGBColor(0xFF, 0xFB, 0xEB), AMBER, MSO_SHAPE.ROUNDED_RECTANGLE)
text(
    s,
    0,
    0,
    0,
    0,
    [
        "10 / 28 chức năng DEFERRED — có giải trình kỹ thuật rõ ràng",
        "Dự báo ML thiếu chuỗi dữ liệu nhiều tháng · OCR viết tay thiếu tập scan thật · Stage 1 chưa có Khiếu nại/Đổi đơn",
    ],
    17,
    True,
    AMBER,
    PP_ALIGN.CENTER,
    MSO_ANCHOR.MIDDLE,
    shape=sh,
)
r = sh.text_frame.paragraphs[1].runs[0]
r.font.size = Pt(14)
r.font.bold = False
r.font.color.rgb = NAVY

# ---------------------------------------------------------------- 6 Agent: A1 HITL + WAA-06
s = base(
    6,
    "Kiến trúc Agent: A1 duyệt nguyên tử & WAA-06 ReAct",
    "Workflow Agent + Agent Execution Trace UI (P3) & Dynamic Bounded ReAct Agent (P4)",
)
steps = [
    ("1", "Nhân viên hỏi /\nyêu cầu điều tra", NAVY),
    ("2", "WAA-06 ReAct lặp động\n≤6 bước · JWT tươi", TEAL),
    ("3", "Xem Trace UI &\nbấm Xác nhận (CSRF)", AMBER),
    ("4", "Atomic SQL +\nPhase 1 Audit", NAVY2),
]
for i, (n, t, col) in enumerate(steps):
    x = 0.6 + i * 3.15
    sh = box(s, x, 1.95, 2.75, 2.05, col, shape=MSO_SHAPE.ROUNDED_RECTANGLE)
    text(
        s,
        0,
        0,
        0,
        0,
        [n] + t.split("\n"),
        17,
        True,
        WHITE,
        PP_ALIGN.CENTER,
        MSO_ANCHOR.MIDDLE,
        shape=sh,
    )
    sh.text_frame.paragraphs[0].runs[0].font.size = Pt(34)
    if i < 3:
        arrow(s, x + 2.79, 2.82, 0.34, 0.28, GREY)
text(s, 0.6, 4.35, 12.1, 0.45, "Điểm nâng cấp cốt lõi sau Overhaul (P0 + P3 + P4):", 20, True, NAVY)
for i, t in enumerate(
    [
        "WAA-06 (D-50/53): Gemini Function Calling / Heuristic / Replay + JWT tươi ≤60s mỗi bước (CAS 6 luồng)",
        "Trace UI (P3): lưu ai_agent_runs & ai_agent_steps (che PII), hiển thị bảng từng bước trên /internal/",
        "Duyệt an toàn (P0): atomic SQL UPDATE (đua 8 luồng chỉ 1 thắng) + Idempotency-Key + AI_ASSISTED",
    ]
):
    text(s, 0.6, 4.9 + i * 0.62, 12.1, 0.55, "✓  " + t, 15, False, NAVY)

# ---------------------------------------------------------------- 7 Defense
s = base(
    7,
    "Phòng thủ nhiều lớp: Direct & Indirect Prompt Injection",
    "4 lớp chặn tấn công trực tiếp + tường lửa Indirect Injection 20/20 trên WAA-06",
)
layers = [
    (
        "1",
        "Safety Guard & Observation Framing",
        "Chặn mẫu tấn công VN/EN trước LLM · cô lập dữ liệu tool (20/20 Indirect Injection bị chặn)",
    ),
    (
        "2",
        "Không quyền ghi & RBAC ký JWT",
        "Không có scope write:* · RAG & Tool Dispatcher lọc theo roles ∩ scopes ký cứng trong JWT",
    ),
    (
        "3",
        "Biên thực thi cứng (Bounded)",
        "max_steps=6 · max_tool_calls=6 · timeout 25s · chặn JTI replay & giả mạo vai trò",
    ),
    (
        "4",
        "Post-Guard, Claim-Check & Cảnh báo < 70%",
        "Chặn bịa duyệt/bồi thường · kiểm 100% mã đơn · cảnh báo rủi ro khi độ tin cậy < 70%",
    ),
]
for i, (n, t, d) in enumerate(layers):
    y = 1.75 + i * 1.28
    badge = box(s, 0.6, y, 1.0, 1.1, TEAL, shape=MSO_SHAPE.ROUNDED_RECTANGLE)
    text(s, 0, 0, 0, 0, n, 36, True, WHITE, PP_ALIGN.CENTER, MSO_ANCHOR.MIDDLE, shape=badge)
    row = box(s, 1.7, y, 11.0, 1.1, LIGHT, TEAL, MSO_SHAPE.ROUNDED_RECTANGLE)
    text(s, 0, 0, 0, 0, [t, d], 19, True, NAVY, PP_ALIGN.LEFT, MSO_ANCHOR.MIDDLE, shape=row)
    row.text_frame.margin_left = Inches(0.28)
    row.text_frame.paragraphs[1].runs[0].font.size = Pt(14)
    row.text_frame.paragraphs[1].runs[0].font.bold = False
    row.text_frame.paragraphs[1].runs[0].font.color.rgb = GREY

# ---------------------------------------------------------------- 8 Reliability + D-55
s = base(
    8,
    "Dual-Backend, tách mô-đun llm/ & thăm dò Gemini (D-55)",
    "Chốt model từ thực nghiệm API sống thay vì phỏng đoán — 6 lớp bảo vệ (D-49)",
)
card(
    s,
    0.6,
    1.8,
    5.9,
    2.35,
    "rule (offline)",
    "0 ms · tất định · chạy test, CI & demo\nổn định kể cả khi mất mạng",
    NAVY2,
    38,
    15,
)
card(
    s,
    6.8,
    1.8,
    5.9,
    2.35,
    "gemini-3.5-flash-lite",
    "887 ms · Admin chọn nóng 14 model Gemini (D-55)\nfailover: 3.5-flash → 3.6-flash",
    TEAL,
    32,
    15,
    WHITE,
    WHITE,
)
text(
    s,
    0.6,
    4.5,
    12.1,
    0.5,
    "Tách ai_enhancement/llm/{budget,schema,failover,client}.py + 6 lớp bảo vệ (D-49)",
    19,
    True,
    NAVY,
)
chips = [
    "Tắt retry ẩn (attempts=1)",
    "Chuẩn hóa OpenAPI Schema",
    "ThinkingConfig theo đời",
    "Probe sống (404/429 failover)",
    "Che AIza... + token budget",
    "Safety Guard trước API",
]
for i, t in enumerate(chips):
    x = 0.6 + (i % 3) * 4.1
    y = 5.15 + (i // 3) * 0.85
    sh = box(s, x, y, 3.9, 0.7, LIGHT, TEAL, MSO_SHAPE.ROUNDED_RECTANGLE)
    text(s, 0, 0, 0, 0, t, 15, True, NAVY, PP_ALIGN.CENTER, MSO_ANCHOR.MIDDLE, shape=sh)

# ---------------------------------------------------------------- 9 Results (Honest Eval)
s = base(
    9,
    "Kết quả đánh giá trung thực: Holdout 192 mẫu & WAA-06",
    "Academic Prototype (D-52) · tập viết tay khóa SHA-256 + 95% Wilson CI · không tô hồng điểm số",
)
card(
    s,
    0.6,
    1.75,
    3.9,
    1.8,
    "192 mẫu",
    "holdout viết tay khóa SHA-256\nOKA-01 0.972 · refusal 1.0",
    TEAL,
    38,
    14,
    WHITE,
    WHITE,
)
card(
    s,
    4.7,
    1.75,
    3.9,
    1.8,
    "10 / 10 ACs",
    "WAA-06 PASS · Indirect Inj 20/20\nClaim Verification 100%",
    NAVY2,
    36,
    14,
)
card(
    s,
    8.8,
    1.75,
    3.9,
    1.8,
    "128 test xanh",
    "93 Phase 1 + 35 Stage 2\nruff + mypy --strict PASS",
    NAVY2,
    36,
    14,
)
text(
    s,
    0.6,
    3.9,
    12.1,
    0.5,
    "Bằng chứng định lượng (công bố thẳng cả ca FAIL trên holdout khó):",
    20,
    True,
    NAVY,
)
card(
    s,
    0.6,
    4.6,
    3.85,
    1.75,
    "SRI-03: 0.804",
    "rule 0.567 → gemini 0.804\nFAIL (<0.85) · 5 ca lỗi rõ",
    AMBER,
    30,
    14,
    WHITE,
    WHITE,
)
box(s, 4.72, 4.7, 0.03, 1.55, LINE)
card(
    s,
    5.0,
    4.6,
    3.45,
    1.75,
    "baseline_rag",
    "WAA-06 F1 = 0.250\nExactness = 0.026",
    NAVY,
    28,
    14,
)
arrow(s, 8.6, 5.25, 0.45, 0.4, TEAL)
card(
    s,
    9.2,
    4.6,
    3.5,
    1.75,
    "WAA-06 ReAct",
    "Heuristic 0.938 (30 ms)\nGemini 0.934 (13.2 s)",
    TEAL,
    28,
    14,
    WHITE,
    WHITE,
)

# ---------------------------------------------------------------- 10 Demo
s = base(
    10,
    "Live Demo Stage 2: 8 chương (100% trên Web UI)",
    "Khởi động 1 lệnh: python scripts/run_demo.py · kịch bản >35 phút: DEMO_SCRIPT.md",
)
demo = [
    ("1", "P0 Auth & Model", "1-click 19 cờ\nchọn model · 401"),
    ("2", "SRI & OKA RAG", "nhập vai DSP\ntrích dẫn SOP"),
    ("3", "Rủi ro thật & Trace", "3 ca rủi ro DB\nTrace · duyệt CSRF"),
    ("4", "WAA-06 ReAct", "Gemini · Replay\nHeuristic · 20/20 Inj"),
    ("5", "Guard & Kill Switch", "Injection · <70%\nHoldout · Fail-Closed"),
]
for i, (n, t, d) in enumerate(demo):
    x = 0.6 + i * 2.45
    col = TEAL if i == 3 else NAVY2
    sh = box(s, x, 2.2, 2.28, 2.95, col, shape=MSO_SHAPE.ROUNDED_RECTANGLE)
    text(
        s,
        0,
        0,
        0,
        0,
        [n, t] + d.split("\n"),
        18,
        True,
        WHITE,
        PP_ALIGN.CENTER,
        MSO_ANCHOR.MIDDLE,
        shape=sh,
    )
    sh.text_frame.paragraphs[0].runs[0].font.size = Pt(40)
    for p in sh.text_frame.paragraphs[2:]:
        p.runs[0].font.size = Pt(13)
        p.runs[0].font.bold = False
text(
    s,
    0.6,
    5.55,
    12.1,
    0.6,
    "Trọng tâm demo: Phần 3–4 (Agent Execution Trace UI, Guard RBAC/Budget & WAA-06 Dynamic ReAct Agent).",
    18,
    True,
    TEAL,
)

# ---------------------------------------------------------------- 11 Conclusion
s = base(11, "Kết luận, Giới hạn & Hướng phát triển", "Cảm ơn Quý Thầy/Cô và Hội đồng")
for i, (n, t) in enumerate(
    [
        ("1", "An ninh thực chiến (P0):\nJWT ký roles · JTI · 0 quyền ghi"),
        ("2", "Dynamic ReAct Agent thật:\nWAA-06 F1 0.938 · 20/20 Inj"),
        ("3", "Đánh giá trung thực (P1):\n192 holdout khóa SHA-256"),
    ]
):
    sh = box(s, 0.6 + i * 4.1, 1.8, 3.9, 2.2, TEAL, shape=MSO_SHAPE.ROUNDED_RECTANGLE)
    text(
        s,
        0,
        0,
        0,
        0,
        [n] + t.split("\n"),
        18,
        True,
        WHITE,
        PP_ALIGN.CENTER,
        MSO_ANCHOR.MIDDLE,
        shape=sh,
    )
    sh.text_frame.paragraphs[0].runs[0].font.size = Pt(38)
sh = box(s, 0.6, 4.35, 5.95, 2.35, RGBColor(0xFF, 0xFB, 0xEB), AMBER, MSO_SHAPE.ROUNDED_RECTANGLE)
text(
    s,
    0,
    0,
    0,
    0,
    [
        "Giới hạn trung thực (Academic Prototype)",
        "Holdout viết tay 192 dòng (quy mô học thuật)",
        "SRI-03 đạt 0.804 (<0.85) · Live Gemini đa bước p95 ~13.2s",
    ],
    16,
    True,
    AMBER,
    PP_ALIGN.CENTER,
    MSO_ANCHOR.MIDDLE,
    shape=sh,
)
for p in sh.text_frame.paragraphs[1:]:
    p.runs[0].font.size = Pt(14)
    p.runs[0].font.bold = False
    p.runs[0].font.color.rgb = NAVY

sh = box(s, 6.75, 4.35, 5.95, 2.35, LIGHT, TEAL, MSO_SHAPE.ROUNDED_RECTANGLE)
text(
    s,
    0,
    0,
    0,
    0,
    [
        "Hướng phát triển tiếp theo",
        "Few-shot & tinh chỉnh đưa SRI-03 vượt 0.85",
        "pgvector + dữ liệu thật mở khóa PAD-01..03",
        "Mở rộng tool điều tra lịch xe / kho cho WAA-06",
    ],
    16,
    True,
    TEAL,
    PP_ALIGN.CENTER,
    MSO_ANCHOR.MIDDLE,
    shape=sh,
)
for p in sh.text_frame.paragraphs[1:]:
    p.runs[0].font.size = Pt(14)
    p.runs[0].font.bold = False
    p.runs[0].font.color.rgb = NAVY

# ---------------------------------------------------------------- speaker notes
md = NOTES.read_text(encoding="utf-8")
sections = re.split(r"^## Slide \d+ .*$", md, flags=re.M)[1:]
assert len(sections) == TOTAL, len(sections)
for slide, sec in zip(prs.slides, sections):
    sec = sec.split("\n---")[0].strip()
    slide.notes_slide.notes_text_frame.text = sec

prs.save(OUT)
print("saved", OUT)
