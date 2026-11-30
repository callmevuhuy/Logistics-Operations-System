# 00 — Điều tra và đánh giá bộ SRS

## 1. Tổng quan
Bộ SRS gồm 9 file PDF mô tả hệ thống cho một công ty với 3 dịch vụ (vận tải hàng, thuê xe không tài xế, kho trung chuyển): tiếp nhận yêu cầu (website/nội bộ) → báo giá → đơn → thực hiện → theo dõi thu tiền thủ công. Quy mô: 7 vai trò, 40 user story (39 Must, 1 Should: ADM-06), 18 BR, 12 NFR, 3 E2E, 24 NEG. Một công ty, một đội xe (30 xe), một kho.

Chất lượng SRS: **cao và đã "có hướng kiểm thử"** — có tiêu chí Given/When/Then, ví dụ số liệu bắt buộc, bộ NEG, truy vết story↔test, bộ dữ liệu UAT. Điều này thuận lợi cho triển khai theo hướng test-first và cho agent. Điểm yếu nằm ở các chỗ mơ hồ/thiếu ở mục 4.

## 2. Bản chất kỹ thuật: đây là bài toán về *tính đúng đắn*, không phải về độ lớn
CRUD thì ít; khó nằm ở: trạng thái chặt, bất biến chứng từ, đua dữ liệu, idempotency, phân quyền backend, audit. Những phần nặng nhất:
1. **Lịch nguồn lực (TRN-02, RNT-01..04, BR-07/08/09):** chồng lịch dùng chung vận tải+thuê, xe "chưa trả thật" vẫn bận dù quá giờ, kéo dài gây xung đột, đổi lịch atomically.
2. **Kho (WHS-02..05, BR-10..12):** sổ cái nhập/xuất, tồn không âm khi 2 phiếu đua, điều chỉnh liên kết nguồn với trần cộng dồn, nhiều đơn vị không cộng gộp.
3. **Báo giá → đơn nguyên tử (SAL-06, BR-04/05):** hai người xác nhận cùng lúc chỉ ra một đơn; lỗi giữa chừng không thành công một phần.
4. **Tiền (PAY, BR-13/14):** phải thu = giá chốt + phụ phí được duyệt; thu không vượt; đảo đúng một lần; đơn hoàn thành ≠ đã trả; trạng thái PAID có thể lùi về PARTIALLY_PAID khi có phụ phí duyệt thêm.
5. **Tra cứu công khai (PUB-04, NFR-03):** token băm, chống dò mã, không lộ tồn tại hồ sơ, chỉ trả trường whitelist.
6. **RBAC (mục 2 SRS, NFR-01, NEG-21):** cộng dồn vai trò; MGR không mặc nhiên thay SAL/DSP/WHS/FIN; ADM đơn thuần không thu tiền/xuất kho; kiểm tra cả truy cập trực tiếp bằng mã đối tượng.

