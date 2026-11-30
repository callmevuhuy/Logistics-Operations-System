# 01 — Lộ trình triển khai Giai đoạn 1

Nguyên tắc sắp xếp: (1) xây nền tảng chung trước (quyền, audit, idempotency, khóa lạc quan) vì mọi story đều dùng; (2) đi theo luồng giá trị nghiệp vụ: khách → yêu cầu → báo giá → đơn → thu tiền → vận hành; (3) làm phần có rủi ro đồng thời cao (lịch xe, tồn kho) khi nền tảng đã vững; (4) NFR không để dồn cuối: M0 dựng khung, M10 nghiệm thu. Effort tương đối: S < M < L < XL (chưa quy ra tuần vì chưa biết quy mô đội).

| M | Tên | Story | Effort | Exit gate (phải đạt trước khi sang M kế) |
|---|---|---|---|---|
| M0 | Nền tảng | (NFR-01/02/05/08/10/11 khung) | L | Compose chạy; migration; core (config, lỗi, clock, audit, idempotency, optimistic lock, permission framework, pagination); harness test với PostgreSQL thật + helper đua luồng; CI lint/type/test xanh |
| M0b | **Cổng thiết kế DB** | ERD v2 (`docs/09`) đã duyệt; migration nền `0001–0010` tạo đủ 50 bảng, ràng buộc, trigger, view, index, role DB; `tests/db` (DB-01..DB-40) xanh; reconciliation I-1..I-9 chạy được | L | Migration up/down/up sạch; mọi trigger bật; test cố ý vi phạm từng guard bằng role `app_rw` đều bị chặn; owner xác nhận ERD (Q-11, Q-12) |
| M1 | Danh tính, RBAC, audit | ADM-01, ADM-02, ADM-04 (lõi) | M | Đăng nhập/khóa/hết phiên/đổi quyền hiệu lực ngay; ma trận quyền API chạy; không khóa ADM cuối; NEG-21/22 |
| M2 | Danh mục, khách hàng, yêu cầu | ADM-03, SAL-01, SAL-02, SAL-03 | M | Cảnh báo trùng không tự gộp; máy trạng thái yêu cầu; nhật ký liên hệ bất biến; NEG-03 |
| M3 | Website công khai | PUB-05, PUB-01, PUB-02, PUB-03 | M | Gửi form idempotent, rate limit, làm sạch HTML, token cấp 1 lần; nháp/ẩn không lộ; 390 px; NEG-01/23 |
| M4 | Báo giá → đơn | SAL-04, SAL-05, SAL-06, PUB-04 | L | Phiên bản/SUPERSEDED/hết hạn; PDF tiếng Việt; chấp nhận + tạo đơn nguyên tử, đua 2 người → 1 đơn; tra cứu công khai; NEG-02/04/05 |
| M5 | Đơn, phụ phí, hủy, thanh toán | SAL-07, SAL-08, SAL-09, PAY-01..04 | XL | Ví dụ đối chiếu 2.000.000/200.000/100.000 đạt; thu không vượt, đảo tối đa 1 lần; hủy có hook giải phóng; cờ quá hạn đúng ranh giới; NEG-16/17/18/19/20 (hủy hoàn chỉnh sau M6–M8) |
| M6 | Nguồn lực + Vận tải | TRN-01..05 | XL | Exclusion constraint lịch xe/tài xế; đổi phân công giữ cũ khi lỗi; BR-09; bằng chứng giao hàng; E2E-01; NEG-06..10 |
| M7 | Thuê xe | RNT-01..05 | L | Booking dùng chung với vận tải; bàn giao/nhận lại; trả muộn không tự tính phạt; E2E-02; NEG-06/07/08/10/11 |
| M8 | Kho | WHS-01..06 | XL | Sổ cái nhập/xuất, tồn không âm khi đua; điều chỉnh MGR duyệt; liên kết vận tải cùng khách; đóng kho đủ điều kiện; E2E-03; NEG-12..15 |
| M9 | Dashboard, xuất báo cáo, audit UI | ADM-05, ADM-06, ADM-04 (UI) | M | Số dashboard khớp danh sách (không đếm đôi); CSV an toàn công thức; audit lọc được |
| M10 | Nghiệm thu & phát hành | NFR-04/06/09/10/11, UAT | L | Seed UAT đủ; E2E-01..03 + NEG-01..24 pass; hiệu năng p95 trên tập ≥100k đơn/1M giao dịch kho; backup/restore đã thử; runbook/rollback; release tag; không còn Sev-1/2 |

