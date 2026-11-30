# 10 — Điều tra và đánh giá bộ tài liệu Giai đoạn 2 (Stage 2: AI Enhancement)

Nguồn: `00_Overall_Proposal.pdf` (phạm vi, vai trò, kiến trúc, nguyên tắc, AINFR-01..10, tiêu chí chọn) và `01_AI_Requirements.pdf` (28 yêu cầu AI trong 6 nhóm). Hai file này nằm trong `docs/srs_stage2/`.

## 1. Tổng quan

- **Bản chất:** bộ *đề xuất* (mọi yêu cầu đang ở trạng thái PROPOSED), không phải hợp đồng cố định. Chỉ chuyển sang APPROVED khi có đủ 7 thứ: Process Owner, nguồn dữ liệu, tập case đại diện, metric, ngưỡng, mức tự động hóa, phương án fallback (Proposal §7).
- **Phạm vi bắt buộc:** *không bắt buộc làm hết*; phải chọn theo tài liệu "Yêu cầu Mock Project Stage 2" — **tài liệu này chưa có**, nên danh sách chọn bên dưới chỉ là đề xuất.
- **Mức tự động hóa:** chỉ A0 (tham khảo) và A1 (AI đề xuất, người xác nhận). Không có AI tự ghi, tự quyết giá, tự duyệt phụ phí/hủy đơn/ghi thu.
- **28 yêu cầu:** SRI-01..05 (tiếp nhận yêu cầu), OKA-01..04 (tri thức/RAG), IDP-01..04 (chứng từ), PAD-01..05 (dự báo/bất thường), WAA-01..05 (agent), MAA-01..05 (báo cáo/phân tích).
- **10 NFR AI:** AINFR-01 (truy vết phiên bản), 02 (timeout/fallback/không chặn quy trình), 03 (p95 ≤ 8 s tương tác; tác vụ dài chạy nền), 04 (chấp nhận/sửa/từ chối + feedback), 05 (test chéo vai trò và prompt injection), 06 (giới hạn request/token/bước/ngân sách), 07 (tắt từng tính năng, rollback prompt/model/index độc lập), 08 (tiếng Việt, giữ nguyên mã/số tiền/đơn vị/ngày/biển số), 09 (dataset được duyệt, baseline, phân tích lỗi, theo dõi drift), 10 (giải thích bằng dữ liệu/rule/nguồn, không dựa "độ tin cậy LLM").
- **Kiến trúc đề xuất:** 6 lớp — ứng dụng hiện hành; AI gateway; NLP/ML; Knowledge service; Agent orchestration; Evaluation/observability. Tiền/tồn/lịch/trạng thái luôn lấy từ API hoặc query đã kiểm thử, LLM không tự tính.

## 2. Những điều cần lưu ý nhất (top 14)

