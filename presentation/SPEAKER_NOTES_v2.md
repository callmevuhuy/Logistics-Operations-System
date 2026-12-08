# GHI CHÚ NGƯỜI THUYẾT TRÌNH v2 (Tập trung Stage 2 AI — Đồng bộ `overhaul-v1.0.0`)

> **Slide tham chiếu:** `Logistics_Operations_AI_Presentation_v2.pptx` (11 slides, 16:9).
> **Trạng thái số liệu:** Đã đồng bộ hoàn toàn với đợt **Overhaul `P-1 → P5` (tag `overhaul-v1.0.0`, quyết định `D-50..D-55`)**, [PROJECT_REPORT.md](../PROJECT_REPORT.md) và [DEMO_SCRIPT.md](../DEMO_SCRIPT.md).
> **Thời lượng gợi ý:** ~9–10 phút trình bày slide + **35–40 phút Live Demo Stage 2** (`DEMO_SCRIPT.md`, 8 chương). Coi **Stage 1 là phần nền có sẵn** (~1 phút giới thiệu bối cảnh).
> **Quy tắc nói:** nhìn Hội đồng, không đọc slide. Mỗi slide chỉ chốt 2–3 ý chính; chi tiết kỹ thuật sâu để dành cho Phụ lục A/B khi Q&A.

---

## Slide 1 — Trang bìa (0:30)
- *"Kính chào Quý Thầy/Cô và Hội đồng. Em xin trình bày đồ án Giai đoạn 2: xây dựng **lớp AI & Dynamic ReAct Agent an toàn** trên nền hệ thống vận hành Logistics có sẵn."*
- Chốt 3 con số đã kiểm chứng (tag `overhaul-v1.0.0`): **19 năng lực AI** (18 chức năng lõi + `WAA-06` Dynamic ReAct Agent), **0 quyền ghi trực tiếp vào CSDL**, **128 bộ test xanh** (`62 + 23 + 8 = 93` Phase 1 + `35` Stage 2, bao gồm cả kiểm thử bảo mật, đa luồng SQLite JTI & đua luồng).
- Nhấn mạnh định vị trung thực (`D-52`): **Academic Prototype** — đo bằng holdout viết tay khóa SHA-256 chứ không thổi phồng điểm số.

## Slide 2 — Bài toán & Bối cảnh (0:45)
- Doanh nghiệp vận hành 3 dịch vụ dùng chung đội xe/tài xế/kho: Vận tải, Thuê xe không tài xế, Kho trung chuyển.
- Hệ thống nền (Stage 1) đã giải quyết xong toàn vẹn dữ liệu ở tầng PostgreSQL 16; tuy nhiên nhân viên vẫn gặp 4 nút thắt: tiếp nhận yêu cầu thiếu/lỗi chính tả, tra cứu SOP nhiều phiên bản, đối chiếu chứng từ/bất thường thủ công, và điều tra sự cố liên đơn hàng phải mở 4–5 màn hình.
- Stage 2 tập trung giải quyết 4 nút thắt đó bằng lớp AI độc lập, **không bao giờ chạm trực tiếp hay phá vỡ các bất biến của nền tảng**.

## Slide 3 — Nền tảng Stage 1 có sẵn & Hợp đồng tích hợp (0:45)
- *"Em coi Stage 1 là System of Record đã sẵn có: PostgreSQL 16 tự chặn trùng lịch xe (`EXCLUDE USING gist`), chặn âm kho (`trg_whs_post`) và chặn thu vượt công nợ (`CHECK`)."*
- Điểm cốt lõi cho Stage 2 là **9 điểm tích hợp (`H-01..H-09`)**: cổng proxy `/ui/ai/*` (fail-closed 3 giây, lọc HTML bằng `nh3`), cấp JWT ủy quyền ngắn hạn `≤60s` ký cứng `roles` + `feature_key`, hàng đợi `outbox_events` và `feature_flags` có Kill Switch.
- Stage 1 không chứa một thư viện AI nào; tắt cờ `ai.enabled` thì mọi nghiệp vụ lõi vận hành nguyên vẹn.

