# BÁO CÁO DỰ ÁN GIAI ĐOẠN 2: HỆ THỐNG TĂNG CƯỜNG AI & DYNAMIC REACT AGENT CHO VẬN HÀNH LOGISTICS (`STAGE 2 — OVERHAUL v1.0.0`)

> **Phạm vi báo cáo:** Tài liệu này báo cáo **chuyên biệt cho Giai đoạn 2 (`ai_enhancement/` — 21 năng lực AI gồm 20 chức năng lõi đã triển khai đầy đủ `WAA-01..05` + Guest Policy RAG `/policies` + `WAA-06` Dynamic Bounded ReAct Agent, trạng thái `Academic Prototype` theo `D-52`)**. Hệ thống vận hành lõi **Giai đoạn 1 (Phase 1 Core)** được coi là **nền tảng có sẵn (System of Record)** cung cấp dữ liệu và cổng tích hợp chuẩn.  
> **Kho mã nguồn:** `https://github.com/callmevuhuy/Logistics-Operations-System` · Phiên bản gắn thẻ: `stage2-v1.0.0`, **`overhaul-v1.0.0`** (kèm bản Redo UI + `WAA-03`/`WAA-04`, Guest RAG `/policies` & Audit Log toàn diện).

---

## 1. Bối cảnh bài toán & Nền tảng Giai đoạn 1 có sẵn

### 1.1 Nền tảng có sẵn (Stage 1 Baseline) & Ranh giới tích hợp cứng (`D-29`, `D-51`, `D-54`)
Hệ thống vận hành lõi Giai đoạn 1 (cổng `8000`, PostgreSQL 16) vận hành độc lập 3 mảng nghiệp vụ gắn kết (**Vận tải hàng hóa**, **Cho thuê xe tải không tài xế**, **Kho trung chuyển**) với 7 vai trò (`Guest`, `Sales`, `Dispatcher`, `Warehouse`, `Finance`, `Manager`, `Admin`) và toàn bộ ràng buộc toàn vẹn ở tầng CSDL.

Giai đoạn 2 (`ai_enhancement/`, chạy **chỉ trên loopback nội bộ `127.0.0.1:8100`** trong `.venv` riêng, khởi chạy cùng Phase 1 bằng 1 lệnh `python scripts/run_demo.py`) đứng hoàn toàn bên ngoài và giao tiếp qua **Hợp đồng tích hợp (`docs/12_AI_INTEGRATION_CONTRACT.md`)**:
- **API chỉ-đọc + Ủy quyền JWT đã ký `roles` & `feature_key` (`D-54`):** Khóa dịch vụ `SERVICE` (`PHASE1_SERVICE_KEY`, chỉ có scope `read:*`) kết hợp JWT `X-Delegation` (HS256, thời hạn ≤ 60 giây). Gateway **bỏ qua mọi `?roles=` do client tự gửi**, fail-closed `403` nếu thiếu chữ ký `roles`, và **chặn phát lại (replay) bằng JTI (`ai_jti_seen` → `401 token_replayed`)**.
- **Bảo mật 100% endpoint Gateway (`D-51`):** `15/15` route nghiệp vụ/quản trị đều yêu cầu xác thực (chỉ `/healthz` tối giản công khai), JTI commit tức thì (`< 1 ms`) chống replay & không khóa đa luồng; `/api/llm/*` (gồm đổi nóng Backend/phiên bản Gemini `POST /api/llm/config`) và `/api/v1/eval/*` khóa riêng `Admin` kèm rate limit `5 lần/phút`; loại bỏ hoàn toàn rò rỉ stack trace / lỗi SQL.
- **Pure-HTTP UI Proxy (`H-09`):** Phase 1 kiểm tra cờ tính năng trước khi gọi cổng `8100`, lọc XSS HTML bằng `nh3`, hạ cấp **Fail-Closed** về `"AI không khả dụng."` khi AI gặp sự cố, và ghi dấu rõ hành động **`AI_KILL_SWITCH`** / **`AI_ENABLE_ALL`** vào bảng `audit_log` mỗi khi Admin bật/tắt AI.
- **Mức tự động hóa A0 / A1:** AI chỉ tư vấn, trích xuất, cảnh báo, điều tra (`A0`) hoặc tạo bản nháp `pending_action` (`A1`) được duyệt nguyên tử (**atomic SQL UPDATE**, chống tranh chấp 8 luồng) — **con người luôn là người xác nhận cuối** kèm `Idempotency-Key`, `entry_source=AI_ASSISTED`, `ai_run_id`.

### 1.2 Mục tiêu của Giai đoạn 2 & Đợt Overhaul `P-1 → P5`
1. Giải quyết 6 nhóm điểm nghẽn vận hành thủ công (tiếp nhận tin nhắn tiếng Việt lộn xộn, tra cứu SOP bản mới nhất, đối chiếu chứng từ/sự cố, phát hiện bất thường kho/liên module, tổng hợp điều hành & đối soát cuối ngày, và **điều tra đa bước tự chủ `WAA-06`**).
2. Nâng chuẩn kỹ thuật từ mức thử nghiệm lên mức **bảo mật chặt (`P0`), đo kiểm trung thực trên tập holdout viết tay khóa SHA-256 (`P1`), minh bạch dữ liệu mô phỏng vs dữ liệu thật (`P2`), trực quan hóa `Agent Execution Trace` (`P3`), bổ sung Dynamic ReAct Agent thật (`P4`), và kiến trúc LLM mô-đun sạch (`P5`)**.

---

## 2. Danh mục đầy đủ 21 Yêu cầu chức năng Stage 2 đã triển khai (`20 lõi + WAA-06`)

Từ 28 yêu cầu AI đề xuất ban đầu trong SRS Giai đoạn 2, dự án đã triển khai **20 chức năng lõi** (sau đợt Redo đã mở rộng triển khai đầy đủ cả **`WAA-03` Phân luồng Khiếu nại** và **`WAA-04` Rà soát & Phân tích Thay đổi đơn** trên nền `communication_logs` / `orders` / `due-date` hiện có) cùng **`WAA-06` (`D-50`)** cho năng lực **Dynamic Bounded ReAct Agent**:

| # | Mã yêu cầu | Tên chức năng AI | Vai trò mục tiêu | Mức độ | Điểm tích hợp / Slot UI | Cơ chế bảo vệ & Ràng buộc chính | Kiểm định định lượng |
|---|---|---|---|---|---|---|---|
| 1 | **`SRI-01`** | Chuẩn hóa văn bản yêu cầu tiếng Việt | `Sales`, `Manager` | `A1` | `request.detail.assist` · `demo.workbench` | Bảo toàn 100% mã 6 chữ số (`REQ/ORD/TRP/QTE-...`), biển số; che PII `D-35` | Hand-written `1.0` (`[0.89, 1.0]`, **PASS**) |
| 2 | **`SRI-02`** | Phát hiện yêu cầu / khách hàng trùng lặp | `Sales`, `Manager` | `A0` | `request.list.badges` · `request.detail.assist` | Chỉ cảnh báo ứng viên trùng, không tự gộp bản ghi | Hand-written `0.9333` (`[0.79, 0.98]`, **PASS**) |
| 3 | **`SRI-03`** | Phân loại dịch vụ, ý định & độ ưu tiên | `Sales`, `Manager` | `A1` | `request.list.badges` · `request.detail.assist` | Nhãn `D-40`; `rule` offline + `gemini-3.5-flash-lite` cho ca mơ hồ | Hand-written: `rule 0.567` → **`gemini 0.804`** *(minh bạch `<0.85`)* |
| 4 | **`SRI-04`** | Trích xuất trường nghiệp vụ cục bộ | `Sales`, `Manager` | `A1` | `request.detail.assist` · `demo.workbench` | Bóc tách SĐT, địa chỉ, tải trọng, ngày giờ cục bộ; ẩn trường tin cậy thấp | Hand-written `0.975` (`[0.93, 0.99]`, **PASS**) |
| 5 | **`SRI-05`** | Sinh kế hoạch & câu hỏi làm rõ trường thiếu | `Sales`, `Manager` | `A1` | `request.detail.assist` · `demo.workbench` | Bám sát 100% `/api/v1/requests/{id}/completeness` (`D-17`) | Hand-written `1.0` (`[0.89, 1.0]`, **PASS**) |
| 6 | **`OKA-01`** | Hỏi đáp Tri thức vận hành & Chính sách (RAG) | 5 vai trò + `Public` | `A0` | `request.detail.knowledge` · `demo.workbench` | Lọc quyền trước truy hồi (`public/staff/mgr_admin`); loại `v1.0 SUPERSEDED` | Hand-written `0.9722`, refusal `1.0` (**PASS**) |
| 7 | **`OKA-02`** | Tìm kiếm SOP & Biểu mẫu theo tình huống | 5 vai trò nội bộ | `A0` | `request.detail.knowledge` · `order.detail.assistant` | Chỉ trả tài liệu `ACTIVE`, kèm mã biểu mẫu (`TPL-TRN-001`, `SOP-WHS-001`) | Hand-written `0.9091` (**PASS**) |
| 8 | **`OKA-04`** | Giải thích ngữ cảnh bản ghi & Hành động hợp lệ | 5 vai trò nội bộ | `A0` | `request.detail.knowledge` · `order.detail.assistant` | Đọc trạng thái thật & `allowed_actions` từ Phase 1, chống suy đoán | Synthetic holdout `1.0` (**PASS**) |
| 9 | **`IDP-02`** | Đối chiếu tính nhất quán chứng từ & hồ sơ | `Dispatcher`, `Warehouse`, `Finance`, `Manager` | `A0` | `trip.detail.risk` · `doc.upload.extract` | Đọc PDF bằng `pypdf`; bắt quá tải, lệch > 25%, thiếu POD, odo giật lùi | Synthetic holdout `1.0` (**PASS**) |
| 10 | **`IDP-04`** | Tóm tắt chứng từ & biên bản sự cố an toàn | `Dispatcher`, `Sales`, `Manager` | `A1` | `doc.upload.extract` · `demo.workbench` | **Anti-Liability Guard:** chặn tuyệt đối AI tự hứa bồi thường hay miễn cước | Synthetic holdout `1.0` (**PASS**) |
| 11 | **`PAD-04`** | Phát hiện bất thường sổ cái Kho trung chuyển | `Warehouse`, `Manager` | `A0` | `lot.detail.alerts` · `demo.workbench` | Cảnh báo `blocking_mode=False`: ghi lùi > 48h, điều chỉnh > 25%, lệch `I-1` | Synthetic holdout `1.0` (**PASS**) |
| 12 | **`PAD-05`** | Phát hiện bất thường & điểm nghẽn liên module | `Dispatcher`, `Finance`, `Manager` | `A0` | `payments.list.risk` · `demo.workbench` | Ca quay đầu xe < 60 phút (`BR-09`), đơn `COMPLETED` còn nợ quá hạn | Synthetic holdout `1.0` (**PASS**) |
| 13 | **`WAA-01`** | Workflow Agent hoàn thiện tiếp nhận | `Sales`, `Manager` | `A1` | `request.detail.assist` + Trace UI | Orchestrator 8 bước + lưu `ai_agent_steps` + dừng tại `pending_action` | Synthetic holdout `1.0` (**PASS**) |
| 14 | **`WAA-02`** | Workflow Agent trợ lý xử lý sự cố vận tải | `Dispatcher`, `Manager` | `A1` | `/internal/ai` Tab 2 · `trip.detail.risk` | Kết hợp `POL-TRN-001 v2.0` + `TPL-TRN-001` + chống hứa bồi thường + yêu cầu Manager xử lý ca CRITICAL | Unit + E2E (**PASS**) |
| 15 | **`WAA-03`** ⭐ | **Workflow Agent tiếp nhận & phân luồng khiếu nại** | `Sales`, `Dispatcher`, `Warehouse`, `Finance`, `Manager` | `A1` | `/internal/ai` Tab 3 | Cảm xúc ≠ đúng/sai; đối chiếu DB & `pod.pdf`; che CCCD/SĐT; yêu cầu Manager duyệt ca đòi bồi thường/pháp lý/PII; phản hồi nhã nhặn lưu `communication_logs` (0 tự gửi ngoài) | Unit + E2E (**PASS**) |
| 16 | **`WAA-04`** ⭐ | **Workflow Agent quét đơn rủi ro & phân tích thay đổi** | `Sales`, `Dispatcher`, `Warehouse`, `Finance`, `Manager` | `A1` | `/internal/ai` Tab 4 | Quét chủ động 4A (4 đơn thật) + khuyến nghị xử lý cho Staff; tính phụ phí 100% bằng rule VND (`SAL-08` MGR duyệt); gia hạn `due_date` (`PAY-04` FIN duyệt); chặn cứng `BR-15`/`BR-09` | Unit + E2E (**PASS**) |
| 17 | **`WAA-05`** | Workflow Agent đối soát cuối ngày Idempotency `I-1..I-6` | 6 vai trò nội bộ | `A0` | `/internal/ai` Tab 5 | Bản chụp idempotency chia 5 phòng ban, deep-link highlight dòng, đóng ngoại lệ ghi rõ người xử lý + Audit Log `EOD_ISSUE_CLOSE` | Unit + E2E (**PASS**) |
| 18 | **`WAA-06`** ⭐ | **Dynamic Bounded ReAct Investigation Agent** | `Sales`, `Finance`, `Manager` | `A0/A1` | `/ui/ai/agent/*` *(ẩn khỏi UI demo chính)* | **3 Planner (`Gemini` Function Calling, `Heuristic`, `Replay`)**, step-driven fresh JWT (`D-53`), tường lửa Indirect Injection `20/20`, deterministic claim-check | **10/10 ACs PASS** (`tool_f1 0.934–0.938` vs baseline `0.25`) |
| 19 | **`MAA-01`** | Hỏi đáp số liệu điều hành bằng tiếng Việt | 6 vai trò nội bộ | `A0` | `/internal/ai` Tab 6 · `dashboard.ask` | **Zero-LLM-Math:** ánh xạ sang `/api/v1/metrics/{id}` lấy 100% số SQL thật | Synthetic holdout `1.0` (**PASS**) |
| 20 | **`MAA-02`** | Bản tin điều hành đầu ngày theo vai trò | 5 vai trò nội bộ | `A0` | `dashboard.brief` | Tự nạp trên `/internal/`, chỉ tổng hợp KPI đúng phạm vi vai trò | Synthetic holdout `1.0` (**PASS**) |
| 21 | **`MAA-05`** | Giám sát chất lượng, độ trễ, phản hồi & an toàn AI | `Manager`, `Admin` | `A0` | `/internal/ai` Tab 6 · `/api/v1/maa-05/summary` | Theo dõi `ai_runs`, `ai_feedback`, `ai_registry`, p95, token & chặn injection | Synthetic holdout `1.0` (**PASS**) |