1. **Thiếu "Yêu cầu Mock Project Stage 2".** Quyết định phạm vi, mức hoàn thành, hạn nộp và rubric đều phụ thuộc file này. Chưa có file thì không thể chuyển yêu cầu nào sang APPROVED (Q-14).
2. **Thiếu `Business_Documents` (Policy/SOP/Template/FAQ/hồ sơ công ty)** — đây chính là Q-01 của Giai đoạn 1, nay thành **blocker thật**: toàn bộ nhóm OKA, phần "tra policy/SOP" của WAA-01/02/03/04/05, template ACTIVE của IDP-02, và dataset đánh giá RAG (≥80 câu, 6 phân hệ) đều cần chúng (Q-15).
3. **Hệ thống mới → gần như chưa có dữ liệu lịch sử.** PAD-01..05, MAA-03/04, PAD-02 (backtest theo thời gian) và dữ liệu huấn luyện SRI cần lịch sử thật. Chỉ có dữ liệu UAT/tổng hợp. Mô hình dự báo nghiệm thu trên dữ liệu tổng hợp chỉ chứng minh *pipeline*, không chứng minh giá trị nghiệp vụ → phải ghi rõ trong model card, hoặc chọn nhóm dựa nhiều vào rule/thống kê (PAD-04, WAA-05). Cần bộ sinh dữ liệu tiếng Việt có nhãn (Q-18).
4. **Xung đột "giảm thiểu dữ liệu cá nhân" vs trích xuất SRI-04.** Phải trích điện thoại/ngày/khối lượng (F1 ≥ 0,90) nhưng không gửi PII tới model. Giải pháp (D-35): extractor rule-based chạy local cho định danh (SĐT, email, biển số, mã, số tiền, ngày); LLM chỉ thấy văn bản đã che bằng placeholder; gateway gắn lại giá trị sau.
5. **Form công khai là bề mặt prompt-injection.** Văn bản khách gửi (PUB-02) đi thẳng vào SRI/WAA-01. Quy tắc: nội dung là dữ liệu, không phải chỉ dẫn; agent không có tool ghi; output có schema + validation bằng rule Stage 1; test injection là điều kiện nghiệm thu (AINFR-05).
6. **Quyền hạn: AI chỉ được dùng quyền hiệu lực của người dùng hoặc service account tối thiểu.** Phase 1 hiện chỉ có session cookie nội bộ → phải thêm cơ chế *ủy quyền* (service key + token ủy quyền ngắn hạn do Phase 1 cấp), phạm vi chỉ-đọc (D-30). Đây là thay đổi Phase 1 nhỏ nhưng phải làm trước, đã đưa vào ERD v2.1 (`service_credentials`, `audit_log.on_behalf_of_user_id`).
7. **Ranh giới ghi:** AI **không ghi** vào dữ liệu nghiệp vụ Phase 1. Người dùng bấm "chấp nhận" → chính Phase 1 thực hiện qua endpoint thông thường (idempotent, kiểm tra quyền/trạng thái, audit) với `entry_source = AI_ASSISTED` + `ai_run_id`. Agent dùng `pending_action` (preview trước/sau, người duyệt, hạn) để người dùng xác nhận (D-29).
8. **Một số yêu cầu giả định thực thể Phase 1 không có:** "khiếu nại" (SRI-03 ý định, WAA-03), "đề nghị thay đổi" (WAA-04), "liên kết yêu cầu trùng/bổ sung" (SRI-02), "sự cố trước khi có chuyến". Phase 1 không có module khiếu nại/đổi yêu cầu (đổi phạm vi = tạo đơn mới, SAL-07). → WAA-03/04 hoãn đến khi Process Owner chốt quy trình/thực thể (D-40); SRI-02 lưu quyết định ở phía AI.
9. **Số liệu từ code, không từ LLM.** MAA-01 cần *semantic layer*: dùng chính các view `v_*`/metric của Phase 1 (ADM-05) qua endpoint metrics có phân quyền; không cho SQL tùy ý (D-37). Đối soát cuối ngày (WAA-05) dùng các truy vấn I-1..I-9 sẵn có.
10. **Đánh giá trước khi xây:** baseline không-ML, split theo thời gian, ngăn rò rỉ (không dùng trạng thái tương lai), nhãn do SAL tạo + Process Owner kiểm mẫu, model card, báo cáo theo nhóm case. Các ngưỡng trong tài liệu (F1 ≥ 0,85…) là *đề xuất*, Process Owner phải chốt.
11. **Phase 1 phải sẵn sàng cho feature/metric:** cần luồng sự kiện đầy đủ (trạng thái, mốc thời gian thực tế vs nhập, thay đổi hạn thanh toán). ERD v2.1 thêm trigger phát sự kiện trạng thái tự động (#31) và danh mục sự kiện không chứa PII.
12. **Vận hành:** kill switch từng tính năng + rollback prompt/model/index độc lập; lỗi AI không chặn quy trình thủ công; p95 ≤ 8 s (phụ thuộc mô hình/hạ tầng → Q-16); ngân sách token/bước/ngân sách theo môi trường.
13. **Quyền sử dụng dữ liệu:** Phase 1 chỉ ghi nhận "đã đọc thông tin sử dụng dữ liệu liên hệ" (PUB-02). Dùng văn bản khách để đánh giá/huấn luyện cần Data Steward xác nhận; mặc định **không fine-tune** bằng dữ liệu cá nhân (đúng mục 2.2 của Proposal). Đã thêm `privacy_notice_version` để biết bản thông báo khách đã đồng ý (Q-20).
14. **Chất lượng văn bản tài liệu:** mã AINFR-03 bị rơi ở bản trích xuất; "khi áp dụng A1" (AINFR-04) chưa định nghĩa A1/A0 chi tiết (suy từ ngữ cảnh); một số ngưỡng 100% (ví dụ "100% dừng đúng bước") chỉ khả thi nếu được kiểm bằng code/validation chứ không bằng LLM; "Process Owner" không rõ là ai trong đội của bạn (Q-17).

## 3. Mức sẵn sàng của Phase 1 theo từng yêu cầu

Ký hiệu: **R** = sẵn sàng; **P** = cần hook nhỏ (đã có trong ERD v2.1/`12_AI_INTEGRATION_CONTRACT.md`); **G** = thiếu điều kiện bên ngoài hoặc cần quyết định.

| Nhóm | Dữ liệu/API Phase 1 dùng được | Còn thiếu |
|---|---|---|
| SRI-01 chuẩn hóa | `initial_payload`/`initial_notes` bất biến, `request_clarifications` append-only → **R** | Nơi lưu bản chuẩn hóa (phía AI); slot UI (H-09) → P |
| SRI-02 trùng | Danh sách/tìm yêu cầu, nhật ký liên hệ → P | Chỉ mục tương tự (AI side), lưu quyết định SAL phía AI |
| SRI-03 phân loại | `service_type`, mốc cam kết, trạng thái → P | Nhãn ý định "khiếu nại/thay đổi" không có thực thể Phase 1 (**G** một phần); nhãn huấn luyện |
| SRI-04 trích xuất | Bảng chi tiết theo dịch vụ (D-08), `fn_request_missing_fields` → **R** | API completeness (H-08); xác nhận qua `request_clarifications` với `entry_source` (H-03) |
| SRI-05 câu hỏi làm rõ | `intake_missing_fields` + `fn_request_missing_fields` + lịch sử làm rõ → **R** | Slot UI; không tự gửi (đúng Phase 1) |
| OKA-01/02/03 | Phân loại PUBLIC/INTERNAL, vai trò → P | **G:** `Business_Documents` chưa có; metadata (mã, phiên bản, status, effective date, `srs_refs`) |
| OKA-04 theo ngữ cảnh | API đọc đơn/chuyến/lô/khoản thu → P | `allowed_actions` do backend tính (H-08); yêu cầu tải lại khi `version` đổi (đã có optimistic lock) |
| IDP-01..04 | `attachments` (PDF/JPG/PNG, sha256, owner FK), snapshot đơn → P | **G:** mẫu ACTIVE + bộ scan đại diện chưa có; API tải tệp theo quyền |
| PAD-01..05 | `trip_milestones` (occurred/entered), bookings, incidents, payments, `order_due_date_history`, sự kiện trạng thái (#31) → P | **G:** lịch sử thật; định nghĩa "trễ", cutoff feature |
| WAA-01 | Công cụ đọc Phase 1 + SRI + OKA → P | Phụ thuộc SRI-01..05 và OKA-01 |
| WAA-02 | Sự cố, biên bản, lịch → P | TPL-TRN-001 chưa có (**G**) |
| WAA-03 | — | **G:** không có thực thể khiếu nại |
| WAA-04 | Rule BR-15, trạng thái, API → P | **G:** không có thực thể đề nghị thay đổi |
| WAA-05 | Truy vấn đối soát I-1..I-9, trạng thái, cờ quá hạn → **R** | Định nghĩa "ngoại lệ chặn đóng ngày" từ Process Owner |
| MAA-01 | View `v_*`, dashboard ADM-05 → P | Endpoint metrics + semantic layer (S6) |
| MAA-02 | Dashboard, cờ quá hạn, sự cố mở → **R/P** | Phạm vi/ngưỡng do MGR chọn |
| MAA-03/04 | Số liệu dashboard; ghi chú sự cố/khiếu nại → P | Lịch sử đủ dài (**G**) |
| MAA-05 | Hoàn toàn từ AI-side (`ai_runs`, feedback) → **R** | Không phụ thuộc dữ liệu nghiệp vụ |

## 4. Chấm điểm 28 yêu cầu theo tiêu chí của Proposal §7

Thang 1–5 cho 7 tiêu chí; *Rủi ro* và *Công sức* chấm ngược (5 = rủi ro thấp/công sức thấp) để tổng cao = nên làm. Đây là **chấm điểm sơ bộ của tôi**, Process Owner/Product Owner cần xác nhận lại. "Dữ liệu" đã tính đến việc thiếu `Business_Documents` và thiếu lịch sử.

| ID | Yêu cầu | Giá trị | Tần suất | Dữ liệu | Đo được | Rủi ro* | Công sức* | Hoàn tác | Tổng /35 | Tầng đề xuất |
|---|---|---|---|---|---|---|---|---|---|---|
| SRI-01 | Chuẩn hóa nội dung yêu cầu | 4 | 5 | 3 | 4 | 4 | 4 | 5 | 29 | T1 |
| SRI-02 | Phát hiện yêu cầu trùng/liên quan | 4 | 3 | 3 | 4 | 4 | 3 | 5 | 26 | T2 |
| SRI-03 | Phân loại dịch vụ/ý định/ưu tiên | 4 | 5 | 3 | 5 | 4 | 4 | 5 | 30 | T1 |
| SRI-04 | Trích xuất thông tin nghiệp vụ | 5 | 5 | 3 | 5 | 3 | 3 | 5 | 29 | T1 |
| SRI-05 | Câu hỏi làm rõ + tóm tắt bàn giao | 4 | 4 | 4 | 3 | 4 | 4 | 5 | 28 | T1 |
| OKA-01 | Hỏi đáp theo vai trò có trích dẫn | 5 | 5 | 2 | 4 | 4 | 3 | 5 | 28 | T1 |
| OKA-02 | Tìm biểu mẫu/hướng dẫn theo tình huống | 3 | 3 | 2 | 4 | 4 | 4 | 5 | 25 | T2 |
| OKA-03 | So sánh phiên bản, phân tích ảnh hưởng | 3 | 1 | 2 | 3 | 4 | 3 | 5 | 21 | T4 |
| OKA-04 | Trợ lý theo ngữ cảnh hồ sơ | 4 | 4 | 3 | 3 | 3 | 2 | 5 | 24 | T2 |
| IDP-01 | Phân loại và trích xuất chứng từ | 5 | 4 | 2 | 5 | 3 | 2 | 4 | 25 | T3 |
| IDP-02 | Kiểm tra đầy đủ và nhất quán | 4 | 4 | 3 | 5 | 4 | 3 | 4 | 27 | T2 |
| IDP-03 | Đối chiếu bộ chứng từ | 4 | 3 | 2 | 4 | 3 | 2 | 4 | 22 | T4 |
| IDP-04 | Tóm tắt chứng từ và sự cố | 3 | 3 | 2 | 3 | 3 | 4 | 5 | 23 | T4 |
| PAD-01 | Dự báo nguy cơ chuyến trễ | 4 | 4 | 2 | 5 | 4 | 3 | 5 | 27 | T3 |
| PAD-02 | Dự báo nhu cầu xe | 3 | 3 | 1 | 4 | 4 | 3 | 5 | 23 | T4 |
| PAD-03 | Dự báo khoản phải thu quá hạn | 4 | 3 | 2 | 5 | 3 | 3 | 5 | 25 | T3 |
| PAD-04 | Bất thường giao dịch kho | 3 | 3 | 2 | 4 | 4 | 3 | 5 | 24 | T3 |
| PAD-05 | Bất thường vận hành tổng hợp | 3 | 3 | 2 | 3 | 4 | 3 | 5 | 23 | T4 |
| WAA-01 | Agent hoàn thiện yêu cầu dịch vụ | 5 | 5 | 3 | 4 | 3 | 2 | 5 | 27 | T1 |
| WAA-02 | Agent hỗ trợ sự cố vận tải | 4 | 2 | 2 | 3 | 3 | 2 | 4 | 20 | T4 |
| WAA-03 | Agent phân luồng khiếu nại | 3 | 2 | 2 | 4 | 3 | 2 | 4 | 20 | T4 |
| WAA-04 | Agent phân tích đề nghị thay đổi | 4 | 3 | 3 | 5 | 3 | 2 | 5 | 25 | T3 |
| WAA-05 | Agent đối soát cuối ngày | 4 | 5 | 4 | 5 | 4 | 3 | 5 | 30 | T2 |
| MAA-01 | Hỏi dữ liệu bằng ngôn ngữ tự nhiên | 4 | 4 | 4 | 5 | 3 | 2 | 5 | 27 | T2 |
| MAA-02 | Bản tin vận hành đầu ngày | 4 | 5 | 4 | 4 | 4 | 4 | 5 | 30 | T2 |
| MAA-03 | Tóm tắt hiệu quả và nguyên nhân | 3 | 3 | 3 | 4 | 3 | 4 | 5 | 25 | T4 |
| MAA-04 | Tìm nguyên nhân sự cố lặp | 3 | 2 | 2 | 3 | 4 | 3 | 5 | 22 | T4 |
| MAA-05 | Báo cáo tuân thủ và chất lượng AI | 4 | 4 | 5 | 5 | 5 | 4 | 5 | 32 | T1 |

## 5. Phạm vi đề xuất (khi chưa có Mock Project Stage 2)

Nguyên tắc chọn: một *lát cắt dọc* đi trọn từ dữ liệu → pipeline → UI review → đánh giá → giám sát, thay vì rải mỏng 28 mục. Dùng ngay dữ liệu Phase 1 sẵn có; mọi thứ A0/A1.

| Tầng | Yêu cầu | Lý do | Điều kiện |
|---|---|---|---|
| **T1 — lõi (MVP)** | MAA-05, SRI-01, SRI-03, SRI-04, SRI-05, OKA-01, WAA-01 | Một luồng hoàn chỉnh "nhận yêu cầu → hiểu → hỏi làm rõ → tra chính sách → SAL duyệt" + hạ tầng đo chất lượng AI | OKA-01/WAA-01 cần `Business_Documents`; nếu chưa có thì T1 tạm là MAA-05 + SRI-01/03/04/05 |
| **T2 — mở rộng** | SRI-02, OKA-02, WAA-05, MAA-02, MAA-01, IDP-02, OKA-04 | Giá trị cao, phần lớn dựa rule/query sẵn có (WAA-05, MAA-02) hoặc tái dùng hạ tầng T1 | Sau khi T1 qua pilot |
| **T3 — có điều kiện** | PAD-01, PAD-03, PAD-04, IDP-01, WAA-04 | Cần lịch sử thật, bộ scan hoặc thực thể quy trình mới | Chỉ khi Mock Project yêu cầu hoặc có dữ liệu |
| **T4 — hoãn** | OKA-03, IDP-03/04, PAD-02/05, WAA-02/03, MAA-03/04 | Tần suất thấp, thiếu dữ liệu/thực thể/tài liệu | Quyết định riêng |

Phụ thuộc: WAA-01 ← SRI-01..05 + OKA-01; MAA-05 ← toàn bộ (cung cấp trace/feedback); WAA-05/MAA-02 ← sự kiện + view Phase 1; IDP-02 ← IDP-01 hoặc dữ liệu chứng từ nhập tay.

## 6. Thay đổi cần ở tài liệu/Phase 1 (đã thực hiện)

- **ERD v2.1 (`09`)**: bảng `service_credentials`; cột `on_behalf_of_user_id`, `entry_source`, `ai_run_id` trên audit; `entry_source`/`ai_run_id` trên `request_clarifications` và `communication_logs`; `privacy_notice_version`; `outbox_events` giàu hơn + trigger phát sự kiện trạng thái (#31); `feature_flags.allowed_roles`; test DB-36..40.
- **Hợp đồng tích hợp (`12`)**: xác thực ủy quyền, danh mục sự kiện, API đọc, slot UI, pending_action, PII, kill switch.
- **Kiến trúc AI (`13`)**, **lộ trình Stage 2 (`11`)**, **thẻ yêu cầu AI (`14`)**, **`AGENTS_STAGE2.md`**.
- Cập nhật `AGENTS.md`, `01_ROADMAP.md`, `02/03/04/05/06/07`, `README.md`, `HANDOFF.md`.

## 7. Câu hỏi cần bạn chốt

| ID | Câu hỏi | Mặc định đang dùng |
|---|---|---|
| Q-14 | Cung cấp "Yêu cầu Mock Project Stage 2" (phạm vi bắt buộc, rubric, hạn nộp)? | **Đã chốt theo D-45:** Chọn 18/28 yêu cầu (2/3 phạm vi, rủi ro thấp nhất) |
| Q-15 | Cung cấp `Business_Documents` (policy/SOP/template/FAQ/hồ sơ công ty)? | Soạn gói `Business_Documents` v1.0 chuẩn từ SRS + CMS ở bước S0 để mở khóa OKA/WAA |
| Q-16 | Được dùng LLM/embedding trên đám mây không? Ngân sách? Có GPU local? | **Đã chốt hướng D-46:** Dùng Gemini API (paid tier, không giữ liệu train) qua `LLMClient` adapter + che PII local |
| Q-17 | Ai đóng vai Product Owner, Process Owner, Data Steward, người gán nhãn? | Bạn/đội tạm kiêm nhiệm, ghi rõ trong thẻ yêu cầu |
| Q-18 | Có dữ liệu thật/lịch sử, hay chỉ dữ liệu tổng hợp? | Chỉ tổng hợp, có đánh dấu |
| Q-19 | Quy mô đội và mốc thời gian cho Stage 2? | Chưa quy đổi lịch |
| Q-20 | Thông báo sử dụng dữ liệu hiện tại có bao gồm xử lý bằng AI không? | Không giả định; nâng cấp privacy notice v2.0 nếu bật cho khách thật |

## 8. Quyết định phạm vi đã chốt (`D-45` — 18/28 chức năng & `D-46` Gemini API, 2026-11-30)

Owner chính thức chốt triển khai **18/28 chức năng AI (~64%, đúng ~2/3 danh sách)** theo tiêu chí **tỷ lệ thành công cao nhất + rủi ro dữ liệu/nghiệp vụ thấp nhất**:

- **18 chức năng được duyệt (`APPROVED` trong Registry `14_AI_REQUIREMENT_CARDS.md`):**
  - **Intake (`5/5`):** `SRI-01`, `SRI-02`, `SRI-03`, `SRI-04`, `SRI-05`
  - **Knowledge (`3/4`):** `OKA-01`, `OKA-02`, `OKA-04`
  - **Documents (`2/4`):** `IDP-02`, `IDP-04`
  - **Anomaly (`2/5`):** `PAD-04`, `PAD-05`
  - **Agents (`3/5`):** `WAA-01`, `WAA-02`, `WAA-05`
  - **Analytics & AI Ops (`3/5`):** `MAA-01`, `MAA-02`, `MAA-05`
- **10 chức năng hoãn/loại (`DEFERRED`):**
  - Thiếu thực thể Phase 1 (`D-40`): `WAA-03` (khiếu nại), `WAA-04` (đề nghị thay đổi đơn).
  - Thiếu chuỗi dữ liệu lịch sử thực tế để backtest (`Q-18`): `PAD-01`, `PAD-02`, `PAD-03`, `MAA-03`, `MAA-04`.
  - Thiếu bộ ảnh scan chữ viết tay đa dạng / phụ thuộc OCR: `IDP-01`, `IDP-03`.
  - Tần suất dùng rất thấp / thiếu lịch sử nhiều phiên bản policy: `OKA-03`.
- **LLM Provider (`D-46`, `D-47`, `D-49`):** Sử dụng mô hình **Dual-Backend (`gemini` via `google-genai` + `rule` offline deterministic)** phù hợp ngữ cảnh dự án học thuật (`D-47`): mọi quy tắc nghiệp vụ SRS/BR, PII masking (`D-35`), A0/A1 không ghi DB (`D-29`) và RBAC ủy quyền (`D-30`) được giữ nguyên tuyệt đối, trong khi giảm tải thủ tục doanh nghiệp (dùng dữ liệu tổng hợp/UAT, Gemini Developer API tier, cho phép demo/test chạy 100% kể cả khi offline). Bắt buộc áp dụng đủ 6 biện pháp hardening Gemini API trong `D-49` (chống treo retry SDK, chuyển đổi OpenAPI Schema, fallback `ThinkingConfig`, live model auto-discovery + multi-hop failover 404/503/504, che khóa `AIza...`, telemetry trung thực).
- **Danh mục tái sử dụng từ 2 dự án cũ (`D-48`):**
  - Từ `AI Agent Development`: `LLMClient` hybrid `rule`+`gemini` (`TurnBudget`, `LLMCallMeta`, Post-Generation Guard), bounded `orchestrator`, JSON-Schema/RBAC `dispatcher`, redacted `trace`, RAG `versioning` (`ACTIVE` vs `SUPERSEDED`) & `claim_evidence_check`.
  - Từ `RAG ( Done )`: versioned H2 chunker + `active_index.json` SHA-256 hot-rollback + bộ vector hóa từ/trigram tiếng Việt offline (`S2` baseline cho `OKA-01/02`), bộ trích xuất thực thể tiếng Việt cục bộ (`SRI-01/04`, `D-35`), bộ lọc prompt-injection tiếng Việt (`SAFETY_PATTERNS`) & clause splitter (`SRI-03`, `AINFR-05`), khuôn mẫu eval JSONL dev/holdout (`S2`).
  - Không sao chép logic domain travel/e-commerce, `mock_systems/` SQLite, frontend React hay bất kỳ nhánh ghi DB trực tiếp nào.
