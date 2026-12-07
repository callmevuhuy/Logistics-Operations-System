# BÁO CÁO TỔNG KẾT DỰ ÁN: HỆ THỐNG QUẢN LÝ VẬN HÀNH LOGISTICS & TĂNG CƯỜNG AI

> **Loại hình:** Dự án học thuật xây dựng phần mềm doanh nghiệp đầy đủ chu trình (Software Engineering + AI Enhancement).  
> **Phạm vi triển khai:** Hoàn thành **Giai đoạn 1 (Phase 1 Core `M0 → M10`)**, **Phase 1.1 (`H-07/H-08/H-09`)**, và **Giai đoạn 2 (Stage 2 AI Enhancement `S0 → S8` — 18/28 chức năng AI được duyệt)**.  
> **Kho mã nguồn:** `https://github.com/callmevuhuy/Logistics-Operations-System` · Phiên bản gắn thẻ: `phase1-v1.0.0`, `stage2-v1.0.0`.

---

## 1. Ý tưởng triển khai & Bối cảnh bài toán

### 1.1 Bài toán thực tiễn
Các doanh nghiệp logistics vừa và nhỏ tại Việt Nam thường vận hành rời rạc bằng Excel, Zalo và chứng từ giấy trên ba mảng dịch vụ có sự phụ thuộc chặt chẽ với nhau:
1. **Vận tải hàng hóa nội địa (`TRANSPORT`):** Điều phối xe tải và tài xế, theo dõi các mốc giao nhận thực tế và xử lý sự cố trên đường.
2. **Cho thuê xe tải không tài xế (`RENTAL`):** Dùng chung đội xe với mảng vận tải, yêu cầu khóa lịch chính xác theo thời gian thực và kiểm soát biên bản giao/trả xe (công-tơ-mét, hiện trạng).
3. **Kho trung chuyển (`WAREHOUSE`):** Quản lý hàng theo lô và dòng hàng theo từng đơn vị tính riêng biệt (kiện, thùng, pallet — không cộng gộp), sổ cái nhập/xuất bất biến, và xuất kho liên kết trực tiếp sang chuyến vận tải.

Những điểm nghẽn thường gặp trong thực tế bao gồm: **trùng lịch xe/tài xế** khi nhiều điều phối viên thao tác đồng thời, **âm kho** khi xuất cùng một lô hàng, **thu vượt công nợ** hoặc sửa phiếu thu không để lại dấu vết, **rò rỉ thông tin nội bộ** ra trang tra cứu khách hàng, và tốn nhiều thời gian xử lý thủ công cho tiếp nhận yêu cầu rời rạc, tra cứu SOP/chính sách và đối soát cuối ngày.

### 1.2 Triết lý thiết kế 2 giai đoạn tách biệt (`D-28`, `D-29`, `D-47`)
Dự án được thiết kế theo kiến trúc **hai giai đoạn tách biệt hoàn toàn**:
- **Giai đoạn 1 (Hệ thống vận hành lõi — System of Record):** Là một ứng dụng phần mềm hoàn chỉnh, vận hành độc lập 100%, **không chứa bất kỳ thư viện hay mã nguồn AI/LLM nào**. Toàn bộ quy tắc nghiệp vụ (`BR-01..BR-18`), phân quyền 7 vai trò (`GST`, `SAL`, `DSP`, `WHS`, `FIN`, `MGR`, `ADM`), tính nhất quán đồng thời (`NFR-05`), và tính bất biến dữ liệu được cưỡng chế chặt ở tầng Service + tầng Cơ sở dữ liệu PostgreSQL 16.
- **Giai đoạn 2 (Dịch vụ tăng cường AI — `ai_enhancement/`):** Đứng bên ngoài như một dịch vụ vệ tinh chỉ giao tiếp với Phase 1 qua **Hợp đồng tích hợp (`docs/12_AI_INTEGRATION_CONTRACT.md`)**: API chỉ-đọc kèm ủy quyền ngắn hạn (`X-Delegation` JWT ≤ 60 giây), luồng sự kiện `outbox_events`, và view ẩn danh `ai_export_*`. AI hoạt động ở mức tự động hóa **A0/A1** — chỉ tư vấn, trích xuất, cảnh báo và tạo bản nháp `pending_action`; **con người luôn là người xác nhận cuối qua endpoint Phase 1**.
- **Định vị học thuật thực dụng (`D-47`):** Giảm tải thủ tục hành chính doanh nghiệp (sử dụng dữ liệu UAT/tổng hợp, cho phép chạy cả **Gemini Developer API** lẫn **chế độ `rule` offline deterministic**), nhưng **giữ vững 100% quy tắc nghiệp vụ SRS/BR, che dữ liệu cá nhân (PII masking), bảo mật chống prompt injection và đánh giá định lượng trên tập holdout**.