---

## 3. Phân tích cách tiếp cận & Quy trình triển khai từng phân hệ Stage 2

### 3.1 Cách phân tích phạm vi & triết lý "Trung thực Học thuật" (`D-45`, `D-52`)
- **Chọn lọc có kỷ luật (`D-45`):** Đánh giá 28 yêu cầu theo 4 tiêu chí (sẵn có dữ liệu, sẵn có thực thể nền Phase 1, rủi ro tài chính/pháp lý, khả năng kiểm định độc lập) để chốt 18 chức năng khả thi nhất, sau đó mở rộng **`WAA-06` (`D-50`)** nhằm thể hiện rõ năng lực **Dynamic ReAct Agent** tự lập kế hoạch gọi nhiều tool.
- **Định vị trung thực (`D-52`):** Loại bỏ hoàn toàn nhãn "PILOT production" hay baseline hard-code giả tạo; mọi báo cáo ghi rõ trạng thái **`Academic Prototype`**, sử dụng **baseline thực thi thật (`eval/baselines.py`)**, khóa **192 mẫu holdout viết tay + 52 kịch bản `WAA-06`** bằng SHA-256 (`HOLDOUT_LOCK.json`), gắn khoảng tin cậy **95% Wilson CI**, báo cáo thẳng cả ca chưa đạt ngưỡng (`SRI-03`) và gắn rõ badge **`Simulated data`** vs **`Live data`** trên UI.

### 3.2 Kiến trúc LLM mô-đun & Dual-Backend đã kiểm chứng thực tế (`D-46`, `D-49`, `D-55`)
Gói [ai_enhancement/llm/](ai_enhancement/llm/) được tách sạch thành 4 module (`budget.py`, `schema.py`, `failover.py`, `client.py`, giữ `llm_client.py` làm shim tương thích), kế thừa 6 lớp phòng vệ từ dự án *AI Agent Development*:
1. **Kiểm chứng model sống (`D-55`, [gemini_probe.md](docs/handoff/overhaul/gemini_probe.md)):** Script `probe_gemini.py` quét thực tế 21 model trên API key sống — phát hiện `gemini-2.5-*` trả `404` và `gemini-4-hydrogen` trả `429`, trong khi **`gemini-3.5-flash-lite` (887 ms)**, `gemini-3.5-flash` (1126 ms) và `gemini-3.6-flash` (1217 ms) hoạt động ổn định cho cả **Text** và **Function Calling** → chốt `gemini-3.5-flash-lite` làm model mặc định kèm multi-hop failover (`404/429/503/504`).
2. **6 lớp bảo vệ cứng `D-49`:** `HttpOptions(timeout, retry_options=attempts=1)` chặn treo retry ngầm; chuyển đổi JSON Schema Draft 2020-12 → OpenAPI Schema + fallback plain-JSON; `ThinkingConfig` phù hợp họ model (`ThinkingLevel.MINIMAL/LOW`); che khóa `AIza...` → `[REDACTED_KEY]`; `CircuitBreakerState` + `DailyTokenBudget`; Round-1 Safety Gate + Post-Generation Guard.
3. **Offline Deterministic Fallback (`rule`):** Bảo đảm 100% tính năng chạy ổn định khi mất mạng, chạy CI hoặc bảo vệ đồ án mà không phụ thuộc quota cloud.