## 3. Những điều cần lưu ý nhất (top 12)
1. **Policy/SOP/TPL/FAQ/GUIDE/ORG được viện dẫn khắp nơi nhưng KHÔNG có trong bộ bạn gửi.** SRS nói policy ACTIVE là nguồn quy tắc và tiêu chí không được trái policy. Ta chỉ có 9 file SRS → phải ghi giả định (A-01) và xin tài liệu nếu có. Cũng có bẫy phiên bản: chỉ dùng POL-TRN-001 v2.0, SOP-WHS-001 v1.1, SOP-ADM-001 v1.1, POL-COM-003 v1.1.
2. **PostgreSQL gần như bắt buộc** (exclusion constraint cho lịch, khóa dòng, partial unique) — SQLite không đáp ứng NFR-04/05.
3. **Tiền là số nguyên VND, không dùng float**; làm tròn từng dòng rồi cộng; chưa tính thuế.
4. **Thời gian:** lưu UTC, hiển thị Asia/Ho_Chi_Minh; hạn hiệu lực báo giá đến 23:59:59 giờ hệ thống; quá hạn thanh toán khi *ngày hiện tại > ngày đến hạn* (đúng ngày chưa quá hạn); lịch dạng [bắt đầu, kết thúc) nên 08–10 và 10–12 không chồng nhưng vẫn chặn nếu xe chưa trả thật. Cần clock tiêm được để test biên.
5. **Bất biến:** chứng từ POSTED, khoản thu, báo giá SENT trở đi, audit không sửa/xóa; sửa sai bằng chứng từ điều chỉnh/bản ghi đảo có liên kết nguồn.
6. **Hai trường trạng thái tách biệt:** trạng thái chung của đơn và trạng thái chi tiết (vận tải/thuê/kho); thanh toán là trục thứ ba; "quá hạn" và "sự cố" là cờ, không phải trạng thái.
7. **Idempotency + đua luồng là yêu cầu nghiệm thu** (NFR-05): xác nhận báo giá, giữ lịch, nhập/xuất, thu/đảo, phê duyệt phụ phí, gửi form công khai.
8. **Phụ phí (SAL-08)** là cơ chế duy nhất thay đổi số tiền sau khi chốt; PENDING phải xử lý hết trước khi hoàn tất; APPROVED/PENDING chặn hủy; không tạo sau COMPLETED/CANCELLED.
9. **Khách không có tài khoản, tài xế không có tài khoản** (DSP nhập thay). Khách chỉ tra cứu bằng mã + token; SAL cấp lại token sau xác minh thủ công.
10. **Ngoài phạm vi rõ ràng:** GPS, tối ưu tuyến, app mobile, đa chi nhánh, kế toán, hóa đơn điện tử, cổng thanh toán, tự định giá — tránh làm thừa.
11. **Tệp đính kèm:** PDF/JPG/PNG ≤5 MB, kiểm tra backend, lưu an toàn; PDF báo giá cần font tiếng Việt nhúng.
12. **Nghiệm thu đòi bằng chứng thực** (UI + API, dữ liệu lưu thật, không ảnh chụp) và có release tag bất biến, runbook, restore test, perf test ≥30 phút trên ≥100k đơn/1M giao dịch kho.

## 4. Mâu thuẫn, mơ hồ, thiếu sót phát hiện (đã ghi vào 06_DECISIONS)
| # | Vấn đề | Xử lý mặc định |
|---|---|---|
| 1 | Thiếu tài liệu policy/SOP/TPL/FAQ/GUIDE/ORG (Q-01) | Chỉ dựa SRS, ghi giả định |
| 2 | WHS-04 yêu cầu "điểm lấy là kho" nhưng SRS không định nghĩa cách nhận biết | Cờ `pickup_is_warehouse` trên chuyến (D-07) |
| 3 | Kéo dài thời gian dự kiến gây chồng lịch: BR-09 "không âm thầm ghi đè", TRN-05 "giữ lịch đang có" — không nói có lưu giá trị mới không | Không áp dụng; lưu `proposed_end`; hiện xung đột (Q-02) |
| 4 | RNT-05 nhắc "Quản lý vận hành" — không có vai trò này | Hiểu là MGR (A-02) |
| 5 | Ai xem audit: MGR xem toàn bộ; ADM "quản lý tài khoản/quyền" nhưng không nói xem audit | ADM chỉ xem audit đối tượng quản trị (D-06) |
| 6 | BR-03 chỉ nói "số lượng dương", không nói thập phân/chế độ làm tròn | Decimal(12,3), ROUND_HALF_UP (D-04, Q-03) |
| 7 | SAL-09: "SAL gửi đề nghị hoặc MGR mở thao tác hủy" nhưng chưa có đối tượng đề nghị | Thêm `cancel_request` (D-09) |
| 8 | SAL-09 chặn hủy khi còn phụ phí APPROVED, trong khi BR-13 chỉ nói đơn hủy có phải thu 0 | Chặn hủy (Q-05) |
| 9 | Quyền xem dữ liệu khách của DSP/WHS/FIN chưa chi tiết ("trong phạm vi quyền") | A-03 (Q-04) |
| 10 | Thời hạn lưu trữ tệp/giấy tờ "đã phê duyệt" không có số liệu | Không lưu bản sao giấy tờ; tệp bằng chứng giữ không thời hạn (A-06, Q-08) |
| 11 | Định dạng tham chiếu chéo không nhất quán (BR-15 / BR15, NFR-03 / NFR03) và lỗi mã hóa ký tự "Đ" thành "Ð" trong PDF | Chuẩn hóa mã khi trích xuất; tìm kiếm theo cả hai dạng |
| 12 | Dự phòng/hạ tầng production không nêu (NFR-09/11 cần xác nhận trước go-live) | Compose + Caddy; xin thông tin hosting (Q-06) |
| 13 | Nội dung website/GUIDE-PUB-001 không có | Tự viết seed CMS (A-07) |
| 14 | UI ngôn ngữ chưa nêu (SRS tiếng Việt) | UI tiếng Việt, i18n-ready (D-14) |