## Slide 4 — Kiến trúc Stage 2 & Gia cố bảo mật P0 (1:00)
- Trình duyệt chỉ giao tiếp với **Phase 1 (`127.0.0.1:8000`)**. **AI Gateway (`127.0.0.1:8100`, `.venv` riêng)** chỉ nghe loopback nội bộ (`D-54`), không mở ra ngoài.
- Sau đợt gia cố `P0` (`D-51`): **15/15 route** non-healthz trên cổng `8100` đều bắt buộc JWT ủy quyền ký cứng `roles` (bỏ qua mọi tham số giả mạo `?roles=`), chặn **JTI replay** qua bảng `ai_jti_seen` (commit tức thì `< 1 ms` chống nghẽn khóa đa luồng, trả `401 token_replayed`), và khóa `/api/llm/*` chỉ cho `ADM` (5 req/phút).
- Quyền hiệu lực luôn bằng: **vai trò sống của người dùng ∩ scope chỉ-đọc**.

## Slide 5 — Phạm vi: 19 năng lực triển khai & 10 chức năng hoãn (0:50)
- **18 chức năng lõi** chia 6 nhóm (`SRI` 5, `OKA` 3, `IDP` 2, `PAD` 2, `WAA` 3, `MAA` 3) **+ `WAA-06` Dynamic Bounded ReAct Agent** (tổng **19 năng lực AI**).
- *"Em chủ động hoãn **10/28 chức năng** (`DEFERRED`) như dự báo nhu cầu 6–12 tháng, OCR chữ viết tay scan thực tế hay tự động tạo khiếu nại/đổi đơn — vì thiếu chuỗi dữ liệu lịch sử thật hoặc chưa có thực thể tương ứng ở Stage 1. Làm ít nhưng thật và đo kiểm được."*

## Slide 6 — Kiến trúc Agent: A1 Human-in-the-Loop & `WAA-06` Dynamic ReAct Agent (1:15) ⭐ trọng tâm
- **Hai tầng Agent bổ trợ nhau:**
  1. *Workflow Agent (`WAA-01/02/05`, A1):* chạy quy trình cố định có kiểm soát, soạn bản nháp `pending_action` và hiển thị bảng **`Agent Execution Trace`** (`ai_agent_runs` + `ai_agent_steps` đã che PII) ngay trên Web UI (`P3`). Nhân viên bấm **Xác nhận / Từ chối** (có CSRF), lệnh chốt chạy **atomic SQL UPDATE** (thắng race 8 luồng: đúng 1 người thắng, 7 luồng báo replay) và ghi Phase 1 qua `entry_source = AI_ASSISTED`.
  2. *Dynamic Bounded ReAct Agent (`WAA-06`, `P4`, `D-50`/`D-53`):* **điểm nhấn lớn nhất của đợt overhaul**. Thay vì chạy cố định, Agent tự suy luận đa bước `Thought → Tool Call → Observation → Final Answer` trong biên cứng (`max_steps=6`, `max_tool_calls=6`, `25s`) với 3 planner (`Gemini Function Calling`, `Heuristic`, `Replay`), nhận **JWT tươi `≤60s` theo từng bước** (`D-53`) để chống hết hạn giữa chừng mà không kéo dài TTL token.

## Slide 7 — Phòng thủ nhiều lớp: Direct & Indirect Prompt Injection (1:00)
- **4 lớp phòng thủ trực tiếp:** (1) Safety Guard chặn mẫu tấn công tiếng Việt/Anh tự nhiên (kể cả câu xin danh sách tài khoản/mật khẩu) trước khi gọi LLM; (2) AI chỉ có quyền đọc, không có `write:*`; (3) RAG & Tool Dispatcher lọc theo `roles ∩ scopes` ký trong JWT; (4) Post-Guard + **Cảnh báo độ tin cậy thấp (`< 70%`)** nhắc người dùng đối chiếu hồ sơ gốc khi AI thiếu căn cứ.
- **Tường lửa Indirect Prompt Injection (`WAA-06`):** dữ liệu trả về từ tool được đóng khung cô lập (*observation framing*) và lọc lệnh độc nhúng trong ghi chú khách hàng — đạt **20/20 payload bị chặn**, không bị ép gọi tool trái phép, kèm kiểm chứng mã đối tượng (`REQ/ORD/TRP/LOT`) đạt **100%**.