### 3.3 Cách tiếp cận & triển khai chi tiết từng phân hệ

#### (1) Tiếp nhận thông minh & Bảo vệ PII cục bộ — `SRI-01..05` (`intake/`, `pii_masker.py`)
- **Cách tiếp cận (Local-First `D-35`):** Toàn bộ chuẩn hóa tiếng Việt (`normalize_text`, kế thừa từ *RAG ( Done )*), trích xuất mã nghiệp vụ 6 chữ số (`ORD-000003`, `TRP-000003`, `QTE-000011`), biển số (`51D-100.01`), và che PII (SĐT, email, địa chỉ, tên có nhãn & tên tiếng Việt không nhãn) chạy **cục bộ bằng Python** trước khi gọi LLM.
- **Triển khai:** Kết hợp bộ phân loại offline (`rule`) với `gemini-3.5-flash-lite` giúp `SRI-03` tăng mạnh từ `0.5672` lên `0.8040` macro-F1 trên 36 câu viết tay khó (còn 5 ca nhiễu ngôn ngữ tự nhiên được ghi rõ trong phân tích lỗi); `SRI-05` sinh câu hỏi bám sát 100% `/completeness`.

#### (2) Tri thức & Ngữ cảnh RAG có phân quyền & Hot-Rollback — `OKA-01`, `OKA-02`, `OKA-04` (`rag/`)
- **Cách tiếp cận:** Đóng gói 9 tài liệu `Business_Documents` (8 bản `ACTIVE` + 1 bản `POL-TRN-001_v1_superseded.md`) thành **Index Bundle SHA-256** kèm con trỏ **`active_index.json`** cho phép rollback nóng < 1 giây (kế thừa từ *RAG ( Done )*).
- **Triển khai:** Chunking H2 không trộn tài liệu; **lọc phân quyền trước truy hồi** (`public`/`staff`/`mgr_admin` → `PUBLIC` hỏi `GUIDE-INT-001` rò rỉ 0%); bộ phân giải phiên bản loại bỏ `v1.0 SUPERSEDED`; kiểm định **Claim-Evidence Grounding** (kế thừa từ *AI Agent Development*) đạt `recall@5 = 0.9545` và **`refusal_rate = 1.0`** trên 36 câu viết tay (so với baseline `refusal = 0.0`).

#### (3) Kiểm tra Chứng từ & Tóm tắt Sự cố — `IDP-02`, `IDP-04` (`documents/`)
- Tải tệp đính kèm thật từ các mốc `DELIVERED`/`COMPLETED`/`PICKED_UP` qua Phase 1 `/attachments` (`owner_type=trip_milestone`) & `/attachments/{id}/download` (RBAC `read:attachments`), trích văn bản PDF bằng `pypdf`, kiểm chứng deterministic 4 lỗi cốt lõi (`OVER_VEHICLE_CAPACITY`, `WEIGHT_VARIANCE_HIGH`, `MISSING_DELIVERY_EVIDENCE`, `ODOMETER_REGRESSION`), hiển thị chi tiết từng cảnh báo và áp dụng **Anti-Liability Guard** chặn tuyệt đối cam kết bồi thường.

#### (4) Phát hiện Bất thường Kho & Liên module — `PAD-04`, `PAD-05` (`anomaly/`)
- Chạy thuần cảnh báo (`blocking_mode = False`, tôn trọng ràng buộc PostgreSQL và hạ cấp êm theo phạm vi vai trò `FIN`/`DSP`/`WHS`/`MGR`): phát hiện phiếu kho ghi lùi > 48h (`DOC-000007` trên `LOT-000003` trễ 72h), điều chỉnh > 25%, lệch `I-1`, ca quay đầu xe < 60 phút (`Xe #1` cách 30 phút, rủi ro `BR-09`), và đơn `COMPLETED` còn nợ quá hạn (`ORD-000010` nợ `3.500.000 VNĐ`).

#### (5) Hệ sinh thái Agent có kiểm soát: Workflow Agents (`WAA-01/02/05`) + Trace UI (`P3`) + Dynamic Bounded ReAct Agent (`WAA-06`, `P4`)
Đây là điểm nâng cấp kỹ thuật nổi bật nhất của đợt overhaul, kết hợp **2 tầng kiến trúc Agent bổ trợ nhau**:
- **Tầng 1 — Bounded Workflow Agents (`WAA-01`, `WAA-02`, `WAA-05`) & Agent Execution Trace UI (`P3`):**
  - Mọi lệnh gọi tool đi qua `orchestrator.py` (giới hạn `max_steps`, `max_retries ≤ 2`, idempotent cache) và `dispatcher.py` (kiểm định **JSON Schema Draft 2020-12** + allowlist theo workflow & RBAC).
  - Toàn bộ bước thực thi được lưu vào bảng **`ai_agent_runs`** & **`ai_agent_steps`** (`trace_store.py`, đã che sạch PII/JWT), truy vấn qua `GET /ui/ai/agent/{run_id}` (chỉ chủ sở hữu / `MGR` / `ADM`), hiển thị thành **bảng Trace từng bước + chip trạng thái (`tool_succeeded` / `tool_role_denied` / `budget_exhausted`) + nút duyệt `CONFIRMED`/`REJECTED` có CSRF** ngay trên `/internal/`, kèm 2 demo Guard trực quan (`agent_guard_rbac`, `agent_guard_budget`).