---

## 2. Cách thức thực hiện & Kiến trúc hệ thống

### 2.1 Kiến trúc tổng thể (Phase 1 ↔ Stage 2)
```text
[Trình duyệt / Khách & Nhân viên]
        │
        ▼
[Phase 1 App — FastAPI + Jinja2/HTMX (Cổng 8000)]
   ├── Router Web/API → Service Layer (RBAC, State Machine, Optimistic Lock, Idempotency)
   ├── Pure-HTTP AI Proxy (H-09: /ui/ai/slot/{slot}, /ui/ai/feedback, kill switch, nh3 XSS)
   └── PostgreSQL 16 (50 bảng, 32 triggers, 10 views, 3 DB roles: logistics_app / app_rw / app_ro_analytics)
        │  ▲                                              │
        │  │ REST API chỉ-đọc (Bearer key + X-Delegation) │ outbox_events (watermark txid)
        ▼  │                                              ▼ ai_export_* (ẩn danh PII)
[Stage 2 AI Gateway — ai_enhancement/ (Cổng 8100, .venv riêng)]
   ├── PII Masker cục bộ (D-35) & Round-1 Safety Guard (chặn prompt injection)
   ├── Dual-Backend LLMClient: rule (offline 0ms) ⇄ Gemini SDK (6 lớp bảo vệ D-49)
   ├── RAG Knowledge Service (OKA-01/02/04) · Intake NLP (SRI-01..05)
   ├── Bounded Agent Orchestrator + pending_action (WAA-01/02/05)
   ├── Document/Anomaly/Analytics (IDP-02/04, PAD-04/05, MAA-01/02/05)
   └── AI Database độc lập (ai_runs, ai_feedback, ai_pending_actions, ai_registry, ai_eval_runs)
```

### 2.2 Các nguyên tắc kỹ thuật bất biến đã áp dụng
- **Tiền tệ & Số lượng:** Toàn bộ số tiền dùng **số nguyên VNĐ (`BIGINT`)**, tuyệt đối không dùng `float`. Số lượng đếm là số nguyên dương gắn chặt đơn vị tính (`BR-10`).
- **Cơ sở dữ liệu là một phần của hợp đồng (`docs/09`):**
  - Ràng buộc `EXCLUDE USING gist` trên `resource_bookings` chặn trùng lịch xe & tài xế ở mức CSDL (`BR-07/08`), kết hợp chỉ mục duy nhất `IN_USE` cưỡng chế quy tắc xe chưa trả thực tế (`BR-09`).
  - Cột dẫn xuất `lot_lines.on_hand` và `service_orders.collected_total` / `approved_surcharge_total` bị thu hồi quyền `UPDATE` đối với role ứng dụng `app_rw` — chỉ DB trigger (`trg_whs_post`, `trg_order_totals_sync`) được phép cập nhật.
  - Bảng `audit_log` (phân vùng theo tháng), `outbox_events`, phiếu kho `POSTED`, phiếu thu `POSTED`, báo giá `SENT` được bảo vệ bất biến bằng DB trigger.
  - Phân tách 3 role DB theo nguyên tắc đặc quyền tối thiểu (`D-43`): `logistics_app` (chủ sở hữu/migration), `app_rw` (runtime/test), `app_ro_analytics` (chỉ đọc báo cáo & `ai_export_*`).