## Slide 8 — Dual-Backend, Tách mô-đun `llm/` & Thăm dò Gemini thực tế (0:50)
- **Dual-Backend (`D-46`, `D-49`, `D-55`):**
  - `rule` offline (0 ms, tất định): giúp CI/CD và demo không phụ thuộc mạng.
  - `gemini` live: tách thành gói mô-đun `ai_enhancement/llm/{budget,schema,failover,client}.py` (`P5`), đủ 6 lớp phòng vệ (`D-49`).
- **Thăm dò model trực tiếp (`D-55`) & chuyển model nóng:** thay vì đoán tên model, đợt overhaul probe trực tiếp Gemini API (phát hiện `gemini-2.5-*` trả 404, `gemini-4-hydrogen` trả 429) và chốt mặc định **`gemini-3.5-flash-lite`** (887 ms; failover sang `gemini-3.5-flash`, `gemini-3.6-flash`). Admin còn có thể **chuyển trực tiếp giữa 14 phiên bản Gemini khả dụng hoặc về `rule` offline** ngay trên trang Feature Flags (có ghi Audit Log, không cần restart server).

## Slide 9 — Kết quả đánh giá trung thực: Holdout viết tay 192 mẫu & Benchmark `WAA-06` (1:10)
- **Chấm dứt đánh giá "đẹp ảo" (`P1`, `D-52`):** giữ bộ kiểm hồi quy synthetic (`18/18 PASS`) riêng, đồng thời xây tập **holdout tiếng Việt viết tay 192 dòng khóa SHA-256** (`HOLDOUT_LOCK.json`) có khoảng tin cậy **95% Wilson CI**:
  - `SRI-01`: **1.000** · `SRI-02`: **0.933** · `SRI-04`: **0.975** · `SRI-05`: **1.000** · `OKA-01`: **0.972** (từ chối đúng **1.000** vs baseline **0.000**) · `OKA-02`: **0.909**.
  - **Công bố thẳng ca chưa đạt ngưỡng:** `SRI-03` phân loại tự do đạt `0.567` ở `rule` và nhảy vọt lên **`0.804`** ở live `gemini-3.5-flash-lite` (vẫn dưới ngưỡng `0.85` → đánh dấu `FAIL` minh bạch kèm phân tích top-5 ca nhập nhằng).
- **Benchmark `WAA-06` (`10/10 ACs PASS`):**
  - `baseline_rag` (truy xuất đơn bước): Entity F1 **`0.250`**, Exactness **`0.026`**.
  - `WAA-06 Heuristic`: Entity F1 **`0.938`**, Exactness **`0.923`**, p95 **`30.3 ms`**.
  - `WAA-06 Live Gemini`: Entity F1 **`0.934`**, Exactness **`0.923`**, p95 **`13.2 s`**, chống Indirect Injection **`20/20`**, Claim Verification **`100%`**.

## Slide 10 — Live Demo Stage 2 (>35 phút, 100% Web UI) (0:20)
- Khởi động cả 2 dịch vụ bằng 1 lệnh duy nhất: `python scripts/run_demo.py`.
- 8 chương trong `DEMO_SCRIPT.md`: Bật cờ 1-click, chọn model Gemini nóng & chứng minh `401` cổng 8100 → `SRI-01..05` & nhập vai `Dispatcher` hỏi RAG `OKA` → `IDP`/`PAD` trên **3 ca rủi ro thật trong PostgreSQL** (`ORD-000010` quá hạn, xe quay đầu 30 phút, `DOC-000007` nhập trễ 72h) & `Agent Execution Trace` → **Tâm điểm `WAA-06` ReAct Agent (`Gemini` / `Heuristic` / `Replay`)** → Injection tự nhiên & cảnh báo độ tin cậy `< 70%` → Kill Switch & Fail-Closed 3s.

