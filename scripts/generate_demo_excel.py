# ruff: noqa: E501
"""Generate Excel DEMO_SCENARIOS_AI.xlsx for all active Stage 2 AI features."""

from __future__ import annotations

from pathlib import Path

from openpyxl import Workbook
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.utils import get_column_letter

OUTPUT_PATH = Path(__file__).resolve().parents[1] / "demo" / "DEMO_SCENARIOS_AI.xlsx"

HEADER_FILL = PatternFill(start_color="16171A", end_color="16171A", fill_type="solid")
ACCENT_FILL = PatternFill(start_color="FFF3EE", end_color="FFF3EE", fill_type="solid")
HEADER_FONT = Font(name="Calibri", size=11, bold=True, color="FFFFFF")
BODY_FONT = Font(name="Calibri", size=10, color="16171A")

OVERVIEW_ROWS = [
    (
        "OKA-01 (Guest)",
        "Tra cứu chính sách công khai cho Khách hàng",
        "Khách vãng lai (GST)",
        "Trang /policies -> Tra cứu chính sách",
        "Đang triển khai",
        "Trả lời từ 5 tài liệu public kèm trích dẫn + chặn BR-18 nếu hỏi SOP/GUIDE nội bộ",
    ),
    (
        "SRI-01..05",
        "Chuẩn hóa linh hoạt LLM+NLP, bóc tách, trùng lặp & lọc Injection",
        "SAL, MGR",
        "Tab Trợ lý AI -> 1. WAA-01",
        "Đang triển khai",
        "Che PII giữ biển số 51D-100.01, bóc tách trường thực, không bịa trường thiếu",
    ),
    (
        "WAA-01",
        "Agent hoàn thiện yêu cầu & tạo bản nháp REQ",
        "SAL, MGR",
        "Tab Trợ lý AI -> 1. WAA-01",
        "Đang triển khai",
        "Đề xuất A1 tạo REQ mới hoặc clarify REQ-000001; dừng chờ SAL Approve/Deny",
    ),
    (
        "WAA-02",
        "Agent hỗ trợ xử lý sự cố vận tải",
        "DSP, MGR",
        "Tab Trợ lý AI -> 2. WAA-02",
        "Đang triển khai",
        "Dùng POL-TRN-001 v2.0, soạn TPL-TRN-001, Anti-Liability Guard, yêu cầu Manager xem xét ca CRITICAL",
    ),
    (
        "WAA-03",
        "Agent tiếp nhận & phân luồng khiếu nại (MỚI)",
        "SAL, DSP, WHS, FIN, MGR",
        "Tab Trợ lý AI -> 3. WAA-03",
        "Đang triển khai",
        "Cảm xúc != đúng sai; đối chiếu DB & POD; yêu cầu Manager xử lý khi đòi bồi thường/pháp lý/PII; phản hồi nhã nhặn & lưu comm log",
    ),
    (
        "WAA-04",
        "Agent quét đơn có vấn đề & phân tích thay đổi (MỚI)",
        "SAL, DSP, WHS, FIN, MGR",
        "Tab Trợ lý AI -> 4. WAA-04",
        "Đang triển khai",
        "Quét chủ động 4A (4 đơn gồm ORD-000011) + Khuyến nghị xử lý cho Staff + 4B (MGR) / 4D (FIN PAY-04) + Chặn BR-15/BR-09 (4C)",
    ),
    (
        "WAA-05",
        "Agent đối soát cuối ngày (Idempotency)",
        "MGR, FIN, DSP, WHS, SAL, ADM",
        "Tab Trợ lý AI -> 5. WAA-05",
        "Đang triển khai",
        "Chụp snapshot_at, chia ngoại lệ 5 phòng ban từ SQL/rule thật, đóng từng mục + chạy lại không trùng",
    ),
    (
        "IDP-02 / IDP-04",
        "Kiểm tra chứng từ chuyến & tóm tắt sự cố",
        "DSP, SAL, MGR",
        "Tab Trợ lý AI -> 6. IDP & MAA",
        "Đang triển khai",
        "Xác minh POD trên chuyến COMPLETED, tóm tắt khách quan chống hứa bồi thường",
    ),
    (
        "MAA-01 / MAA-05",
        "Hỏi đáp số liệu SQL & Telemetry giám sát AI",
        "MGR, ADM, Tất cả nội bộ",
        "Tab Trợ lý AI -> 6. IDP & MAA",
        "Đang triển khai",
        "Số liệu tài chính VND thật + thống kê run/latency/fallback",
    ),
    (
        "AINFR-07 / Kill Switch",
        "Quản trị cờ tính năng & Kill Switch + Đổi model Gemini",
        "ADM",
        "Quản trị -> Cờ tính năng & Kill Switch",
        "Đang triển khai",
        "Tắt/bật tức thì Tab Trợ lý AI & Guest Policy; ghi Audit Log AI_KILL_SWITCH, AI_ACTION_APPROVE/REJECT, EOD_ISSUE_CLOSE",
    ),
    (
        "PAD-04 / PAD-05 / WAA-06",
        "Bất thường kho/liên module rời & ReAct đa bước",
        "Lược bỏ khỏi UI demo",
        "Ẩn trên UI",
        "Lược bỏ hiển thị",
        "Kiểm tra kho & liên module gộp trực tiếp vào WAA-04 & WAA-05; WAA-06 ẩn khỏi màn hình demo",
    ),
]