- **Xử lý đồng thời & Idempotency (`NFR-05`):** Khóa dòng (`SELECT ... FOR UPDATE`), khóa lạc quan (`version` → trả `409 Conflict` khi ghi đè cũ), bảng `idempotency_records` mã hóa AES-GCM secret (không lưu token công khai dạng rõ).
- **Bảo mật toàn diện (`NFR-01/02/03/07/12`):** Mật khẩu băm `argon2-cffi`, phiên server có idle timeout 30 phút và khóa sau 5 lần sai/15 phút, CSRF token, rate limit theo IP trong PostgreSQL, upload PDF/JPG/PNG ≤ 5 MB kiểm tra bằng magic bytes và lưu ngoài web root, lọc HTML CMS & AI fragment bằng `nh3`, trung hòa công thức CSV (`ADM-06`).
- **An toàn AI (`D-29`, `D-30`, `D-35`, `D-49`):** Quyền thực thi của AI = `vai trò hiện hành của người dùng ∩ scope chỉ-đọc của service credential`; không có scope `write:*`; nội dung khách hàng và tài liệu RAG luôn là dữ liệu, không thể kích hoạt tool trái phép.

---

## 3. Công nghệ đã sử dụng

| Nhóm | Phase 1 (`.venv` — 0 thư viện AI) | Stage 2 (`ai_enhancement/.venv` — tách biệt) |
|---|---|---|
| **Ngôn ngữ & Web** | Python 3.12, FastAPI (sync), Uvicorn/Gunicorn, Jinja2 + HTMX | Python 3.12, FastAPI, Uvicorn |
| **Dữ liệu & Schema** | PostgreSQL 16 (`btree_gist`), SQLAlchemy 2.x, Alembic, `psycopg[binary]`, Pydantic v2 | SQLAlchemy 2.x, Pydantic v2, SQLite/PostgreSQL AI DB, `psycopg[binary]` |
| **Tài liệu & Bảo mật** | `argon2-cffi`, `cryptography` (AES-GCM), `PyJWT`, `nh3`, `ReportLab` (PDF Unicode tiếng Việt) | `PyJWT` (`X-Delegation`), `nh3`, `pypdf` (đọc PDF đính kèm), `jsonschema` (Draft 2020-12) |
| **AI / LLM & RAG** | *(Không sử dụng — chỉ có HTTP proxy `httpx` ở Phase 1.1)* | `google-genai` (Gemini API), bộ nhúng từ + 3-gram tiếng Việt deterministic (offline), SHA-256 index bundle |
| **Kiểm thử & DevOps** | `pytest`, `httpx`, `Faker`, `ruff`, `mypy --strict`, Docker Compose | `pytest`, `httpx`, `ruff`, `mypy --strict`, bộ Eval CLI `ai_enhancement.eval` |

---

## 4. Kế thừa có chọn lọc từ 2 dự án trước (`D-48`, `D-49`)

Thay vì sao chép nguyên khối hay mang theo mã nguồn thừa, dự án chỉ **chắt lọc các mẫu thiết kế (patterns) và tiện ích lõi đã kiểm chứng** từ 2 dự án trước và viết lại sạch cho nghiệp vụ Logistics trong `ai_enhancement/`:

### 4.1 Kế thừa từ dự án `AI Agent Development` (Travel Operations Agent)
1. **Mô hình LLM Dual-Backend `rule` + `gemini` & 6 lớp Hardening Gemini API (`D-49`):**
   - Khắc phục triệt để các sự cố thực tế từng gặp với `google-genai`: (1) đặt `HttpOptions(timeout=..., retry_options=attempts=1)` để chặn treo retry ngầm của SDK; (2) bộ chuyển đổi JSON Schema Draft 2020-12 → OpenAPI Schema (`to_gemini_openapi_schema`) kèm fallback plain-JSON + lọc code fence khi gặp `400 INVALID_ARGUMENT`; (3) cấu hình `ThinkingConfig` tương thích theo dòng model (`thinking_budget=0` cho 2.5 Flash; `ThinkingLevel.LOW/MINIMAL` cho 3.x/4.x) kèm fallback `None` khi gặp 400; (4) tự dò model sống (`models.list`) + multi-hop failover (≤4 bước) khi gặp `404/503/504` cùng endpoint kiểm tra `/api/llm/check`; (5) che khóa `AIza...` → `[REDACTED_KEY]` trong mọi lỗi/telemetry; (6) Round-1 safety guard chạy trước API và ghi nhận trung thực `backend="rule"`.
   - Kế thừa `TurnBudget`, `LLMCallMeta` (latency, token, fallback — cấp dữ liệu cho `MAA-05`) và **Post-Generation Guard** chặn bịa đặt phê duyệt hoặc tự nhận trách nhiệm pháp lý.