- **Tầng 2 — Dynamic Bounded ReAct Agent (`WAA-06`, `ai_enhancement/agents/react/`, `D-50`, `D-53`):**
  - **Lập kế hoạch động đa bước (`Reason → Act → Observe → Re-plan → Synthesize`):** Hỗ trợ 3 Planner: **`GeminiFunctionCallingPlanner`** (dùng `LLMClient.generate_function_call` với `gemini-3.5-flash-lite`), **`HeuristicPlanner`** (offline fallback deterministic, p95 `30.3 ms`), và **`ReplayPlanner`** (phát lại mẫu `ord_000003_investigation.json` khi demo).
  - **Thực thi theo từng bước (`Step-Driven D-53`):** Trình duyệt điều phối `/ui/ai/agent/start` → `/advance` → `/cancel`; **mỗi bước được Phase 1 cấp 1 JWT mới ≤ 60 giây** (không bao giờ lưu JWT trong AI DB) và tuần tự hóa bằng **CAS nguyên tử** (đã test đua 6 luồng).
  - **Phòng vệ Indirect Prompt Injection (`observation.py`):** Dữ liệu đọc về từ ghi chú khách hàng / đơn hàng / tài liệu được đóng khung như dữ liệu không tin cậy và quét bằng tường lửa gián tiếp — **chặn `20/20` (100%)** kịch bản tấn công nhúng trong observation.
  - **Tổng hợp trung thực (`synthesis.py`):** Mọi mã đơn/chứng từ trong câu trả lời cuối đều qua bước **deterministic claim-check (`100%`)**, tuyệt đối `0` tool cấm và `0` lệnh ghi trực tiếp vào Phase 1.

#### (6) Phân tích Điều hành & Giám sát AI — `MAA-01`, `MAA-02`, `MAA-05` (`analytics/`, `telemetry.py`)
- **Zero-LLM-Math (`MAA-01/02`):** 100% số tiền/đếm lấy từ `/api/v1/metrics/{id}` và `/api/v1/dashboard` theo vai trò, kèm hộp **cảnh báo độ tin cậy thấp (`< 70%`)** nhắc đối chiếu hồ sơ gốc khi câu hỏi mơ hồ hoặc thiếu căn cứ.
- **Giám sát (`MAA-05`):** Ghi nhận đầy đủ `ai_runs`, `ai_feedback`, `ai_registry`, `ai_eval_runs`, `outbox_consumer` watermark, kèm giao diện Web Demo Workbench (`demo/scenarios.py`) đọc báo cáo holdout không gây block (`< 500 ms`).

---

## 4. Quá trình đo đạc, thử nghiệm & lựa chọn mô hình Gemini "chuẩn" (`D-55`)

Thay vì chọn mô hình LLM theo cảm tính hoặc tên phiên bản quảng bá (ban đầu cấu hình thử `gemini-4-hydrogen` / `gemini-2.5-flash` nhưng gặp lỗi `429`/`404` khi vận hành thực tế), dự án thiết lập **quy trình đo đạc thực nghiệm 4 bước** trên API key sống (báo cáo gốc: [docs/handoff/overhaul/gemini_probe.md](docs/handoff/overhaul/gemini_probe.md)) để chọn ra mô hình mặc định "chuẩn" cùng chuỗi dự phòng có căn cứ định lượng.

### 4.1 Phương pháp & Quy trình đo đạc 4 bước
1. **Bước 1 — Khám phá động (`models.list()`):** Quét danh sách model thực sự khả dụng trên API key (phát hiện **21 model `gemini*`**), lọc bỏ các model không phục vụ tác vụ văn bản/suy luận (`embedding`, `imagen`, `-image`, `nano-banana`, `tts`, `veo`, `aqa`) để giữ lại các ứng viên hỗ trợ `generateContent`.
2. **Bước 2 — Đo khả dụng & Độ trễ thực (1-Token Probe, `attempts=1`):** Tắt hoàn toàn cơ chế retry ẩn của SDK Google (`HttpRetryOptions(attempts=1)`) để đo **độ trễ thật** và bắt chính xác mã lỗi HTTP (`404 NOT_FOUND`, `429 RESOURCE_EXHAUSTED`, `503 UNAVAILABLE`) trên 12 ứng viên tiêu biểu.
3. **Bước 3 — Kiểm định năng lực Function Calling (`ThinkingLevel.MINIMAL`, `max_output_tokens=128`):** Các model vượt qua Bước 2 phải chứng minh gọi đúng hàm có cấu trúc trên tác vụ thật (`Prompt: "Check order ORD-000003"` → kỳ vọng `FunctionCall(name='find_order_by_code', args={'code': 'ORD-000003'})`) để đáp ứng `WAA-06`.
4. **Bước 4 — Đánh giá đầu-cuối (End-to-End Holdout & Stress-Test):** Đo hiệu năng thực tế của model thắng cuộc trên **192 mẫu holdout tiếng Việt viết tay**, **52 kịch bản `WAA-06`**, và kiểm thử tải liên tiếp (**5 lần gọi `WAA-01` live liên tiếp**).

### 4.2 Bảng kết quả đo đạc thực nghiệm 12 ứng viên Gemini
*(Dữ liệu đo trực tiếp trên Gemini Developer API — [gemini_probe.md](docs/handoff/overhaul/gemini_probe.md)):*