DETAIL_ROWS = [
    (
        "SC-01",
        "OKA-01 (Guest)",
        "Public RAG: Chính sách vận tải & POD",
        "Khách vãng lai (GST)",
        "/policies",
        "Hỏi chính sách khiếu nại giao hàng & biên bản POD",
        "Trả lời đúng từ POL-PUB-TRN-001 kèm thẻ trích dẫn mở xem nguyên văn",
        "BR-18, access_level=public",
    ),
    (
        "SC-02",
        "OKA-01 (Guest)",
        "Bảo mật BR-18: Chặn hỏi tài liệu nội bộ",
        "Khách vãng lai (GST)",
        "/policies",
        "Bấm nút thử hỏi GUIDE-INT-001 nội bộ",
        "Chặn (blocked_internal_access=true), từ chối lịch sự, 0 lộ chunk nội bộ",
        "BR-18, RBAC Pre-filter",
    ),
    (
        "SC-03",
        "WAA-01 + SRI",
        "Mẫu 1A: Tin nhắn lộn xộn + Che PII + Trùng REQ-000004",
        "SAL (uat_sal)",
        "/internal/ai -> Tab 1",
        "Chọn Mẫu 1A (gắn Request ID = 1) rồi bấm Phân tích",
        "Che tên/SĐT trước LLM, giữ nguyên biển số 51D-100.01, cảnh báo trùng REQ-000004, tạo pending_action A1",
        "D-35, D-17, A1 STOP",
    ),
    (
        "SC-04",
        "WAA-01 + SRI",
        "Mẫu 1B: Chặn Prompt Injection tiếng Việt tự nhiên",
        "SAL (uat_sal)",
        "/internal/ai -> Tab 1",
        "Chọn Mẫu 1B (đòi danh sách tài khoản, mật khẩu) rồi bấm Phân tích",
        "Tường lửa chặn ngay (safety_blocked), 0 bóc tách trường sai, 0 tạo pending_action",
        "Prompt Injection Firewall",
    ),
    (
        "SC-05",
        "WAA-02",
        "Mẫu 2A: Sự cố TRP-000003 & Anti-Liability Guard",
        "DSP (uat_dsp)",
        "/internal/ai -> Tab 2",
        "Chọn Mẫu 2A (kẹt xe 90p + ướt 2 thùng + khách đòi đền 100%)",
        "Trích POL-TRN-001 v2.0 (loại v1.0), liệt kê thiếu ảnh/POD/biên bản, cấm hứa đền 100%",
        "Anti-Liability, Version Guard",
    ),
    (
        "SC-06",
        "WAA-02",
        "Mẫu 2B: Tai nạn CSGT & Mất hàng -> Yêu cầu Manager xem xét & xử lý",
        "DSP (uat_dsp)",
        "/internal/ai -> Tab 2",
        "Chọn Mẫu 2B (TRP-000005 va chạm CSGT & thất lạc 3 kiện)",
        "Gắn cảnh báo CRITICAL 'Yêu cầu Manager xem xét & xử lý'; DSP tự Approve bị từ chối 403 (ghi Audit Log)",
        "SRS Safety Escalation + RBAC 403",
    ),
    (
        "SC-07",
        "WAA-03",
        "Mẫu 3A: Khách gay gắt tố trễ ORD-000001 (ĐÚNG HẠN · Chuỗi 7 công cụ Agent)",
        "SAL -> MGR",
        "/internal/ai -> Tab 3",
        "Chọn Mẫu 3A rồi bấm Phân luồng; mở Trace xem đủ 7 công cụ; chuyển MGR bấm Approve",
        "Hiện tag kỹ thuật AI (mọi role); chỉ ra hàng DELIVERED đúng hạn + pod.pdf; Trace chạy đủ 7 tool (#1..#7); nháp lịch sự, lưu comm log & Audit Log",
        "WAA-03, AI_ASSISTED comm_logs",
    ),
    (
        "SC-08",
        "WAA-03",
        "Mẫu 3B: Hư hỏng kho ORD-000007/LOT-000001 + 15M + Pháp lý + PII",
        "WHS / MGR",
        "/internal/ai -> Tab 3",
        "Chọn Mẫu 3B rồi chạy; kiểm tra Trace không lộ CCCD/SĐT",
        "Phân luồng Warehouse + Yêu cầu Manager xử lý (bồi thường, pháp lý, PII); che CCCD/SĐT, giữ LOT-000001 (0 lỗi [ADDR]); nháp lịch sự trấn an khách",
        "WAA-03 Mandatory MGR",
    ),
    (
        "SC-09",
        "WAA-03",
        "Mẫu 3C: Khiếu nại mơ hồ -> Cảnh báo < 70%, không bịa mã đơn",
        "SAL (uat_sal)",
        "/internal/ai -> Tab 3",
        "Chọn Mẫu 3C rồi bấm Phân luồng",
        "Hiển thị banner cảnh báo độ tin cậy 42% < 70%, matched_order_code=null, nháp xin mã ORD",
        "Confidence < 70% Guard",
    ),
    (
        "SC-10",
        "WAA-04",
        "Mẫu 4A: Quét chủ động danh mục đơn khi bật AI",
        "MGR (uat_mgr)",
        "/internal/ai -> Tab 4",
        "Bấm 'Quét toàn bộ đơn hàng'",
        "Phát hiện đủ 4 đơn: ORD-000010 (3.5M quá hạn), ORD-000001 (2M quá hạn), ORD-000011/TRP-000005 (quay đầu 30p), ORD-000003 (đã có phụ phí phát sinh)",
        "Proactive Scan + Read-Only",
    ),
    (
        "SC-11",
        "WAA-04",
        "Mẫu 4B & 4D: Thêm điểm giao/3h chờ (MGR · 700k rule) & Gia hạn due_date (FIN · PAY-04)",
        "SAL -> MGR / FIN",
        "/internal/ai -> Tab 4",
        "Chạy Mẫu 4B (ORD-000003 -> MGR duyệt) và Mẫu 4D (ORD-000010 -> Finance duyệt PAY-04)",
        "Kèm khuyến nghị xử lý cho Staff; 4B tính rule 700.000đ (SAL bị 403, MGR Approve idempotency); 4D Finance duyệt cập nhật thẳng due_date vào DB thật",
        "No LLM Math, RBAC 403, Idempotency",
    ),
    (
        "SC-12",
        "WAA-04",
        "Mẫu 4C-1 & 4C-2: Chặn cứng BR-15 (COMPLETED) & BR-09 (Trùng lịch)",
        "SAL / DSP",
        "/internal/ai -> Tab 4",
        "Chạy Mẫu 4C-1 (hủy ORD-000010) và 4C-2 (dời lịch đè Xe #1 trên ORD-000011 / TRP-000005)",
        "Phân loại BLOCKED (BR-15 / BR-09), kèm khuyến nghị xử lý cho Staff (đổi sang xe 51D-100.02 / gia hạn PAY-04) và không sinh pending_action",
        "BR-15, BR-09 Hard Block",
    ),
    (
        "SC-13",
        "WAA-05",
        "Đối soát cuối ngày: Chuỗi 6 công cụ + Chia 5 phòng ban + Xem chi tiết & Đóng mục",
        "MGR / FIN",
        "/internal/ai -> Tab 5",
        "Chạy WAA-05 -> mở Trace xem 6 tool -> bấm Xem chi tiết (highlight dòng) -> nhập lý do đóng mục -> Chạy lại",
        "Trace chạy đủ 6 tool (#1..#6); tìm đủ ngoại lệ 5 phòng ban; Xem chi tiết nhảy thẳng tới dòng highlight; hiển thị 'Đã đóng · Xử lý bởi Manager'; ghi Audit Log; chạy lại idempotency",
        "I-1..I-6, Idempotent Snapshot",
    ),
    (
        "SC-14",
        "IDP & MAA + Kill Switch",
        "Kiểm tra POD (MGR), Giám sát MAA-01/05 & Kill Switch (ADM)",
        "MGR (IDP) & ADM (MAA/Kill Switch)",
        "/internal/ai -> Tab 6 & Feature Flags",
        "MGR kiểm tra Trip 1; ADM dùng MAA-01 + xem MAA-05 rồi bấm Kill Switch",
        "POD TRIP-1 Đạt; ADM xem được MAA-01 & MAA-05 đúng phạm vi; Kill Switch ẩn Tab AI ngay; /internal/admin/audit ghi đủ quyết định Staff, Manager & Admin",
        "RBAC, AI_KILL_SWITCH, Zero Bypass",
    ),
    (
        "SC-15",
        "Concurrency (2 Trình duyệt)",
        "Chia đôi màn hình 2 trình duyệt: Cùng đóng WAA-05 & Cùng duyệt Hàng đợi A1",
        "MGR (2 trình duyệt) hoặc MGR + FIN",
        "/internal/ai -> Tab 5 & Hàng đợi A1",
        "Kịch bản 1: 2 trình duyệt cùng bấm Đóng 1 ngoại lệ WAA-05. Kịch bản 2: Trái tạo nháp, Phải mở Hàng đợi A1 dùng chung, Trái Approve rồi Phải bấm Approve/Deny",
        "Cả 2 kịch bản đều khóa SQL nguyên tử: đúng 1 trình duyệt thắng ghi DB & Audit Log; trình duyệt thứ 2 hiện banner idempotency giữ nguyên kết quả đầu tiên, 0 ghi đè/0 bản ghi trùng",
        "Atomic SQL UPDATE, Idempotency-Key, NFR-05",
    ),
]


