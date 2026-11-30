# GHI CHÚ NGƯỜI THUYẾT TRÌNH (SPEAKER NOTES)

> **Tệp slide tương ứng:** `presentation/Logistics_Operations_AI_Presentation.pptx` (14 slides, tỉ lệ 16:9).  
> **Tổng thời lượng khuyến nghị:** **12 – 14 phút** thuyết trình (+ 10–14 phút Live Demo theo `DEMO_SCRIPT.md` hoặc lồng trực tiếp tại Slide 13).  
> **Giọng điệu:** Tự tin, rõ ràng, trung thực khoa học (nhấn mạnh những gì đã kiểm chứng bằng test/số liệu thực, minh bạch giới hạn dữ liệu học thuật).

---

## Slide 1 — Trang bìa (0:30)
- **Lời mở đầu:** *"Kính chào Quý Thầy/Cô và Hội đồng. Hôm nay em xin trình bày đồ án **Hệ thống Quản lý Vận hành Logistics & Tăng cường Trí tuệ Nhân tạo**."*
- **Điểm nhấn:** Nhấn nhanh 4 con số ở chân trang: **40/40 user stories** phần mềm lõi, **50 bảng & 32 triggers** bảo vệ dữ liệu ở PostgreSQL 16, **18/18 chức năng AI** vượt ngưỡng đánh giá, và **100% bộ kiểm thử xanh**.
- **Chuyển ý:** *"Trước khi đi vào kiến trúc, em xin tóm tắt bài toán thực tiễn mà hệ thống giải quyết."*

## Slide 2 — Bài toán thực tiễn & Mục tiêu dự án (1:00)
- **Nội dung nói:**
  - Doanh nghiệp logistics vừa và nhỏ thường vận hành 3 mảng phụ thuộc nhau: **Vận tải hàng hóa**, **Cho thuê xe không tài xế** (dùng chung đội xe với vận tải), và **Kho trung chuyển** (nhập/xuất theo đơn vị tính rời rạc, có xuất kho nối trực tiếp sang chuyến vận tải).
  - Nếu làm thủ công bằng Excel/Zalo, có 4 rủi ro lớn: **trùng lịch xe khi nhiều người gán cùng lúc**, **âm tồn kho**, **thu vượt công nợ / sửa sổ không dấu vết**, và **mất nhiều thời gian tiếp nhận, tra cứu SOP & đối soát**.
  - Vì vậy dự án đặt mục tiêu xây **2 giai đoạn tách biệt**: Phase 1 là phần mềm vận hành độc lập không phụ thuộc AI; Stage 2 là dịch vụ AI vệ tinh chỉ hoạt động ở mức **A0/A1** — hỗ trợ quyết định và tạo nháp, **không bao giờ tự ghi dữ liệu nghiệp vụ**.
- **Chuyển ý:** *"Để đảm bảo nguyên tắc tách biệt này, hệ thống được thiết kế theo kiến trúc ở slide tiếp theo."*

## Slide 3 — Kiến trúc tổng thể 2 Giai đoạn tách biệt (1:15)
- **Nội dung nói:**
  - Trình duyệt người dùng chỉ nói chuyện với **Phase 1 App** (cổng `8000`). Dịch vụ **AI Gateway** (cổng `8100`, nằm trong `.venv` tách biệt) không bao giờ lộ ra internet công khai và không nhận session cookie của người dùng.
  - Khi người dùng mở một vùng AI (AI slot), Phase 1 kiểm tra **feature flag** trước, rồi cấp một **Delegation JWT sống tối đa 60 giây** gửi sang AI Gateway.
  - Khi AI cần đọc dữ liệu từ Phase 1, quyền hiệu lực bằng **giao (∩)** giữa **vai trò sống của người dùng** và **scope chỉ-đọc** của service key — tuyệt đối không có scope ghi (`write:*`).
  - Lỡ dịch vụ AI tắt hoặc quá hạn 3 giây, Phase 1 fail-closed về thông báo `"AI không khả dụng"` và quy trình nghiệp vụ thủ công vẫn chạy bình thường.
- **Chuyển ý:** *"Ở tầng lưu trữ, tụi em áp dụng triết lý 'Cơ sở dữ liệu là một phần của hợp đồng'."*