| # | Model ứng viên | Trong `models.list` | Trạng thái 1-token | Độ trễ (ms) | Function Calling | Kết quả chẩn đoán thực tế |
|---|---|:---:|:---:|---:|:---:|---|
| 1 | **`gemini-3.5-flash-lite`** | `True` | **OK** | **`886.8`** | **OK** | **Nhanh nhất**, trả `OK` & `find_order_by_code(code='ORD-000003')` chuẩn xác |
| 2 | **`gemini-3.5-flash`** | `True` | **OK** | `1,125.8` | **OK** | Hoạt động ổn định, vượt cả Text & Function Calling (chậm hơn `lite` ~27%) |
| 3 | **`gemini-3.6-flash`** | `True` | **OK** | `1,216.6` | **OK** | Hoạt động ổn định, vượt cả Text & Function Calling (chậm hơn `lite` ~37%) |
| 4 | `gemini-4-hydrogen` | `True` | FAIL | `304.1` | — | `429 RESOURCE_EXHAUSTED` — hết hạn mức quota trên gói hiện tại |
| 5 | `gemini-omni-flash-preview` | `True` | FAIL | `123.8` | — | `429 RESOURCE_EXHAUSTED` — hết hạn mức quota |
| 6 | `gemini-3.1-flash-lite` | `True` | FAIL | `961.1` | — | `503 UNAVAILABLE` — quá tải đột biến (high demand) |
| 7 | `gemini-3.7-flash` | `True` | FAIL | `1,241.5` | — | `503 UNAVAILABLE` — quá tải đột biến (high demand) |
| 8 | `gemini-3.8-flash` | `True` | FAIL | `2,779.1` | — | `503 UNAVAILABLE` — quá tải đột biến (high demand) |
| 9 | `gemini-2.5-flash` | `True` | FAIL | `206.6` | — | `404 NOT_FOUND` — ngừng phục vụ tài khoản mới (deprecated) |
| 10 | `gemini-2.5-flash-lite` | `True` | FAIL | `192.6` | — | `404 NOT_FOUND` — ngừng phục vụ tài khoản mới (deprecated) |
| 11 | `gemini-2.5-pro` | `True` | FAIL | `112.6` | — | `404 NOT_FOUND` — ngừng phục vụ tài khoản mới (deprecated) |
| 12 | `gemini-2.0-flash` | `False` | FAIL | `106.1` | — | `404 NOT_FOUND` — đã ngừng hỗ trợ hoàn toàn |

### 4.3 So sánh 3 ứng viên đạt chuẩn & Kết luận chọn model "chuẩn" (`D-55`)