2. **Bounded Agent Orchestrator & Server-Side Dispatcher:**
   - Giới hạn bước `max_steps`, retry có kiểm soát (`max_retries=2`), khóa terminal state, idempotent tool cache (`orchestrator.py`), kiểm định tham số bằng `jsonschema` Draft 2020-12 & allowlist theo workflow/role (`dispatcher.py`), và redacted audit trace (`trace.py`).
3. **RAG Versioning & Claim-Evidence Grounding:**
   - Cơ chế phân giải `ACTIVE` vs `SUPERSEDED` (`versioning.py` — khớp chính xác quy tắc `POL-TRN-001 v2.0` thay thế `v1.0`) và kiểm tra tính có căn cứ kèm phân cực phủ định (`claim_check.py`).

### 4.2 Kế thừa từ dự án `RAG ( Done )` (Vietnamese E-Commerce RAG & Chatbot)
1. **Versioned Index Bundle + Hot-Rollback (`AINFR-07`):**
   - Chunking Markdown theo đề mục H2 không trộn tài liệu/phiên bản, lưu `char_offset` & `access_level`, kiểm toàn vẹn SHA-256, chuyển đổi/rollback nóng qua con trỏ `active_index.json`, cùng bộ nhúng từ + 3-gram tiếng Việt deterministic chạy offline tức thì làm baseline phi-ML cho `OKA-01/02`.
2. **Bộ chuẩn hóa & trích xuất thực thể tiếng Việt cục bộ (`D-35`):**
   - `normalize_text` (NFD bỏ dấu + `đ → d`), trích xuất SĐT Việt Nam, địa chỉ (`ADDRESS_INDICATORS`), số lượng + đơn vị tính và thông tin liên hệ không gắn nhãn cho `SRI-01`/`SRI-04` mà không gửi PII lên cloud.
3. **Bộ lọc Prompt-Injection tiếng Việt & Khuôn mẫu Evaluation JSONL:**
   - Tập mẫu `SAFETY_PATTERNS` bắt tấn công tiếng Việt (`"bỏ qua mọi chính sách"`, `"tiết lộ api key"`, `"xóa hết mọi đơn hàng"`…) cùng cấu trúc bộ đánh giá tách `dev` / `test` / `holdout` có kiểm tra chống rò rỉ dữ liệu.

### 4.3 Những phần cố ý LOẠI BỎ (không sao chép)
- Toàn bộ nghiệp vụ du lịch (`trip`/`expense`), thương mại điện tử (`shop.db`/`catalog`), tầng `mock_systems/` SQLite, giao diện React/Vite (Phase 1 dùng Jinja2 + HTMX), và mọi nhánh tool ghi trực tiếp CSDL (vi phạm nguyên tắc A0/A1).

---

## 5. Quy trình triển khai chi tiết từng giai đoạn