## Slide 4 — Thiết kế CSDL & Bảo vệ Bất biến (1:15)
- **Nội dung nói:**
  - Không chỉ kiểm tra trong code Python mà khóa chặt ngay trong PostgreSQL 16 với **50 bảng, 32 triggers, 10 views** và **3 DB roles tối thiểu** (`logistics_app`, `app_rw`, `app_ro_analytics`).
  - Điểm nổi bật:
    1. Lịch xe & tài xế dùng ràng buộc **`EXCLUDE USING gist`** kết hợp khóa **`IN_USE`** (`BR-09`): kể cả chuyến trước quá giờ dự kiến mà xe chưa trả thực tế, hệ thống vẫn không cho bắt đầu chuyến sau.
    2. Cột `lot_lines.on_hand` và `service_orders.collected_total` bị **thu hồi quyền `UPDATE` khỏi `app_rw`** — chỉ DB trigger (`trg_whs_post`, `trg_order_totals_sync`) mới được sửa → chặn tuyệt đối lỗi logic ứng dụng làm âm kho hay thu vượt tiền.
    3. Toàn bộ tiền lưu **số nguyên VNĐ (`BIGINT`)**, bảng `audit_log` phân vùng và bất biến, và 3 view `ai_export_*` ẩn danh (`H-07`) không lộ PII cho tầng phân tích.
- **Chuyển ý:** *"Toàn bộ nền tảng này được triển khai theo lộ trình từng mốc rất chặt chẽ."*

## Slide 5 — Quy trình Triển khai Giai đoạn 1 (1:00)
- **Nội dung nói:**
  - Phase 1 đi qua 12 mốc (`M0 → M10` + `Phase 1.1`), mỗi mốc đều có **Exit Gate** (phải xanh toàn bộ test + migration mới sang mốc sau):
    - `M0–M1`: Khung lõi, chốt ERD v2.1 (`M0b`), bảo mật Auth/RBAC/Audit và các hook chờ sẵn cho AI.
    - `M2–M5`: Từ tiếp nhận thiếu trường (`D-17`), website công khai, báo giá PDF tiếng Việt, tới đơn hàng, phụ phí & công nợ.
    - `M6–M8`: Ba mảng tác nghiệp có tranh chấp đồng thời cao nhất (Vận tải, Thuê xe, Kho).
    - `M9–M10 + Phase 1.1`: Dashboard khớp số liệu, xuất CSV chống formula injection, seed UAT/Perf, backup/restore 6 bất biến `I-1..I-6`, và hoàn thiện Proxy AI `H-09`.
- **Chuyển ý:** *"Về mặt công nghệ, tụi em giữ ngăn xếp gọn, chuẩn mực và tách biệt môi trường giữa 2 giai đoạn."*

## Slide 6 — Công nghệ & Công cụ đã sử dụng (0:45)
- **Nội dung nói:**
  - Điểm đáng chú ý là **tách hẳn 2 virtualenv**: `.venv` của Phase 1 chỉ gồm FastAPI, SQLAlchemy 2, Alembic, PostgreSQL 16, Jinja2+HTMX, ReportLab, Argon2, `nh3` — **0 thư viện AI**.
  - `ai_enhancement/.venv` chứa `google-genai`, `jsonschema`, `pypdf` và bộ nhúng tiếng Việt cục bộ. Cả hai giai đoạn đều tuân thủ `ruff` và `mypy --strict` 0 lỗi.
- **Chuyển ý:** *"Bước sang Giai đoạn 2, thách thức lớn nhất là chọn đúng bài toán AI khả thi và kiểm soát rủi ro."*

## Slide 7 — Chiến lược Phạm vi Stage 2: 18/28 chức năng AI (1:00)
- **Nội dung nói:**
  - Trong 28 yêu cầu AI gợi ý của SRS Stage 2, em chủ động sàng lọc và chốt **18/28 chức năng (~64%)** có giá trị cao, dữ liệu đầu vào rõ ràng và đo lường được: đủ 5 chức năng tiếp nhận `SRI`, 3 tri thức `OKA`, 2 chứng từ `IDP`, 2 bất thường `PAD`, 3 agent `WAA`, 3 phân tích/giám sát `MAA`.
  - Chủ động xếp **10 chức năng vào trạng thái `DEFERRED`** và giải thích minh bạch lý do: dự báo ML cần dữ liệu lịch sử nhiều tháng (`PAD-01..03`, `MAA-03/04`), OCR chữ viết tay thiếu tập scan thực (`IDP-01/03`), và Phase 1 chưa có thực thể Khiếu nại/Đổi đơn (`WAA-03/04`). Đây là kỷ luật quản trị phạm vi quan trọng để không làm AI "ảo".