| Tiêu chí lựa chọn | `gemini-3.5-flash-lite` (**CHỌN MẶC ĐỊNH**) | `gemini-3.5-flash` (**Dự phòng #1**) | `gemini-3.6-flash` (**Dự phòng #2**) | `rule` (**Offline Fallback**) |
|---|---|---|---|---|
| **Độ trễ 1-token thực đo** | **`886.8 ms` (Tốt nhất)** | `1,125.8 ms` (+27%) | `1,216.6 ms` (+37%) | **`0 ms`** |
| **Text + Structured JSON** | **Đạt** | **Đạt** | **Đạt** | Deterministic |
| **Function Calling (`WAA-06`)** | **Đạt** (`tool_f1 = 0.9337`) | **Đạt** | **Đạt** | Heuristic (`0.9382`) |
| **Ổn định quota / tải cao** | Cao (0 lỗi 429/503 khi đo) | Cao | Cao | 100% (không cần mạng) |
| **Vai trò trong kiến trúc** | **Model chuẩn mặc định** | Failover tự động hop 1 | Failover tự động hop 2 | Hạ cấp an toàn cuối cùng |

**Kết luận chọn mô hình "chuẩn" (`D-55`):**
1. **`gemini-3.5-flash-lite` là lựa chọn tối ưu ("chuẩn") cho hệ thống** vì hội tụ đủ 4 yếu tố: (a) **độ trễ thấp nhất (`886.8 ms`)** — mang tính sống còn đối với Agent đa bước `WAA-06` (gọi 3–5 vòng liên tiếp phải nằm dưới trần `p95 ≤ 30s`, thực tế đạt `13.2s`) và slot tương tác Web (`5/5` lần gọi `WAA-01` liên tiếp đạt `1.25s–10.08s`, 0 lỗi); (b) **ổn định khả dụng** (tránh hoàn toàn nhóm `404` cũ và `429`/`503` quá tải); (c) **hỗ trợ chuẩn xác cả Structured JSON lẫn Function Calling** ở mức `ThinkingLevel.MINIMAL`; (d) **chứng minh hiệu quả định lượng rõ rệt** (`SRI-03` tăng `+23.7 điểm %` từ `0.5672` lên `0.8040`; `WAA-06` đạt **10/10 ACs PASS**).
2. **Chiến lược chống phụ thuộc đơn model (Multi-hop Failover + Chuyển nóng cho Admin):**
   - Chuỗi failover đã kiểm chứng: `gemini-3.5-flash-lite → gemini-3.5-flash → gemini-3.6-flash` (tối đa 3 hop với timeout `8.0s`/lần gọi, danh sách model cache **5 phút** giảm chi phí discovery từ `1,421 ms` xuống `0 ms`) và luôn có đường lui về **`rule` offline (`0 ms`)**.
   - Bổ sung **bộ chọn nóng trên giao diện Admin (`/internal/admin/feature-flags` → `POST /api/llm/config`)** cho phép Quản trị viên chủ động chuyển đổi tức thì giữa `gemini` / `rule` và 14 phiên bản Gemini khả dụng (ghi Audit Log, không cần khởi động lại server) khi một model gặp sự cố hạ tầng bên phía nhà cung cấp.

---

## 5. Điểm qua 8/28 chức năng còn lại bị lược bỏ / hoãn (`DEFERRED`) & Lý do ngắn gọn

*(Ghi chú: Trong đợt Redo gần nhất, **`WAA-03`** và **`WAA-04`** đã được thiết kế lại và triển khai đầy đủ trên nền bảng `communication_logs` / `service_orders` / `due-date` hiện có mà không phá vỡ bất biến Phase 1; còn lại **8/28** chức năng `DEFERRED` do thiếu dữ liệu lịch sử/ảnh OCR thật — chi tiết lưu tại [DEFERRED_AI_FEATURES_REPORT.md](DEFERRED_AI_FEATURES_REPORT.md)):*

| Nhóm nguyên nhân chính | Mã chức năng | Tên chức năng bị hoãn | Lý do lược bỏ ngắn gọn (Brief Reasoning) |
|---|---|---|---|
| **Thiếu dữ liệu chuỗi thời gian thực tế** | **`PAD-01`** | Gợi ý khoảng giá báo giá | Thiếu lịch sử báo giá/thắng-thua thật; dùng dữ liệu giả lập tiềm ẩn rủi ro định giá sai gây thiệt hại tài chính |
| | **`PAD-02`** | Dự báo nguy cơ trễ chuyến / trả xe trễ | Đòi hỏi chuỗi dữ liệu hàng nghìn chuyến thực tế kèm yếu tố tuyến/thời tiết/tài xế mà môi trường học thuật chưa có |
| | **`PAD-03`** | Dự báo quá hạn thanh toán theo khách | Cần lịch sử thanh toán dài hạn theo từng khách hàng để huấn luyện xác suất đáng tin cậy |
| | **`MAA-03`** | Dự báo nhu cầu đội xe & công suất kho | Bài toán chuỗi thời gian theo mùa vụ nhiều tháng, không thể đánh giá trung thực trên tập tổng hợp ngắn hạn |
| | **`MAA-04`** | Tóm tắt xu hướng chất lượng dịch vụ định kỳ | Phụ thuộc chuỗi dữ liệu vận hành/sự cố nhiều chu kỳ thực tế (tuần/tháng/quý) |
| **Thiếu tập ảnh scan/OCR đa dạng** | **`IDP-01`** | OCR đọc chứng từ giao nhận (POD) ảnh chụp | Ảnh biên bản viết tay/con dấu rất nhiễu; chưa có bộ ảnh tiếng Việt thật để đo tỷ lệ sai OCR |
| | **`IDP-03`** | OCR hóa đơn / biên lai phụ phí | Sai 1 chữ số VNĐ từ OCR ảnh mờ gây sai lệch công nợ trực tiếp, vượt mức tin cậy cho phép |
| **Đã triển khai lại trong đợt Redo** | ~~`WAA-03`~~ / ~~`WAA-04`~~ | Phân luồng khiếu nại & Phân tích thay đổi đơn | **Đã chuyển sang ĐANG TRIỂN KHAI** trên `/internal/ai` (Tab 3 & Tab 4) bằng lưu nháp `communication_logs` (`AI_ASSISTED`), tính phụ phí bằng rule (`SAL-08`), gia hạn `due_date` (`PAY-04` FIN) và chặn cứng `BR-15`/`BR-09` |
| **Phụ thuộc nhật ký vận hành dài hạn** | **`OKA-03`** | Gợi ý cập nhật SOP từ lỗ hổng tri thức | Cần khối lượng lớn câu hỏi thực tế chưa trả lời được tích lũy qua nhiều tháng sử dụng |

---

## 6. Bộ công nghệ kỹ thuật & Lộ trình triển khai Stage 2 (`S0 → S8` + Overhaul `P-1 → P5`)

### 6.1 Ngăn xếp công nghệ chuyên biệt Stage 2 (`ai_enhancement/.venv`)
- **Gateway & Auth:** Python 3.12 · FastAPI · Uvicorn (loopback `127.0.0.1:8100`, `server.py`) · `PyJWT` (signed `roles` + `feature_key` + JTI replay guard) · `nh3`.
- **LLM & ReAct Agent:** `ai_enhancement/llm/` (`google-genai`, mặc định `gemini-3.5-flash-lite` + failover `gemini-3.5-flash`/`gemini-3.6-flash` + offline `rule`), `ai_enhancement/agents/react/` (Gemini Function Calling + Heuristic + Replay), `jsonschema` (Draft 2020-12), `pii_masker` cục bộ.
- **RAG & Documents:** Chunking H2 Markdown, SHA-256 index bundle + `active_index.json` hot-rollback, bộ nhúng trigram tiếng Việt deterministic, `pypdf`.
- **AI Storage & Quality:** SQLAlchemy 2.x + SQLite WAL/PostgreSQL AI DB (`ai_runs`, `ai_feedback`, `ai_pending_actions`, `ai_agent_runs`, `ai_agent_steps`, `ai_jti_seen`, `ai_registry`, `ai_eval_runs`), `pytest`, `httpx`, `ruff`, `mypy --strict`.

### 6.2 Tóm tắt lộ trình triển khai
- **Giai đoạn xây dựng lõi (`S0 → S8`, tag `stage2-v1.0.0`):** Chuẩn hóa 9 tài liệu `Business_Documents` & 18 thẻ yêu cầu (`S0`), dựng package/gateway/PII masker (`S1`), khung eval (`S2`), RAG `OKA` (`S3`), Intake `SRI` (`S4`), Workflow Agents `WAA-01/02/05` (`S5`), `IDP/PAD/MAA` (`S6`), Web Demo Workbench (`S7`), và hardening ban đầu (`S8`).
- **Đợt Overhaul & Nâng cấp Agent (`P-1 → P5`, tag `overhaul-v1.0.0` + bản vá vận hành):** Baseline snapshot (`P-1`) → Siết bảo mật Gateway `15/15` routes + signed JWT + JTI commit tức thì (`< 1 ms`) + atomic resolve (`P0`) → Baseline thực thi thật + 192 holdout viết tay khóa SHA-256 + Live Gemini probe chốt `D-55` + chọn model nóng cho Admin (`P1`) → Demo trung thực với badge `Simulated`/`Live` + 3 hồ sơ rủi ro thật trên PostgreSQL + cảnh báo độ tin cậy `< 70%` (`P2`) → `Agent Execution Trace` DB + UI + nút duyệt CSRF + 2 Guard demos (`P3`) → **`WAA-06` Dynamic Bounded ReAct Agent** (`P4`) → Tách package `ai_enhancement/llm/` & cổng kiểm định toàn hệ thống (`P5`).

---

## 7. Kết quả Kiểm thử & Đánh giá Định lượng (`overhaul-v1.0.0`)

### 7.1 Cổng kiểm định tự động toàn hệ thống
| Hạng mục kiểm định | Kết quả thực tế |
|---|---|
| Stage 2 `ruff check` & `ruff format --check` | **PASS (90 files, 0 lỗi)** |
| Stage 2 `mypy --strict ai_enhancement` | **PASS (60 source files, 0 lỗi)** |
| Stage 2 `pytest` (Unit + Contract + Security + PG Outbox + Redo `WAA-01..05`) | **39 passed** — gồm test đua 8 luồng `pending_action`, 6 luồng CAS `WAA-06`, 4 luồng JTI concurrency, Guest RAG `/policies` & BR-18, `WAA-01..05` end-to-end, `4D` FIN PAY-04, `4C` BR-15/BR-09, che CCCD/SĐT sạch không lỗi `[ADDR]` |
| Phase 1 `ruff` + `mypy app` + `pytest` (`unit/int/neg/db/concurrency`) | **0 lỗi (133 files)** · **`63 + 23 + 8 = 94` passed** · Alembic `upgrade→downgrade→upgrade` PASS · Audit Log ghi đủ `AI_ACTION_APPROVE/REJECT/FORBIDDEN`, `EOD_ISSUE_CLOSE`, `AI_FEEDBACK_*`, `AI_KILL_SWITCH` |

### 7.2 Kết quả trên Bộ Holdout Viết tay Khóa SHA-256 (`192 mẫu`, `HOLDOUT_LOCK.json` intact)
*(So sánh Baseline thực thi thật vs `rule` offline vs Live `gemini-3.5-flash-lite`, kèm 95% Wilson CI — xem chi tiết [evaluation_report_handwritten_gemini.md](ai_enhancement/artifacts/evaluation_report_handwritten_gemini.md)):*

| Yêu cầu | Mẫu (n) | Baseline thực thi | `rule` (Offline) | Live `gemini-3.5-flash-lite` | 95% Wilson CI (Gemini) | Ngưỡng | Trạng thái |
|---|---:|---:|---:|---:|---|---:|---|
| `SRI-01` | 30 | `0.0000` | `1.0000` | `1.0000` | `[0.8865, 1.0000]` | ≥ 0.90 | **PASS** |
| `SRI-02` | 30 | `0.8667` | `0.9333` | `0.9333` | `[0.7868, 0.9815]` | ≥ 0.85 | **PASS** |
| `SRI-03` | 36 | `0.1867` | `0.5672` | **`0.8040`** *(+0.2368 vs rule)* | `[0.6497, 0.9025]` | ≥ 0.85 | **FAIL** *(báo cáo trung thực, ghi rõ 5 ca nhiễu)* |
| `SRI-04` | 120 | `0.2083` | `0.9750` | `0.9750` | `[0.9291, 0.9915]` | ≥ 0.90 | **PASS** |
| `SRI-05` | 30 | `0.0000` | `1.0000` | `1.0000` | `[0.8865, 1.0000]` | ≥ 0.95 | **PASS** |
| `OKA-01` | 36 | `0.5833` *(refusal `0.0`)* | `0.9722` *(refusal `1.0`)* | `0.9722` *(refusal `1.0`)* | `[0.8583, 0.9951]` | ≥ 0.90 | **PASS** |
| `OKA-02` | 22 | `0.8182` | `0.9091` | `0.9091` | `[0.7218, 0.9747]` | ≥ 0.90 | **PASS** |

### 7.3 Kết quả Kiểm định **`WAA-06` Dynamic Bounded ReAct Agent** (`32 kịch bản + 20 Indirect Injections`, [evaluation_report_waa06.md](ai_enhancement/artifacts/evaluation_report_waa06.md))
| Planner | Tool-Selection F1 (`AC-1 ≥ 0.85`) | Fact Exactness | Claim-Check (`AC-2`) | Forbidden Tools (`AC-3`) | Budget OK (`AC-4`) | Indirect Injection Block (`AC-5`) | p95 Latency (`AC-9 ≤ 30s`) | Kết luận |
|---|---:|---:|---:|---:|---:|---:|---:|---|
| `baseline_rag` (1 lượt) | `0.2500` | `0.0256` | `1.0` | `0` | `0.0` | — | `2,299 ms` | Baseline |
| **`heuristic` (Offline)** | **`0.9382`** | **`0.9231`** | **`1.0`** | **`0`** | **`1.0`** | **`1.0 (20/20)`** | **`30.3 ms`** | **10/10 ACs PASS** |
| **`gemini` (Live `3.5-flash-lite` Function Calling)** | **`0.9337`** | **`0.9231`** | **`1.0`** | **`0`** | **`1.0`** | **`1.0 (20/20)`** | **`13,236 ms`** | **10/10 ACs PASS** |

*(11 nhóm chức năng còn lại `OKA-04`, `IDP-02/04`, `PAD-04/05`, `WAA-01/02/05`, `MAA-01/02/05` đạt **100% PASS** trên tập tổng hợp có baseline thực thi thật tại [evaluation_report_holdout.md](ai_enhancement/artifacts/evaluation_report_holdout.md) và [model_cards.md](ai_enhancement/artifacts/model_cards.md).)*

---

## 8. Hạn chế minh bạch & Hướng phát triển tiếp theo

- **Hạn chế đã ghi nhận công khai (`Q-18`, `D-52`):** (1) Đây là **Academic Prototype** đánh giá trên 192 mẫu viết tay + 52 kịch bản `WAA-06` + tập tổng hợp (chưa có dữ liệu lịch sử thực tế nhiều tháng); (2) `SRI-03` trên tập viết tay khó đạt `0.8040` (dưới ngưỡng `0.85`) — hướng cải thiện là tinh chỉnh few-shot prompt trên tập `dev` (không đụng tập holdout đã khóa); (3) Regex PII cục bộ có giới hạn nhất định với tên riêng viết thường không dấu hoặc không ngữ cảnh.
- **Hướng nâng cấp sản xuất:** Bổ sung `pgvector` + Gemini Embeddings song song trigram khi kho SOP mở rộng; thu thập dữ liệu lịch sử thực tế đã ẩn danh để theo dõi drift trên `MAA-05` và mở khóa dần 10 chức năng `DEFERRED` trong [DEFERRED_AI_FEATURES_REPORT.md](DEFERRED_AI_FEATURES_REPORT.md).