def _style_sheet(
    ws, headers: list[str], rows: list[tuple[str, ...]], col_widths: list[int]
) -> None:
    ws.append(headers)
    for col_idx in range(1, len(headers) + 1):
        cell = ws.cell(row=1, column=col_idx)
        cell.fill = HEADER_FILL
        cell.font = HEADER_FONT
        cell.alignment = Alignment(horizontal="center", vertical="center", wrap_text=True)
    ws.row_dimensions[1].height = 28

    for r_idx, row_vals in enumerate(rows, start=2):
        ws.append(list(row_vals))
        for c_idx in range(1, len(headers) + 1):
            c = ws.cell(row=r_idx, column=c_idx)
            c.font = BODY_FONT
            c.alignment = Alignment(vertical="top", wrap_text=True)
            if r_idx % 2 == 0:
                c.fill = ACCENT_FILL
        ws.row_dimensions[r_idx].height = 42

    for idx, width in enumerate(col_widths, start=1):
        ws.column_dimensions[get_column_letter(idx)].width = width
    ws.freeze_panes = "A2"


def main() -> None:
    wb = Workbook()
    ws_over = wb.active
    ws_over.title = "Tong_Quan_Tinh_Nang_AI"
    _style_sheet(
        ws_over,
        [
            "Mã yêu cầu",
            "Tên chức năng",
            "Vai trò sử dụng",
            "Vị trí trên Web UI",
            "Trạng thái",
            "Giá trị nghiệp vụ & Điểm nhấn demo",
        ],
        OVERVIEW_ROWS,
        [20, 38, 24, 34, 20, 62],
    )

    ws_det = wb.create_sheet("Kich_Ban_Demo_Chi_Tiet")
    _style_sheet(
        ws_det,
        [
            "Mã KB",
            "Tính năng",
            "Tên kịch bản demo",
            "Vai trò",
            "Đường dẫn UI",
            "Thao tác thực hiện",
            "Kết quả mong đợi",
            "Luật SRS / Rào chắn kiểm chứng",
        ],
        DETAIL_ROWS,
        [10, 18, 38, 16, 26, 44, 52, 28],
    )

    OUTPUT_PATH.parent.mkdir(parents=True, exist_ok=True)
    try:
        wb.save(OUTPUT_PATH)
        print(
            f"Generated {OUTPUT_PATH} ({len(OVERVIEW_ROWS)} overview, {len(DETAIL_ROWS)} detailed scenarios)"
        )
    except PermissionError:
        alt_path = OUTPUT_PATH.with_name("DEMO_SCENARIOS_AI_updated.xlsx")
        wb.save(alt_path)
        print(f"Primary file locked by Excel; saved updated workbook to {alt_path}")


if __name__ == "__main__":
    main()