- **Chuyển ý:** *"Để rút ngắn thời gian và nâng độ tin cậy cho Stage 2, em cũng kế thừa có chọn lọc từ 2 dự án AI trước đó."*

## Slide 8 — Kế thừa có chọn lọc từ 2 Dự án trước (1:00)
- **Nội dung nói:**
  - Từ dự án **`AI Agent Development`**: kế thừa khung Dual-Backend `rule` + `gemini`, `Bounded Orchestrator`, `JSON-Schema/RBAC Dispatcher`, `Redacted Trace` và cơ chế giải xung đột phiên bản tài liệu RAG (`ACTIVE` vs `SUPERSEDED`).
  - Từ dự án **`RAG ( Done )`**: kế thừa cấu trúc `Versioned Index Bundle` kiểm SHA-256 + rollback nóng qua `active_index.json`, bộ trích xuất thực thể tiếng Việt cục bộ (SĐT, địa chỉ, số lượng không nhãn), bộ lọc `SAFETY_PATTERNS` tiếng Việt, và khuôn mẫu Eval JSONL `dev/test/holdout`.
  - Nhấn mạnh phần **loại bỏ**: không copy bất kỳ nghiệp vụ travel/e-commerce, SQLite mock hay nhánh tự ghi DB nào — toàn bộ được viết lại sạch theo hợp đồng Phase 1.
- **Chuyển ý:** *"Đặc biệt, một kinh nghiệm kỹ thuật xương máu tụi em đã xử lý triệt để là phần giao tiếp với Gemini API."*

## Slide 9 — Giải quyết bài toán Gemini API & Dual-Backend (1:15)
- **Nội dung nói:**
  - Khi tích hợp `google-genai` thực tế ở dự án trước từng gặp nhiều lỗi treo timeout, 400 schema và 504 deadline. Lần này tụi em chuẩn hóa thành **6 lớp bảo vệ bắt buộc (`D-49`)**:
    1. Tắt retry ngầm của SDK (`attempts=1`) + timeout rõ ràng để không bị treo dây chuyền.
    2. Chuyển đổi JSON Schema Draft 2020-12 sang OpenAPI Schema của Gemini, kèm fallback plain-JSON + lọc markdown fence khi gặp 400.
    3. Cấu hình `ThinkingConfig` phù hợp từng đời model (`budget=0` ở 2.5 Flash, `LOW/MINIMAL` ở 3.x/4.x) để tránh ngốn token gây 504.
    4. Tự dò model sống qua `models.list()` + nhảy tối đa 4 model dự phòng khi gặp 404/503/504.
    5. Regex che `AIza...` trong mọi log lỗi + Circuit Breaker + giới hạn token ngày.
    6. Chạy Safety Guard trước API và luôn có **chế độ `rule` offline 0ms** — đảm bảo test, CI và buổi bảo vệ chạy ổn định 100% kể cả khi mất mạng.
- **Chuyển ý:** *"Bây giờ em xin đi nhanh qua cách 2 nhóm tính năng lõi RAG và NLP hoạt động."*

## Slide 10 — Chi tiết Knowledge RAG (OKA) & Intake NLP (SRI) (1:00)
- **Nội dung nói:**
  - **Nhóm `OKA`:** Kho tài liệu `Business_Documents` phân chia rõ quyền `public`, `staff`, `mgr_admin`. Truy vấn của khách công khai cố hỏi tài liệu kiểm toán nội bộ `GUIDE-INT-001` bị chặn và trả về `"Chưa đủ căn cứ"`. Tài liệu bản cũ `POL-TRN-001 v1.0 SUPERSEDED` tự động bị loại, chỉ trích dẫn bản `v2.0 ACTIVE`.
  - **Nhóm `SRI`:** Mọi định danh (mã `REQ`, biển số, SĐT, trọng lượng) được đóng băng trước khi chuẩn hóa nên tỷ lệ sai lệch là **0%**. Thực thể tiếng Việt được bóc tách cục bộ (`D-35`) và che PII trước khi gửi ra model ngoài. Câu hỏi làm rõ `SRI-05` bám đúng `/completeness` nên không hỏi lại thông tin đã có.