## Slide 11 — Kết luận, Giới hạn & Hướng phát triển (0:50)
- **3 giá trị cốt lõi:** (1) An ninh chuẩn production (JWT ký `roles`, chặn JTI replay `< 1 ms`, loopback-only, atomic resolve, 0 quyền ghi); (2) Có **Dynamic ReAct Agent thực thụ (`WAA-06`)** chứng minh vượt trội `baseline_rag` (`0.25 → 0.938`) và chống Indirect Injection `20/20`; (3) Khoa học & trung thực (`Academic Prototype`, 192 mẫu viết tay khóa SHA-256, cảnh báo độ tin cậy `< 70%`, dám báo `FAIL` ca `SRI-03 0.804`).
- **Giới hạn rõ ràng:** dữ liệu holdout viết tay quy mô học thuật (192 dòng), độ trễ live `Gemini` đa bước ~13s (Admin có thể bật `Heuristic` / `rule` tức thì khi cần phản hồi thời gian thực).
- **Hướng mở rộng:** tích hợp `pgvector` + dữ liệu vận hành thật để mở khóa nhóm `PAD-01/02/03`, hoàn thiện `SRI-03` vượt `0.85` bằng few-shot miền nghiệp vụ, và mở rộng `WAA-06` thêm tool phân tích lịch xe/kho.
- Kết: *"Em xin chân thành cảm ơn Quý Thầy/Cô và Hội đồng, em rất mong nhận được câu hỏi góp ý ạ!"*

---

## PHỤ LỤC A — Chi tiết kỹ thuật (dùng khi Hội đồng hỏi sâu)

- **Kiểm chứng tự động mới nhất (đồng bộ `overhaul-v1.0.0` + bản vá vận hành):**
  - Phase 1: `ruff` + `mypy` (137 files) PASS · `pytest`: **62 passed** · `tests/db`: **23 passed** · `tests/concurrency`: **8 passed** · Alembic upgrade/downgrade/upgrade PASS · `restore_check.py`: 6/6 bất biến `I-1..I-6` PASS.
  - Stage 2: `ruff` (83 files) + `mypy --strict` (67 files) PASS · `pytest`: **35 passed** (bao gồm outbox PostgreSQL thật, 8-thread race atomic resolve, 6-thread race WAA-06 CAS, 4-thread JTI concurrency, ADM `/api/llm/config`, 20 indirect injection payloads, natural VN injection + `<70%` confidence guard).
- **Gắn nhãn dữ liệu Demo trung thực (`P2`):** mọi kịch bản trong Demo Workbench (`ai_enhancement/demo/scenarios.py`) đều gắn rõ badge `Live data` (đọc DB thật qua Phase 1 API) hoặc `Simulated data` (dữ liệu mẫu kiểm chứng kịch bản biên), không lẫn lộn thật-giả.
- **Step-driven Fresh JWT (`D-53`):** `POST /ui/ai/agent/start` khởi tạo phiên `WAA-06`, sau đó trình duyệt/client gọi lặp `POST /ui/ai/agent/{run_id}/advance`; mỗi bước Phase 1 mới cấp 1 JWT sống `≤60s` kèm kiểm tra CAS (Compare-And-Swap) số bước, vừa giữ token siêu ngắn hạn vừa không đứt phiên điều tra đa bước.
- **6 lớp bảo vệ Gemini (`D-49`) + `D-55`:** tách gọn vào `ai_enhancement/llm/`: (1) `attempts=1` tắt retry ẩn SDK + timeout; (2) `schema.py` chuẩn hóa JSON Schema sang OpenAPI + fallback; (3) `ThinkingConfig` phù hợp dòng model; (4) `failover.py` tự dò model sống + failover `gemini-3.5-flash-lite → gemini-3.5-flash → gemini-3.6-flash`; (5) `budget.py` che khóa `AIza...`, circuit breaker, giới hạn token/ngày; (6) Safety Guard chạy trước API + fallback `rule` offline.

