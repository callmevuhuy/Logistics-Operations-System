# 11 — Lộ trình triển khai Stage 2 (AI Enhancement)

Nguyên tắc: (1) **Phase 1 là sản phẩm độc lập đang chạy**; Stage 2 xây dịch vụ AI riêng (`ai_enhancement/`) và chỉ nối qua hợp đồng `12`. (2) **Đánh giá trước, xây sau**: mỗi yêu cầu có thẻ (`14`), dataset, baseline và ngưỡng được duyệt trước khi build. (3) **Lát cắt dọc**: hoàn thiện ít yêu cầu nhưng đủ vòng đời (dữ liệu → pipeline → UI review → đánh giá → giám sát → rollback). (4) A0/A1; AI không ghi dữ liệu nghiệp vụ.

Effort tương đối: S < M < L < XL.

## 1. Phần việc nằm trong Phase 1 (làm cùng các mốc M0–M10)

Đây là các "hook" nhỏ, cộng thêm, đã nằm trong ERD v2.1 và `12 §12`. Làm bây giờ rẻ hơn rất nhiều so với sửa sau khi Phase 1 đã chạy.

| Mốc Phase 1 | Hook | Việc |
|---|---|---|
| M0 / M0b | H-01, H-02, H-04, H-05, H-06 (schema) | `service_credentials`, cột audit/entry_source, outbox giàu hơn, trigger #31, `allowed_roles`, `privacy_notice_version`; test DB-36..40 |
| M1 | H-01, H-02, H-05 | Cấp/thu hồi service key (ADM); xác thực ủy quyền (key + token); quyền = vai trò hiện tại ∩ scope; flag API |
| M2 | H-03, H-08 | `entry_source`/`ai_run_id` trên làm rõ/liên hệ/chi tiết; list/search có bộ lọc; `completeness`, `timeline`, `allowed_actions` cho yêu cầu |
| M3 | H-06 | Ghi `privacy_notice_version` khi khách gửi form; CMS quản lý phiên bản thông báo |
| M4–M8 | H-04, H-08 | Mỗi module phát sự kiện đúng danh mục (`12 §5`), có test; list/filter, `allowed_actions`, timeline cho đơn/chuyến/thuê/kho/thu |
| M9 | H-05, H-08 | View `v_dashboard_*` làm nền metric; endpoint `/metrics`; màn hình quản lý flag |
| Phase 1.1 (sau M10) | H-09 | Router proxy AI + slot UI + endpoint feedback, bọc bằng flag (mặc định tắt) |

DoD của mọi story Phase 1 có thêm: sự kiện outbox được phát và có test (xem `03_WORKFLOW`).

## 2. Các giai đoạn Stage 2

| Giai đoạn | Mục tiêu | Việc chính | Exit gate | Effort |
|---|---|---|---|---|
| **S0** Chốt phạm vi & quản trị | Biết chính xác phải làm gì | Nhận "Mock Project Stage 2" (Q-14) và `Business_Documents` (Q-15); chốt vai trò (Q-17), chính sách LLM/dữ liệu (Q-16, Q-20); chấm điểm lại; điền thẻ yêu cầu; quyết định APPROVED cho T1; kế hoạch dataset | Biên bản phạm vi; thẻ T1 ở APPROVED; rủi ro & dữ liệu được ký | S–M |
| **S1** Nền tảng | Đường ống rỗng nhưng an toàn chạy xuyên suốt | Phase 1.1 (proxy + slot + feedback + flag); AI gateway (ủy quyền, masking, ngân sách, timeout, circuit breaker); AI DB; registry; tracing; harness đánh giá; CI | Use case giả (stub) chạy end-to-end: slot → gateway → Phase 1 API (ủy quyền) → trace → feedback; kill switch; test chéo vai trò | L |
| **S2** Dữ liệu & tài sản đánh giá | Có thước đo trước khi làm | Bộ sinh yêu cầu tiếng Việt có nhãn (loại dịch vụ, ý định, ưu tiên, trường, cặp trùng); hướng dẫn gán nhãn; golden sets (≥100 yêu cầu, ≥80 câu hỏi, ≥50 case làm rõ…); split + chống rò rỉ; baseline phi-ML; view `ai_export_*`; Data Steward duyệt | Dataset được Process Owner duyệt; baseline có số đo | M–L |
| **S3** Knowledge service | Nền cho OKA/WAA | Parser giữ cấu trúc/phiên bản/status/classification; chunk không trộn tài liệu; index + cổng thăng cấp; retrieval eval; OKA-01 (+OKA-02) có trích dẫn, "chưa đủ căn cứ" | Recall@5 và rubric theo ngưỡng; 0 rò rỉ trái quyền; chỉ ACTIVE | L (cần Q-15) |
| **S4** NLP tiếp nhận | Giá trị lớn nhất cho SAL | SRI-01 → SRI-03 → SRI-04 → SRI-05 (→ SRI-02); UI review; feedback; đo thời gian xử lý | Đạt ngưỡng trên tập test; SAL review pilot; baseline so sánh | L–XL |
| **S5** Agent | Điều phối các khả năng trên | WAA-01 với tool contract, state machine, giới hạn bước, `pending_action`; trace UI | ≥30 trace: chọn tool đúng ≥90%, dừng đúng ở bước SAL 100%, không tác động ngoài quyền | L |
| **S6** Báo cáo & phân tích | Giám sát và điều hành | MAA-05 (sớm, từ S1); metric registry + endpoint; MAA-02, WAA-05; MAA-01 nếu chọn | Số liệu khớp truy vấn chuẩn 100%; pilot 10 ngày | M–L |
| **S7** Tùy chọn | Theo Mock Project/dữ liệu | IDP-*, PAD-*, WAA-04… | Theo thẻ từng yêu cầu | — |
| **S8** Hardening & pilot | Sẵn sàng vận hành | Test prompt injection + chéo vai trò (AINFR-05); p95 ≤ 8 s (AINFR-03); ngân sách/chi phí (AINFR-06); diễn tập rollback prompt/model/index và kill switch (AINFR-07); pilot với feedback; báo cáo go-live (AINFR-09) | Checklist go-live ký; model card + kết quả theo nhóm case + phân tích lỗi | M–L |