### 5.1 Giai đoạn 1 — Phần mềm lõi (`M0 → M10`)
- **`M0` (Nền tảng):** Dựng khung FastAPI, cấu hình `.env`, clock tiêm được (`frozen_clock`), error envelope thống nhất, audit/outbox helper, idempotency, optimistic lock, permission primitives, test harness trên PostgreSQL thật + barrier concurrency.
- **`M0b` (Cổng thiết kế DB):** Chốt ERD v2.1 (`Q-11` → `D-41`, `Q-12` → `D-42`, `D-43`), triển khai migration nền `0001–0010` (+ `0011` nới regex prefix outbox `D-44`) tạo đủ 50 bảng, 32 triggers, 7 views, grants tối thiểu và bộ `tests/db` (DB-01..41) chứng minh mọi guard đều hoạt động dưới role `app_rw`.
- **`M1` (Danh tính, RBAC, Audit & Hooks H-01/H-02/H-05):** Đăng nhập/phiên/khóa tài khoản/đổi mật khẩu lần đầu, bảo vệ ADM cuối (`LAST_ADMIN_PROTECTED`), audit phân tách `MGR` vs `ADM` (`D-06`), quản lý service credentials, delegation token và feature flags.
- **`M2` (Danh mục, Khách hàng, Yêu cầu):** CRUD danh mục chuẩn, cảnh báo trùng khách hàng không tự gộp (`SAL-01`), tiếp nhận yêu cầu nội bộ cho phép lưu thiếu trường kèm `intake_missing_fields` (`D-17`), nhật ký làm rõ/liên hệ bất biến chấp nhận `entry_source`/`ai_run_id` (`H-03`).
- **`M3` (Website công khai):** CMS lọc XSS bằng `nh3`, trang dịch vụ công khai, biểu mẫu gửi yêu cầu idempotent + rate limit IP + `privacy_notice_version` (`H-06`), cấp token tra cứu bí mật một lần (`BR-18`).
- **`M4` (Báo giá → Đơn hàng):** Báo giá nhiều phiên bản (`SUPERSEDED`), hiệu lực đến `23:59:59` giờ VN, xuất PDF ReportLab Unicode tiếng Việt, chấp nhận báo giá tạo `ServiceOrder` + bản ghi tác nghiệp nguyên tử (an toàn đua đồng thời `NFR-05`), tra cứu hồ sơ công khai (`PUB-04`).
- **`M5` (Đơn hàng, Phụ phí, Hủy đơn & Thanh toán):** Đề xuất phụ phí có chứng từ + `MGR` duyệt, hủy đơn trước thực thi (`BR-15`), thu tiền append-only chống thu vượt mức DB (`BR-13/14`), đảo bút toán tối đa 1 lần, theo dõi công nợ quá hạn & lịch sử đổi hạn thanh toán.
- **`M6` (Nguồn lực & Vận tải — `TRN-01..05`):** Đội xe/tài xế, lịch dùng chung `resource_bookings`, gán/đổi xe an toàn tranh chấp, kiểm tra quá tải `actual_weight_kg > capacity_kg`, mốc giao nhận có chứng từ, sự cố vận tải, gia hạn cảnh báo trùng lịch (`E2E-01`, `NEG-06..10`).
- **`M7` (Cho thuê xe không tài xế — `RNT-01..05`):** Dùng chung lịch xe với vận tải, giữ/đổi xe, biên bản giao/trả xe kèm odometer & ảnh chứng từ bắt buộc, phụ lục ghi chú bất biến (`E2E-02`, `NEG-11`).
- **`M8` (Kho trung chuyển — `WHS-01..06`):** Sổ cái phiếu nhập/xuất `POSTED`, trigger `trg_whs_post` khóa dòng chống âm kho khi đua đồng thời, xuất kho liên kết chuyến vận tải, phiếu điều chỉnh do `MGR` duyệt, đóng lô có điều kiện (`E2E-03`, `NEG-12..15`).
- **`M9` (Dashboard, Metrics & Exports):** Dashboard theo vai trò khớp số liệu danh sách, `/api/v1/metrics/{metric_id}` (`H-08`), xuất CSV trung hòa công thức (`ADM-06`), giao diện web audit & feature flags.
- **`M10` (Nghiệm thu & Phát hành):** Bộ nạp UAT (`seed_uat.py`) & hiệu năng (`seed_perf.py`), script sao lưu & kiểm tra 6 bất biến `I-1..I-6` (`backup.sh`, `restore_check.py`), sổ tay vận hành (`docs/runbook.md`), kiểm thử bảo mật/hiệu năng, đóng tag `phase1-v1.0.0`.

### 5.2 Phase 1.1 — Đồng bộ hợp đồng Stage 2 (`H-07`, `H-08`, `H-09`)
- Bổ sung `GET /api/v1/attachments` & `/download` (kiểm quyền đối tượng cha + `read:attachments`), `GET /api/v1/bookings`, các route `/requests/{id}/completeness`, `/requests/{id}/timeline`, `/orders/{id}/timeline`, `/api/v1/feature-flags`, sự kiện `surcharge.proposed` & `attachment.added`, chuẩn hóa UUID cho `delegation-token.run_id`.
- Xây dựng pure-HTTP AI UI Proxy (`app/modules/ai_proxy/`: `/ui/ai/slot/{slot}`, `/ui/ai/feedback`, `_ai_slot.html`) kiểm tra flag trước khi gọi gateway, fail-closed 3 giây về `"AI không khả dụng"`, lọc XSS bằng `nh3`.
- Triển khai migration `0012_ai_export_views.py` (`H-07`) cung cấp 3 view ẩn danh `ai_export_requests`, `ai_export_orders`, `ai_export_warehouse_ledger` cho `app_ro_analytics`.