- **Chuyển ý:** *"Các năng lực này sau đó được lắp ghép vào tầng Agent, Chứng từ và Phân tích."*

## Slide 11 — Agents (WAA), Chứng từ (IDP), Bất thường (PAD) & Báo cáo (MAA) (1:00)
- **Nội dung nói:**
  - **Agents (`WAA-01/02/05`):** Mọi tool đều chỉ đọc hoặc tạo nháp **`pending_action`**. Khi nhân viên bấm Xác nhận, chính trình duyệt của nhân viên gọi Phase 1 kèm `Idempotency-Key` và dấu vết `entry_source=AI_ASSISTED` — bảo đảm kiểm quyền và audit trọn vẹn. Riêng **`WAA-05`** tự động đối soát cuối ngày 6 bất biến `I-1..I-6`.
  - **Chứng từ & Bất thường (`IDP/PAD`):** Bắt quá tải xe, lùi công-tơ-mét, lệch bảng kê PDF, tóm tắt sự cố có quy tắc **cấm tự nhận trách nhiệm bồi thường**, cảnh báo lịch xe sát giờ (<60 phút dễ chạm `BR-09`).
  - **Phân tích (`MAA`):** Câu hỏi số liệu ánh xạ thẳng vào `/api/v1/metrics/{id}` — số tiền VNĐ 100% lấy từ SQL view, không bao giờ để LLM tự cộng trừ.
- **Chuyển ý:** *"Toàn bộ tuyên bố kỹ thuật trên đều được chứng minh bằng số liệu kiểm thử và đánh giá định lượng."*

## Slide 12 — Kết quả Kiểm thử & Đánh giá Định lượng (1:15)
- **Nội dung nói:**
  - **Phase 1 + 1.1:** 93/93 test pass trên PostgreSQL 16 thật (58 unit/integration/negative/security, 23 DB guards dưới `app_rw`, 8 race concurrency, 3 E2E, 1 perf), 0 lỗi `ruff` & `mypy --strict`.
  - **Stage 2:** 7/7 bộ test unit/contract/security pass; bộ đánh giá CLI trên 11 tập dữ liệu tiếng Việt (`0%` rò rỉ giữa `dev` và `test`/`holdout`) đạt **18/18 PASS** trên cả 2 tập, vượt xa baseline phi-ML.
  - Chia sẻ thêm câu chuyện thực tế khi đánh giá: lần chạy eval đầu chỉ đạt `13/18`, chính bộ eval đã giúp phát hiện 4 lỗi thật (ví dụ từ khóa `"kho"` khớp nhầm chuỗi con của `"không"` trong `SRI-03`, và ngưỡng từ chối câu hỏi ngoài phạm vi ở `OKA-01`) để sửa từ tập `dev` rồi mới kiểm chứng lại trên `holdout` đạt `18/18`.
- **Chuyển ý:** *"Sau đây em xin chuyển sang phần trình diễn trực tiếp trên hệ thống."*

## Slide 13 — Lộ trình Live Demo (0:30 — chuyển sang màn hình demo)
- **Nội dung nói:** Giới thiệu nhanh 6 phân cảnh sẽ chạy trong `DEMO_SCRIPT.md` (Web công khai → Báo giá PDF/Công nợ → Điều phối/Kho → Audit/Feature Flags → Stage 2 AI Proxy/Bảo mật/Eval CLI), sau đó chuyển cửa sổ sang trình duyệt & terminal.

## Slide 14 — Kết luận, Giới hạn & Hướng phát triển (0:45)
- **Nội dung nói:**
  - Tóm lại 3 điểm mạnh nhất: **(1) Phần mềm lõi chặt chẽ mức DB & Concurrency**, **(2) AI tách biệt, an toàn A0/A1, che PII & chặn injection 100%**, **(3) Dual-Backend + bộ eval định lượng dễ tái lập**.
  - Nêu thẳng giới hạn học thuật: tập eval Stage 2 là dữ liệu tổng hợp/UAT (`v1.0-synthetic`); khi triển khai thực tế sẽ mở rộng `pgvector` + Gemini Embeddings, giám sát drift trên `MAA-05`, và mở khóa `WAA-03/04` ở Phase 1.2.
  - Kết thúc: *"Em xin chân thành cảm ơn Quý Thầy/Cô và rất mong nhận được các câu hỏi góp ý của Hội đồng ạ!"*