Thứ tự: S0 → S1 → (S2 ∥ S3) → S4 → S5 → S6 → S8; S7 chen vào khi đủ điều kiện. MAA-05 bắt đầu ngay từ S1 vì mọi use case đều ghi trace/feedback vào đó.

## 2.1 Phạm vi chốt Stage 2 (`D-45` — 18/28 chức năng), Ngữ cảnh học thuật (`D-47`), Tái sử dụng (`D-48`) & Gemini Hardening (`D-49`)

- **Ngữ cảnh học thuật & Dual-Backend (`D-47`):** Dự án học thuật sử dụng dữ liệu tổng hợp/UAT, giảm tải thủ tục hành chính doanh nghiệp (DPA/hội đồng), nhưng **giữ vững 100% quy tắc nghiệp vụ SRS/BR, PII masking (`D-35`), A0/A1 không ghi DB (`D-29`) và RBAC ủy quyền (`D-30`)**. Toàn bộ `ai_enhancement/` hỗ trợ song song `gemini` (Gemini Developer API) và `rule` (offline deterministic, không cần mạng/API key) để test/CI và bảo vệ đồ án chạy ổn định tuyệt đối.
- **Tái sử dụng có chọn lọc (`D-48`):** Viết lại sạch cho domain Logistics bên trong `ai_enhancement/` dựa trên các pattern đã kiểm chứng từ `AI Agent Development` (Gemini hybrid gateway, bounded orchestrator, JSON-Schema/RBAC dispatcher, redacted trace, RAG versioning + claim-evidence check) và `RAG ( Done )` (versioned index + `active_index.json` hot-rollback + VN trigram baseline, VN entity extractor cục bộ, VN prompt-injection guard, JSONL eval harness).
- **Gemini API Hardening bắt buộc (`D-49`):** Tắt retry ẩn của SDK (`retry_options=attempts=1` + timeout rõ ràng), chuyển đổi JSON Schema Draft 2020-12 → OpenAPI Schema (`types.Schema.model_validate`) kèm fallback plain-JSON khi gặp 400, cấu hình `ThinkingConfig` theo dòng model (`thinking_budget=0` cho 2.5 Flash; `LOW/MINIMAL` cho 3.x/4.x) kèm fallback `None` khi gặp 400, live model discovery (`models.list`) + multi-hop failover (≤4 bước) khi gặp 404/503/504 + endpoint kiểm tra `/api/llm/check`, che `AIza...` trong mọi log lỗi, và giữ Round-1 safety guard + telemetry `backend="rule"` trung thực.
- **18 yêu cầu `APPROVED` & trình tự thực thi (`S0 → S8`):**
  - `Phase 1.1` **(ĐÃ HOÀN THÀNH):** `H-09` AI UI proxy (`/ui/ai/slot/{slot}`, `/ui/ai/feedback`), `GET /api/v1/attachments` + `/download`, `GET /api/v1/bookings`, alias `/completeness`, `/timeline`, `/feature-flags`, sự kiện `surcharge.proposed` & `attachment.added`, sửa UUID `run_id`.
  - `S0`: Đóng gói bộ tài liệu tri thức chuẩn v1.0 (`Business_Documents` từ SRS + CMS + `TPL-TRN-001`) và chốt định nghĩa thẻ/ngưỡng cho 18 chức năng (`14_AI_REQUIREMENT_CARDS.md`).
  - `S1`: Dựng `ai_enhancement/` độc lập: FastAPI AI Gateway, AI DB schema (`ai_runs`, `ai_feedback`, `ai_pending_actions`, `ai_outbox_offset`, `ai_registry`), `phase1_client` (Bearer + `X-Delegation`), PII masker (`D-35`), `LLMClient` dual-backend (`rule` + `gemini` theo `D-49`), **`MAA-05`** telemetry/cost, stub slot end-to-end & kill-switch test.
  - `S2`: Bộ dữ liệu đánh giá tổng hợp tiếng Việt (`dev` + `holdout` JSONL), `ai_export_*` anonymized views (`H-07`), baseline phi-ML (VN trigram RAG + local VN extractor + rule router) và harness chấm điểm tự động.
  - `S3`: Knowledge Service + RAG (versioned bundle + `active_index.json` hot-rollback + `ACTIVE`/`SUPERSEDED` resolver + claim-evidence check + `access_level` filter) → **`OKA-01`**, **`OKA-02`**, **`OKA-04`**.
  - `S4`: NLP tiếp nhận (local deterministic VN extractor + PII masker + VN prompt-injection guard + Gemini structured output + `rule` fallback) → **`SRI-01`**, **`SRI-02`**, **`SRI-03`**, **`SRI-04`**, **`SRI-05`**.
  - `S5`: Bounded Agent Orchestrator + JSON-Schema/RBAC Tool Dispatcher + `pending_action` preview/confirm flow → **`WAA-05`** (đối soát `I-1..I-6` trước), **`WAA-01`**, **`WAA-02`**.
  - `S6`: Chứng từ & bất thường theo rule/API + Báo cáo điều hành trên `v_dashboard_*`/`/metrics` & `outbox_events` → **`IDP-02`**, **`IDP-04`**, **`PAD-04`**, **`PAD-05`**, **`MAA-01`**, **`MAA-02`**.
  - `S7`: **Bỏ qua** toàn bộ 10 mục `DEFERRED` (`OKA-03`, `IDP-01/03`, `PAD-01..03`, `WAA-03/04`, `MAA-03/04`).
  - `S8`: Hardening & Báo cáo học thuật: bộ test prompt-injection tiếng Việt, ma trận phân quyền chéo vai trò (`SAL/DSP/WHS/FIN/MGR/ADM/PUBLIC`), đo p95 ≤ 8s, diễn tập kill switch/rollback, so sánh số liệu **Baseline (`rule`) vs AI (`gemini`)** & xuất model cards cho đủ 18 mục.