## PHỤ LỤC B — Q&A dự phòng cho Hội đồng

1. **Tại sao tách `ai_enhancement/` và `.venv` riêng, lại còn bắt buộc mọi route cổng 8100 phải có JWT?** (`D-28`, `D-51`, `D-54`)
   - Tách `.venv` giữ phần mềm lõi 0 thư viện AI và nâng cấp/tắt AI không ảnh hưởng nghiệp vụ. Đợt overhaul `P0` vá triệt để lỗ hổng tin tưởng mạng nội bộ: cổng `8100` chỉ bind `127.0.0.1`, mọi route (**15/15**) bắt buộc JWT ủy quyền ký cứng `roles` + `feature_key` và lưu `jti` vào `ai_jti_seen` (commit tức thì `< 1 ms`) để chặn dùng lại token.

2. **Hệ thống của em có phải chỉ là gọi LLM / workflow cứng không, hay có "Agent" thực sự?** (`D-50`, `D-53`)
   - Trước overhaul thì `WAA-01/02/05` chủ yếu là Workflow Agent chạy luồng cố định. Sau overhaul `P4`, em đã xây **`WAA-06` — Dynamic Bounded ReAct Agent** thực thụ: từ câu hỏi tự do (vd: *"Kiểm tra đơn ORD-000003 có rủi ro gì không?"*), model tự chọn tool cần gọi ở từng vòng qua **Gemini Function Calling**, đọc kết quả trung gian, quyết định gọi tiếp hay dừng trong biên cứng (`max_steps=6`, `25s`), và bị kiểm soát chặt bằng JWT tươi từng bước + tường lửa Indirect Injection (`20/20`).

3. **Tại sao `SRI-03` chỉ đạt `0.804` (< `0.85`) mà em vẫn báo cáo `FAIL`?** (`D-52`)
   - Vì trên tập **192 câu viết tay khóa SHA-256** có những câu rất ngắn hoặc nhập nhằng giữa hỏi giá vận tải và thuê xe. Thay vì chỉnh tay dữ liệu hay hạ chuẩn để "làm đẹp báo cáo", em giữ nguyên khóa holdout và báo cáo trung thực mức cải thiện thật (`rule 0.567 → gemini 0.804`, +23.7 điểm %) kèm 5 ca lỗi cụ thể để làm cơ sở cải tiến tiếp.

4. **Nếu kẻ tấn công nhúng lệnh prompt injection vào chính ghi chú đơn hàng trong DB thì `WAA-06` xử lý sao?**
   - Đó là **Indirect Prompt Injection**. Khi tool đọc dữ liệu từ Phase 1 trả về, `WAA-06` bọc kết quả bằng **observation framing** tách biệt ranh giới *data vs instruction* và chạy bộ lọc tiêm lệnh trước khi đưa vào bước suy luận tiếp theo; kết hợp RBAC tool whitelist và chỉ cho phép quyền đọc. Kết quả kiểm thử: **20/20** payload tiêm lệnh gián tiếp bị vô hiệu hóa hoàn toàn.

5. **Nếu 2 nhân viên (hoặc 2 tab) cùng bấm "Xác nhận" một `pending_action` thì có bị ghi trùng vào Phase 1 không?**
   - Không. Ở Stage 2, lệnh chốt dùng **atomic SQL `UPDATE ... WHERE id=? AND status='PENDING'`** (đã kiểm chứng bằng test đua 8 luồng: đúng 1 luồng thành công, 7 luồng còn lại nhận `already_resolved`). Ở Phase 1, mỗi thao tác ghi đều đi kèm `Idempotency-Key` và ràng buộc PostgreSQL nên không thể tạo bản ghi trùng.