## 5. Ma trận phụ thuộc story (tóm tắt)
Khách/Yêu cầu (SAL-01..03) → Báo giá (SAL-04/05) → Đơn (SAL-06) → {Phụ phí SAL-08, Hủy SAL-09, Thanh toán PAY-*} và {Vận tải TRN-*, Thuê RNT-*, Kho WHS-*}. TRN-01 (xe/tài xế) là nền của TRN-02 và RNT-01. WHS-04 liên kết đơn vận tải. Dashboard/Export đọc tất cả. Chi tiết: `04_BACKLOG_TRACEABILITY.md`.

## 6. Ước lượng độ phức tạp theo phân hệ
Public website: M · Kinh doanh: L · Vận tải + nguồn lực: XL · Thuê xe: L · Kho: XL · Thanh toán: L · Quản trị/báo cáo: M · NFR/Nghiệm thu: L. Tổng tập trung rủi ro ở M5, M6, M8.

## 7. Ảnh hưởng của Giai đoạn 2 lên Giai đoạn 1
Giai đoạn 2 coi app GĐ1 là sản phẩm độc lập đang chạy rồi bổ sung AI. Vì vậy GĐ1 cần: API ổn định có OpenAPI; audit và outbox sự kiện; văn bản tự do được lưu có tác giả/nguồn và không ghi đè; bảng yêu cầu có kiểu theo dịch vụ (dễ đối chiếu với kết quả AI trích xuất); whitelist trường PUBLIC/INTERNAL (tái dùng cho chatbot công khai, giữ BR-18); loại tác nhân HUMAN/SERVICE để sau này có tài khoản dịch vụ AI quyền hẹp; seed dữ liệu tiếng Việt thực tế có nhãn chuẩn để làm bộ đánh giá; kho tri thức có metadata ACTIVE/SUPERSEDED. Các quyết định nghiệp vụ (chấp nhận báo giá, hủy, điều chỉnh, đảo thu) vẫn do người — phù hợp SRS và phần "tự động quyết định giá" nằm ngoài phạm vi. Chi tiết: `07_PHASE2_READINESS.md`.

## 8. Việc cần bạn chốt (ưu tiên)
1. Có thể cung cấp bộ POL/SOP/TPL/FAQ/GUIDE/ORG không? (Q-01)
2. Đồng ý stack mặc định D-01..D-03 (Python + FastAPI + PostgreSQL + Jinja2/HTMX) chứ? Nếu giảng viên/đội yêu cầu framework khác (Django, Flask), cần đổi ngay từ M0.
3. Q-02 (kéo dài lịch), Q-03 (làm tròn), Q-05 (hủy với phụ phí) — chốt trước M5/M6.
4. Hosting/triển khai mục tiêu (Q-06).
5. Quy mô đội (số dev/agent) để quy đổi effort ra lịch.

## 9. Cập nhật sau khi review ERD (v2)
Bước **thiết kế ERD và ràng buộc DB** đã được thêm vào lộ trình (M0b). `09_ERD_AND_DB_DESIGN.md` v2 là nguồn schema chuẩn (50 bảng, trigger, role DB). Quyết định mới của chủ dự án: yêu cầu INTERNAL được lưu khi thiếu trường nhưng phải ghi lại thiếu trường nào (D-17). Điểm mơ hồ #2 (nhận biết "điểm lấy là kho") và #3 (kéo dài lịch) nay có hiện thực trong DB: cờ `pickup_is_warehouse` và cột `proposed_end_at`.

## 10. Stage 2 (AI)
Hai tài liệu Stage 2 đã được điều tra ở `10_STAGE2_AI_ANALYSIS.md`. Hệ quả cho Phase 1: bổ sung các hook tích hợp (ủy quyền dịch vụ, sự kiện, `entry_source`, `privacy_notice_version`) vào ERD v2.1 và DoD của từng story; Phase 1 vẫn không chứa mã AI. Câu hỏi Q-14..Q-20 ở `06_DECISIONS.md`.