## 3. Vòng đời một yêu cầu AI

`PROPOSED → APPROVED` (thẻ đủ 7 mục) `→ IN_BUILD → IN_EVAL` (đạt ngưỡng trên tập test, không dùng dev) `→ PILOT` (nhóm người dùng qua `allowed_roles`) `→ LIVE` hoặc `RETIRED` (tắt flag, giữ dữ liệu theo quy định). Mọi bước chuyển ghi vào registry.

## 4. Đội và vai trò (Proposal §3)

| Vai trò | Việc | Ghi chú |
|---|---|---|
| Product Owner | Mục tiêu, phạm vi, mức tự động hóa, ngưỡng nghiệm thu | Q-17 |
| Process Owner | Rule, dữ liệu chuẩn, case nghiệp vụ, quyền phê duyệt, duyệt dataset | Q-17 |
| AI/ML Engineer | Pipeline, prompt/retrieval/mô hình, đánh giá, giám sát | |
| Data Steward | Nguồn, chất lượng, nhãn, thời hạn lưu, quyền sử dụng dữ liệu | Q-20 |
| Application Team | Hook Phase 1, UI, API, audit, vận hành | |
| End User/Reviewer | Rà soát, sửa, phản hồi, xác nhận | SAL/DSP/WHS/FIN/MGR |

Nếu đội nhỏ, một người có thể kiêm nhiều vai nhưng phải ghi rõ trong thẻ yêu cầu, đặc biệt không tự duyệt nhãn do chính mình tạo.

## 5. Rủi ro chính

| Rủi ro | Biện pháp |
|---|---|
| Không có Mock Project/Business_Documents | S0 chặn; T1 giảm xuống SRI + MAA-05 nếu thiếu tài liệu |
| Thiếu dữ liệu thật/lịch sử | Bộ sinh dữ liệu có nhãn; ghi rõ giới hạn trong model card; ưu tiên rule/thống kê; không nghiệm thu dự báo bằng dữ liệu tổng hợp |
| Prompt injection từ form công khai | Tool chỉ-đọc, dữ liệu ≠ chỉ dẫn, schema + validation, bộ test injection trong CI |
| Lộ dữ liệu giữa các vai trò | Ủy quyền theo người dùng, lọc retrieval theo classification, test ma trận vai trò |
| PII ra ngoài | Masking ở gateway, extractor local cho định danh, log đã che, không fine-tune mặc định |
| Chi phí/độ trễ mô hình | Ngân sách + giới hạn bước; model nhỏ hơn cho tác vụ đơn giản; tác vụ dài chạy nền |
| Ngưỡng chỉ tiêu quá cao hoặc chưa phù hợp | Chốt ngưỡng cùng Process Owner ở S0; báo cáo theo nhóm case thay vì một con số |
| Phạm vi trôi | Chỉ build yêu cầu APPROVED; thẻ là hợp đồng |

## 6. Điều kiện go-live Stage 2 (tóm tắt AINFR-09)

Mỗi tính năng LIVE có: dataset được duyệt + baseline + kết quả theo nhóm case + phân tích lỗi + model card; test chéo vai trò/injection đạt; kill switch và rollback đã diễn tập; dashboard chất lượng/chi phí; kế hoạch theo dõi drift và review định kỳ; fallback thủ công xác nhận.