## Ghi chú về schema (ERD v2)
Toàn bộ schema được tạo một lần ở M0b (thứ tự phụ thuộc đúng: `users` trước `audit_log`/`attachments`; `service_orders` và các bản ghi vận hành có sẵn từ M4 vì SAL-06 tạo chúng). Các mốc sau chỉ bổ sung logic, seed và, nếu cần, migration mới `0011+` kèm cập nhật `docs/09`. Yêu cầu INTERNAL được phép lưu thiếu trường (D-17) — M2 phải ghi `intake_missing_fields` và hiển thị bảng "còn thiếu"; M4 chặn phát hành báo giá khi còn thiếu.

## Đường găng và phụ thuộc
M0 → M0b → M1 → M2 → M4 → M5 → (M6 → M7) và M8 (M8 chỉ cần M5 + liên kết M6 cho E2E-03). M3 có thể chạy song song M2 sau khi có khách/yêu cầu (PUB-04 để M4 vì cần đơn).
Có thể song song hóa nếu có nhiều agent/dev: [M3] ∥ [M2 sau phần yêu cầu]; [M6/M7] ∥ [M8] sau M5; M9 một phần ∥ M8.

## Rủi ro chính và biện pháp
| Rủi ro | Biện pháp |
|---|---|
| Đua dữ liệu (lịch xe, tồn, thu tiền, xác nhận báo giá) | Ràng buộc DB (exclusion, unique, check) + khóa dòng + test đua có barrier từ M0 |
| Lệch giữa ERD và code, trigger bị vô hiệu/bỏ qua | ERD v2 là nguồn schema; role `app_rw` không DDL/không đổi `on_hand`/`collected_total`; test `tests/db` chạy bằng `app_rw`; mọi thay đổi schema phải qua quyết định + ERD + migration + test |
| Thiếu tài liệu policy/SOP/TPL/FAQ | Chỉ dựa SRS; ghi giả định A-xx, câu hỏi Q-xx; xin tài liệu sớm (Q-01) |
| Mơ hồ SRS (xem 00_SRS_ANALYSIS §4) | Quy trình ở 03_WORKFLOW §6; chốt với bạn trước M5/M6 |
| Hiệu năng NFR-04 phát hiện muộn | Seed khối lượng lớn + index từ M5; chạy Locust sớm ở M8 và M10 |
| Rò rỉ dữ liệu công khai | Serializer whitelist riêng cho public; test "không có trường nội bộ trong response" |
| Phạm vi trôi (AI sớm, tính năng ngoài SRS) | AGENTS.md rule 8–9; review theo traceability |
| Sai ranh giới thời gian (hết hạn 23:59:59, quá hạn, múi giờ) | Clock tiêm được; test biên |

## Hook tích hợp AI trong Giai đoạn 1 (cộng thêm, không có logic AI)

Stage 2 (AI) là dịch vụ riêng gọi Phase 1 qua hợp đồng `docs/12`. Phase 1 phải làm sẵn các hook nhỏ trong chính các mốc hiện có: M0/M0b (schema `service_credentials`, outbox, trigger #31, test DB-36..40) · M1 (service key, xác thực ủy quyền, flag) · M2 (`entry_source`/`ai_run_id`, list/filter, `completeness`/`timeline`/`allowed_actions`) · M3 (`privacy_notice_version`) · M4–M8 (sự kiện theo danh mục + API đọc cho từng module) · M9 (view/endpoint metrics, màn hình flag) · Phase 1.1 sau M10 (proxy + slot UI, mặc định tắt). Bảng chi tiết: `docs/11_STAGE2_AI_ROADMAP.md` §1 và `docs/12` §12. DoD của mọi story có thêm điều kiện "sự kiện được phát và có test".

## Cổng chuyển sang Giai đoạn 2
Đạt toàn bộ mục 7 của 08_Acceptance (Must + NFR đạt, không Sev-1/2, biên bản UAT, release tag) + các hook H-01..H-08 hoàn tất và kiểm thử. Stage 2 dựng ở package/service riêng (`ai_enhancement/`), gọi API của app GĐ1; lộ trình ở `docs/11_STAGE2_AI_ROADMAP.md` (S0 chốt phạm vi có thể bắt đầu song song với Phase 1 vì chỉ cần tài liệu và dữ liệu).