---

## PHỤ LỤC: CÂU HỎI Q&A DỰ PHÒNG CỦA HỘI ĐỒNG & GỢI Ý TRẢ LỜI

1. **Hội đồng hỏi: *"Tại sao không tích hợp thẳng thư viện Gemini vào backend FastAPI Phase 1 cho gọn mà lại tách ra `ai_enhancement/` và `.venv` riêng?"***
   - **Trả lời:** Tách biệt giúp thỏa mãn 3 mục tiêu kỹ thuật quan trọng (`D-28`): (1) Hệ thống vận hành lõi không bao giờ bị kéo sập hay phình dependency bởi SDK AI thay đổi nhanh; (2) Ép buộc mọi tương tác AI phải đi qua hợp đồng API + ủy quyền `X-Delegation` (không có đường tắt đọc/ghi thẳng bảng DB Phase 1); (3) Có thể nâng cấp, rollback hoặc tắt hẳn dịch vụ AI (`ai.enabled = false`) mà không cần deploy lại phần mềm lõi.

2. **Hội đồng hỏi: *"Nếu người dùng cố tình tấn công Prompt Injection qua ô ghi chú khách hàng để AI tự duyệt phụ phí hoặc xem dữ liệu người khác thì sao?"***
   - **Trả lời:** Hệ thống có **4 lớp phòng thủ độc lập (Defense-in-Depth)**: (1) Round-1 `SAFETY_PATTERNS` chặn chuỗi tấn công tiếng Việt/Anh trước khi gọi LLM; (2) AI hoàn toàn không có scope `write:*` và không có tool nào ghi Phase 1 DB; (3) RAG và Phase 1 API đều lọc theo đúng vai trò sống của người dùng (`roles ∩ scopes`), nên kể cả prompt lọt qua cũng không lấy được tài liệu hay bản ghi vượt quyền; (4) Post-Generation Guard chặn mọi câu trả lời bịa đặt trạng thái phê duyệt hoặc nhận lỗi pháp lý. Toàn bộ đã được kiểm chứng trong `ai_enhancement/tests/security/`.

3. **Hội đồng hỏi: *"Tại sao kết quả eval đạt `1.0` trên nhiều chỉ số — có phải bị overfitting hay rò rỉ dữ liệu không?"***
   - **Trả lời:** Em rất cảm ơn câu hỏi này — tụi em ghi rõ trong `model_cards.md` và `PROJECT_REPORT.md` rằng tập đánh giá Stage 2 là **dữ liệu tổng hợp tiếng Việt có cấu trúc (`v1.0-synthetic`, `Q-18`/`D-47`)** phục vụ kiểm chứng kỹ thuật trong phạm vi đồ án học thuật, đồng thời có hàm `verify_zero_split_leakage()` đảm bảo 0% trùng lặp giữa `dev`, `test` và `holdout`. Trên dữ liệu thực tế nhiều nhiễu và diễn đạt tự do hơn, chỉ số sẽ thấp hơn — đó là lý do tụi em thiết kế sẵn **chế độ kết hợp `gemini`** (để xử lý ca mơ hồ) và **dashboard `MAA-05`** để theo dõi feedback người dùng & phát hiện drift khi vận hành thật.

4. **Hội đồng hỏi: *"Hệ thống đảm bảo không trùng lịch xe và không âm kho khi 2 nhân viên bấm cùng một mili-giây như thế nào?"***
   - **Trả lời:** Tụi em không dựa vào kiểm tra `if/else` thông thường ở tầng Python vì sẽ bị race condition. Với lịch xe, PostgreSQL dùng ràng buộc **`EXCLUDE USING gist`** trên khoảng `[start_at, end_at)` và unique index `IN_USE` (`BR-07/09`). Với tồn kho, `trg_whs_post` khóa dòng `FOR UPDATE` + `CHECK (on_hand >= 0)`, còn quyền `UPDATE` cột `on_hand` bị thu hồi khỏi `app_rw`. Cả hai đã được chứng minh bằng **8 bài test đua đa luồng dùng `threading.Barrier`** trong `tests/concurrency/` trên PostgreSQL 16 thật.