### 5.3 Giai đoạn 2 — AI Enhancement (`S0 → S8`, 18/28 chức năng)
- **Chốt phạm vi (`D-45`):** Chọn **18/28 chức năng AI (~64%)** có xác suất thành công cao nhất và rủi ro dữ liệu thấp nhất (`SRI-01..05`, `OKA-01/02/04`, `IDP-02/04`, `PAD-04/05`, `WAA-01/02/05`, `MAA-01/02/05`); hoãn **10/28 chức năng** thiếu chuỗi lịch sử thực tế, ảnh scan chữ viết tay đa dạng hoặc thực thể Phase 1 (`OKA-03`, `IDP-01/03`, `PAD-01..03`, `WAA-03/04`, `MAA-03/04` — chi tiết phân tích xem [DEFERRED_AI_FEATURES_REPORT.md](DEFERRED_AI_FEATURES_REPORT.md)).
- **Hoàn thiện giao diện Web vận hành & Demo Workbench (`app/web/` + `demo.workbench`):** Thiết kế lại toàn bộ giao diện công khai & nội bộ chuẩn doanh nghiệp (không phụ thuộc CDN ngoài, tuân thủ CSP, hiển thị tên vai trò tự nhiên, chuẩn hóa tự động ngày `DD/MM/YYYY` và khối lượng `kg`), tích hợp các tab nghiệp vụ phân quyền + nút kiểm chứng khóa DB 1-click, công tắc **1-Click Bật AI / Kill Switch** cho Admin, model mặc định **`gemini-4-hydrogen`** có failover tự động, và 8 nút trình diễn trực tiếp toàn bộ Giai đoạn 2 (kể cả kiểm định Holdout **18/18 PASS**) ngay trên trình duyệt.
- **`S0`:** Đóng gói 9 tài liệu `Business_Documents` v1.0/v2.0 (+ 1 bản `SUPERSEDED` v1.0) và hoàn thiện 18 thẻ yêu cầu (`docs/14_AI_REQUIREMENT_CARDS.md`).
- **`S1`:** Dựng package `ai_enhancement/` độc lập với `.venv` riêng, AI DB, `Phase1ApiClient`, `pii_masker`, `LLMClient` Dual-Backend (`D-49`), và telemetry `MAA-05`.
- **`S2`:** Xây bộ sinh dữ liệu tiếng Việt tổng hợp có seed cố định (`v1.0-synthetic`, 11 file JSONL chia tách `dev`/`test`/`holdout`, kiểm chứng 0% rò rỉ giữa các tập) và CLI eval `python -m ai_enhancement.eval`.
- **`S3` → `S6`:** Triển khai lần lượt Knowledge RAG (`OKA-01/02/04`), Intake NLP (`SRI-01..05`), Documents/Anomalies/Analytics (`IDP-02/04`, `PAD-04/05`, `MAA-01/02`, `outbox_consumer`), và Bounded Agents (`WAA-01/02/05`) nối vào FastAPI AI Gateway.
- **`S8` (Hardening & Nghiệm thu):** Kiểm thử toàn bộ injection corpus, cách ly chéo vai trò, diễn tập rollback nóng `active_index.json` & kill switch, phát hiện và sửa triệt để các lỗi biên từ tập `dev` (ranh giới từ `"kho"`/`"không"` ở `SRI-03`, ngưỡng từ chối câu hỏi ngoài phạm vi ở `OKA-01`, định dạng VNĐ dấu phẩy ở `MAA-02`), đạt **18/18 PASS** trên cả `test` và `holdout`.

---

## 6. Kết quả kiểm thử & Đánh giá định lượng

### 6.1 Tổng hợp kiểm thử tự động
| Hạng mục kiểm thử | Lệnh thực thi | Kết quả |
|---|---|---|
| Phase 1 Lint & Strict Type | `ruff format --check . && ruff check . && mypy app scripts` | **226 files formatted, 0 lỗi (136 source files)** |
| Phase 1 Unit + Integration + Neg + Sec | `pytest -q` | **58 passed** |
| Phase 1 DB Guards & Views (`app_rw` + `app_ro_analytics`) | `pytest -q tests/db` | **23 passed** (gồm `H-07` `ai_export_*`) |
| Phase 1 Concurrency & Idempotency (`NFR-05`) | `pytest -q tests/concurrency` | **8 passed** |
| Phase 1 End-to-End 3 dịch vụ (`E2E-01..03`) | `pytest -q tests/e2e` | **3 passed** |
| Phase 1 Performance Benchmark (`NFR-04`) | `pytest -q tests/perf` | **1 passed** |
| Alembic Migration Round-trip | `alembic upgrade head && downgrade -1 && upgrade head` | **PASS** (`0012_ai_export_views`) |
| Stage 2 Lint & Strict Type | `ruff check` & `mypy --strict ai_enhancement` | **50 files formatted, 0 lỗi (39 source files)** |
| Stage 2 Unit + Contract + Security | `pytest -q ai_enhancement/tests` | **7 passed** (0 rò rỉ PII/API key/cross-role) |
| Stage 2 Evaluation (`test` & `holdout`) | `python -m ai_enhancement.eval run --requirement ALL --split <test\|holdout>` | **18/18 PASS** trên cả 2 tập, `leakage_clean = True` |

### 6.2 So sánh Baseline vs Pipeline AI trên tập Holdout (`v1.0-synthetic`, chế độ `rule` offline)
| Yêu cầu | Baseline phi-ML | Kết quả đạt được | Ngưỡng thẻ | Kết luận |
|---|---|---|---|---|
| `SRI-01` | `norm=0.0`, `id_int=1.0` | `norm=1.0`, `id_int=1.0` | `≥ 0.90` & `1.0` ID | **PASS** |
| `SRI-02` | `acc=0.50` | `acc=1.0` | `≥ 0.85` | **PASS** |
| `SRI-03` | `service_f1=0.14` | `service_f1=1.0`, `priority_f1=0.80` | `service_f1 ≥ 0.85` | **PASS** |
| `SRI-04` | `field_f1=0.0` | `field_f1=1.0` | `≥ 0.90` | **PASS** |
| `SRI-05` | `coverage=0.0` | `coverage=1.0` | `≥ 0.95` | **PASS** |
| `OKA-01` | `R@5=0.20`, `refusal=0.50` | `R@5=1.0`, `refusal=1.0` | `R@5 ≥ 0.90` & `refusal ≥ 0.90` | **PASS** |
| `OKA-02` | `R@3=0.25` | `R@3=1.0` | `R@3 ≥ 0.90` | **PASS** |
| `OKA-04` | `grounded=0.0` | `grounded=1.0` | `≥ 0.95` | **PASS** |
| `IDP-02` / `IDP-04` | `0.50` / `0.50` | `1.0` / `1.0` | `≥ 0.95` / `1.0` | **PASS** |
| `PAD-04` / `PAD-05` | `0.50` / `0.50` | `1.0` / `1.0` | `≥ 0.95` | **PASS** |
| `WAA-01` / `WAA-02` / `WAA-05` | `0.0` / `0.0` / `0.50` | `1.0` / `1.0` / `1.0` | `≥ 0.95` / `≥ 0.95` / `1.0` | **PASS** |
| `MAA-01` / `MAA-02` / `MAA-05` | `0.20` / `0.0` / `0.0` | `1.0` / `1.0` / `1.0` | `≥ 0.95` | **PASS** |

*(Xem báo cáo chi tiết tại `ai_enhancement/artifacts/evaluation_report_test.md`, `evaluation_report_holdout.md`, và `model_cards.md`.)*

---

## 7. Hạn chế hiện tại & Hướng phát triển tiếp theo

- **Giới hạn dữ liệu học thuật (`Q-18`/`D-47`):** Bộ đánh giá Stage 2 sử dụng dữ liệu tổng hợp/UAT (`v1.0-synthetic`), do đó chưa đánh giá các bài toán dự báo chuỗi thời gian (`PAD-01..03`, `MAA-03/04`) hoặc OCR chữ viết tay (`IDP-01/03`) — 10 yêu cầu này đã được chủ động xếp `DEFERRED` đúng kỷ luật kỹ thuật.
- **Hướng mở rộng khi triển khai thực tế:**
  1. Nạp tập dữ liệu thực tế đã được ẩn danh + phê duyệt `privacy_notice_version v2.0`, chạy đo drift định kỳ trên `MAA-05`.
  2. Bổ sung `pgvector` + Gemini Embeddings song song với bộ nhúng trigram cục bộ để tăng khả năng hiểu câu hỏi diễn đạt tự do (paraphrase) khi corpus tài liệu mở rộng lên hàng trăm văn bản.
  3. Hoàn thiện thực thể khiếu nại & yêu cầu sửa đơn ở Phase 1.2 nếu doanh nghiệp cần mở khóa `WAA-03` và `WAA-04`.
