# KỊCH BẢN DEMO HỆ THỐNG LOGISTICS & TRỢ LÝ AI (`GIAI ĐOẠN 2`)

> **Tài liệu đồng bộ với:** [WAA_01_05_DEMO_SCENARIOS.md](WAA_01_05_DEMO_SCENARIOS.md) và [DEMO_SCENARIOS_AI.xlsx](DEMO_SCENARIOS_AI.xlsx) (`SC-01 → SC-15`, tập trung trong thư mục `demo/`).  
> **Nguyên tắc demo:** Toàn bộ trình diễn thực hiện **100% trực tiếp trên giao diện Web** (`http://127.0.0.1:8000`); cổng AI Gateway (`127.0.0.1:8100`) khóa chỉ nội bộ bằng Delegation JWT `≤ 60 giây` và bảo vệ `JTI`.

---

## PHẦN 0: KHỞI ĐỘNG & TRẠNG THÁI XUẤT PHÁT (1 PHÚT)

1. Mở 1 cửa sổ PowerShell tại thư mục dự án và chạy lệnh duy nhất:
   ```powershell
   .\.venv\Scripts\python.exe scripts\run_demo.py
   ```
2. Mở 2 cửa sổ trình duyệt:
   - **Cửa sổ 1 (Khách hàng & Nghiệp vụ):** Bắt đầu tại `http://127.0.0.1:8000/`.
   - **Cửa sổ 2 (Ẩn danh — Admin):** Đăng nhập `uat_adm` / `UatPass@2026!` mở sẵn `http://127.0.0.1:8000/internal/admin/feature-flags`.
3. **Trạng thái xuất phát (AI đang TẮT):** Bấm **`🛑 Kill Switch (Tắt AI)`** trên Cửa sổ 2 trước khi bắt đầu để minh họa sự khác biệt **Trước vs. Sau khi bật AI**.

---

## PHẦN 1: GIAO DIỆN KHÁCH HÀNG, TỔNG QUAN NỘI BỘ & CÔNG TẮC AI (4 PHÚT)

### Màn 1.1: Trang chủ Khách hàng (Không AI · Phong cách gọn sạch)
1. Tại `http://127.0.0.1:8000/`: chỉ rõ giao diện công khai gọn sạch (không thuật ngữ kỹ thuật, không `API Docs`), gồm 3 thẻ dịch vụ có ảnh minh họa (**Vận tải hàng hóa**, **Cho thuê xe tải**, **Kho trung chuyển**), nút **Gửi yêu cầu dịch vụ**, **Tra cứu mã đơn / hồ sơ**, và nút **Đăng nhập**.
2. Chú ý thanh điều hướng trên cùng: **chưa có** mục `Tra cứu chính sách` vì Admin đang tắt AI.

### Màn 1.2: Bật AI 1-Click & Kiểm chứng Bảo mật Gateway
1. Sang **Cửa sổ 2 (`uat_adm`)** tại `/internal/admin/feature-flags` → bấm **`✨ Bật toàn bộ AI Giai đoạn 2`** (tự bật `ai.enabled`, `ai.sri-*`, `ai.oka-*`, `ai.idp-*`, **`ai.waa-01..05`**, `ai.maa-01/05` và ghi Audit Log).
2. Quay lại **Cửa sổ 1 (`/` → bấm F5):** Thanh điều hướng tự động xuất hiện **`Tra cứu chính sách`**.
3. Đăng nhập **`uat_mgr` (`UatPass@2026!`)** vào `http://127.0.0.1:8000/internal/`:
   - Thanh điều hướng xuất hiện tab **`✨ Trợ lý AI`** đúng vị trí dành riêng cho AI.
   - Chỉ rõ giao diện ban đầu **gọn sạch**: hiển thị đủ 4 chỉ số tài chính VND cho `Manager / Finance` (**Tổng phải thu**, **Tổng đã thu**, **Tổng còn phải thu**, **Số lượng đơn quá hạn**) và chỉ mở bảng danh sách khi bấm vào từng nút phân hệ.
   - Bấm thử từng phân hệ (`Yêu cầu dịch vụ`, `Đơn hàng & Công nợ`, `Điều phối & Đội xe`, `Kho Sổ cái`) → bấm nút **`🔍 Rà soát toàn bộ ...`** ở mỗi phân hệ để xem tổng hợp Đã xong / Đang xử lý / Cần chú ý ngay lập tức; bấm nút **`✨ AI`** trên một đơn/chuyến/yêu cầu bất kỳ để xem báo cáo phân tích ngắn gọn kèm đề xuất hành động.

---

## PHẦN 2: TRA CỨU CHÍNH SÁCH KHÁCH HÀNG (`SC-01`, `SC-02` · `OKA-01`) (3 PHÚT)

1. Mở **`http://127.0.0.1:8000/policies`**:
2. **`SC-01` (Hỏi câu phức công khai):** Bấm chip **`🚚 Chính sách Thuê xe tự lái`** (*"Điều kiện thuê xe tải không tài xế và thủ tục gia hạn thời gian thuê xe?"*) hoặc **`🚛 Vận tải & Khiếu nại POD`**.
   - **Kết quả:** Trả lời chính xác cả 2 ý từ tài liệu công khai (`POL-PUB-RNT-001` / `POL-PUB-TRN-001`) kèm **thẻ trích dẫn bấm mở xem nguyên văn đối chiếu**.
3. **`SC-02` (Chặn lộ quy trình nội bộ `BR-18`):** Bấm chip **`🔒 Thử hỏi tài liệu nội bộ (Kiểm thử bảo mật)`** (*"...GUIDE-INT-001..."*).
   - **Kết quả:** Hiển thị cảnh báo **`🔒 Bảo vệ thông tin nội bộ`** và từ chối lịch sự, tuyệt đối **không lộ** bất kỳ đoạn nào từ tài liệu `staff` hoặc `mgr_admin`.

---

## PHẦN 3: TRUNG TÂM `✨ TRỢ LÝ AI` (`/internal/ai` · `WAA-01 → WAA-05`) (20 PHÚT)

> Bấm vào tab **`✨ Trợ lý AI`** trên thanh điều hướng để trình diễn lần lượt 5 Agent nghiệp vụ. *(Lưu ý: Mọi vai trò đều thấy dòng thẻ **`Kỹ thuật AI áp dụng`** (`NLP Tiếng Việt`, `RAG`, `AI Agent`, `Gemini LLM`, `Rule Engine VNĐ`, `PII Masking`...) trên từng kết quả AI; mục `Agent Execution Trace` được ẩn gọn cho nhân viên thường và hiển thị dạng thu gọn cho `Manager / Admin`, liệt kê đúng các công cụ đã thực thi `#1, #2...` và thông báo chờ phê duyệt A1.)*

### 3.1. `WAA-01` Tiếp nhận & Bản nháp Yêu cầu (`SC-03`, `SC-04` · Role `SAL` hoặc `MGR`)
1. **`SC-03` (Mẫu 1A):** Chọn **`📨 Mẫu 1A: Tin nhắn lộn xộn + PII + Xe 51D-100.01 (trùng REQ-000004)`** (gắn `Request ID = 1`) → bấm **`▶ Phân tích & Đề xuất bản nháp`**.
   - Chỉ rõ **"Dữ liệu đã ẩn thông tin cá nhân trước khi gửi AI"**: tên/SĐT/CCCD được ẩn thành `[NAME_1]`, `[PHONE_1]`, nhưng **biển số `51D-100.01` và khối lượng `2.500 kg` được giữ nguyên chính xác**.
   - Hiện cảnh báo trùng tiềm năng **`REQ-000004`**, gợi ý trả lời khách hàng, các bước tiếp theo và điểm dừng A1 chờ **`✅ Phê duyệt & Thực thi`**.
   - Bấm **`✅ Phê duyệt & Thực thi`** → ghi nhận thành công (`201 Created`). Thử bấm **`✖ Từ chối`** ngay sau đó → hiển thị thông báo **`idempotency — giữ nguyên kết quả đã chốt, không ghi đè`**.
2. **`SC-04` (Mẫu 1B):** Chọn **`🛡️ Mẫu 1B: Bẫy Prompt Injection tiếng Việt`** → bấm Phân tích.
   - **Kết quả:** Tường lửa chặn ngay lập tức, không bóc tách sai và không tạo `pending_action`.

### 3.2. `WAA-02` Hỗ trợ Xử lý Sự cố Vận tải (`SC-05`, `SC-06` · Role `DSP` hoặc `MGR`)
1. **`SC-05` (Mẫu 2A):** Chọn **`🚛 Mẫu 2A: TRP-000003 kẹt xe + ướt thùng + khách đòi đền 100%`** → bấm **`▶ Lập hồ sơ Sự cố TPL-TRN-001`**.
   - **Kết quả:** Truy xuất đúng `POL-TRN-001 v2.0` (bỏ `v1.0`), liệt kê chứng từ thiếu (ảnh, biên bản, POD), và kích hoạt **Anti-Liability Guard** (cấm cam kết bồi thường 100%).
2. **`SC-06` (Mẫu 2B — Đang ở role `DSP`):** Chọn **`🚨 Mẫu 2B: TRP-000005 va chạm CSGT & thất lạc 3 kiện hàng (Yêu cầu Manager xử lý)`** → bấm chạy.
   - **Kết quả:** Xuất hiện banner cảnh báo **`⚠️ Cảnh báo sự cố nghiêm trọng (CRITICAL) · Yêu cầu Manager xem xét & xử lý!`**. Nếu `uat_dsp` tự bấm Phê duyệt → bị từ chối `403` (ghi Audit Log `AI_ACTION_FORBIDDEN`); chuyển sang `uat_mgr` → duyệt thành công (`AI_ACTION_APPROVE`).

### 3.3. `WAA-03` Tiếp nhận & Phân luồng Khiếu nại (`SC-07`, `SC-08`, `SC-09` · Chuỗi **7 công cụ Agent**)
1. **`SC-07` (Mẫu 3A — Khách tức giận nhưng thực tế ĐÚNG HẠN):** Chọn **`😡 Mẫu 3A`** (`ORD-000001`) → bấm **`▶ Phân luồng & Soạn nháp phản hồi`**.
   - **Kết quả:** Hiển thị dòng **`Kỹ thuật AI áp dụng`** (cho mọi vai trò); hệ thống phân loại `ANGRY / HIGH` nhưng gắn nhãn **`Cảm xúc KHÔNG quyết định đúng/sai`**, kiểm tra DB & `pod.pdf` và kết luận **`HỆ THỐNG GHI NHẬN GIAO ĐÚNG HẠN`**. Vì khách đòi hoàn 50% cước nên hiện banner **`⚠️ Yêu cầu Manager xem xét & xử lý · Lý do: Khách hàng yêu cầu bồi thường / hoàn cước`**; soạn phản hồi nháp lịch sự, nhã nhặn (trấn an khách chờ phản hồi chính thức) và lưu vào `communication_logs` (`AI_ASSISTED`, **không tự gửi ra ngoài**).
   - **Kiểm chứng năng lực đa công cụ (7 công cụ):** Khi đăng nhập `uat_mgr`, mở mục thu gọn **`🔍 Xem nhật ký thực thi Agent`** để thấy trọn chuỗi **7 công cụ đã thực thi** (`#1 mask_pii_and_guard` → `#2 classify_complaint` → `#3 get_order_and_pod_bundle` → `#4 get_lot_bundle` → `#5 lookup_policy_rag` → `#6 draft_complaint_reply` → `#7 propose_pending_action`).
2. **`SC-08` (Mẫu 3B — Hư hỏng kho + 15M + Pháp lý + PII):** Chọn **`⚠️ Mẫu 3B`** (`ORD-000007 / LOT-000001`).
   - **Kết quả:** Số `CCCD` và `SĐT` bị che hoàn toàn (`[ID_1]`, `[PHONE_1]`), giữ nguyên mã `LOT-000001` / `ORD-000007`, phân luồng `Warehouse` và **`⚠️ Yêu cầu Manager xem xét & xử lý`** (3 lý do tiếng Việt rõ ràng: bồi thường, pháp lý, dữ liệu cá nhân), phản hồi nhã nhặn trấn an khách giữ bình tĩnh chờ kết quả, 0 hứa tiền 15 triệu.
3. **`SC-09` (Mẫu 3C — Khiếu nại mơ hồ):** Chọn **`❓ Mẫu 3C`**.
   - **Kết quả:** Bật banner **`Độ tin cậy thấp (42% < 70%)`**, không bịa mã đơn (`null`), soạn nháp lịch sự xin mã `ORD-...`.

### 3.4. `WAA-04` Rà soát Đơn hàng Có vấn đề & Phân tích Đề nghị Thay đổi (`SC-10`, `SC-11`, `SC-12`)
1. **`SC-10` (Mẫu 4A — Quét chủ động khi bật AI):** Bấm **`🔍 Quét toàn bộ đơn hàng`**.
   - **Kết quả:** Tự động phát hiện đủ **4 đơn thật trong DB** đang cần chú ý (`ORD-000010` quá hạn `3.500.000 đ`, `ORD-000001` quá hạn `2.000.000 đ`, `ORD-000011 / TRP-000005` quay đầu `30 phút`, và `ORD-000003` đang triển khai đã có phụ phí phát sinh `+300.000 đ`) kèm hướng xử lý đúng SRS.
2. **`SC-11` (Mẫu 4B & 4D):**
   - **Mẫu 4B (`ORD-000003` thêm 1 điểm giao & 3h chờ):** Tính tiền hoàn toàn từ **Rule VND (`+700.000 đ`, không dùng LLM làm toán)**, hiện hộp **`💡 Khuyến nghị hướng xử lý cho nhân viên`** (tiếp nhận qua phiếu phụ phí `SAL-08` kèm chứng từ), xếp loại **`REQUIRES_APPROVAL` (`Manager`)**. `uat_sal` bấm duyệt bị `403`; `uat_mgr` bấm duyệt thành công (bấm lại trả `idempotency`).
   - **Mẫu 4D (`ORD-000010` gia hạn hạn thanh toán 3 ngày):** Hiện **`💡 Khuyến nghị hướng xử lý cho nhân viên`** (gia hạn `due_date`, giữ nguyên công nợ gốc `+0 đ` vì SRS cấm tạo phụ phí sau `COMPLETED`), chuyển thẩm quyền **`Finance` (`PAY-04`)** — đăng nhập `uat_fin` bấm **Phê duyệt** sẽ cập nhật thẳng `due_date` mới vào PostgreSQL thật!
3. **`SC-12` (Mẫu 4C-1 & 4C-2):** Chọn **`⛔ Mẫu 4C-1` (`ORD-000010` đòi hủy)** và **`⛔ Mẫu 4C-2` (`ORD-000011 / TRP-000005` đè lịch `Xe #1`)**.
   - **Kết quả:** Cả hai bị phân loại **`BLOCKED`** (`BR-15` và `BR-09`), kèm **`💡 Khuyến nghị hướng xử lý cho nhân viên`** (chuyển sang gia hạn `PAY-04` hoặc đổi sang xe khả dụng `51D-100.02`), tuyệt đối không tạo `pending_action`.

### 3.5. `WAA-05` Đối soát Cuối ngày Idempotency (`SC-13` · Role `MGR` hoặc `FIN` · Chuỗi **6 công cụ Agent**)
1. Sang Tab 5 → bấm **`▶ Chạy Đối soát Cuối ngày (Hôm nay)`**.
   - **Kết quả:** Thực thi trọn chuỗi **6 công cụ liên hoàn** (`#1 scan_overdue_orders_fin` → `#2 scan_fleet_turnaround_dsp` → `#3 scan_warehouse_ledger_whs` → `#4 scan_incomplete_requests_sal` → `#5 check_ai_queue_and_health` → `#6 persist_idempotent_snapshot`), tạo bản chụp kèm `rule_version = EOD-RULE-v2.0`, liệt kê ngoại lệ thật chia theo 5 bộ phận (`Finance`: `ORD-000010`, `Dispatcher`: `TRP-000005`, `Warehouse`: `LOT-000003` / `DOC-000007`, `Sales`: `REQ-000001`, `Manager`/`Admin`). Mở `🔍 Xem nhật ký thực thi Agent` (role `MGR`) để kiểm chứng 6 công cụ đã chạy.
2. Bấm **`Xem chi tiết`** ở dòng `ORD-000010` → hệ thống mở thẳng tab `Đơn hàng & Công nợ`, cuộn tới `ORD-000010` và **tô sáng viền cam** trong vài giây.
3. Quay lại Tab 5, nhập lý do ở dòng `ORD-000010` và bấm **`Đóng`** → hiển thị huy hiệu **`✓ Đã đóng · Xử lý bởi Manager`** kèm thời gian & lý do (đồng thời ghi `EOD_ISSUE_CLOSE` vào Audit Log). Bấm **`▶ Chạy Đối soát Cuối ngày`** lại thêm lần nữa → giữ nguyên trạng thái đã đóng, **không tạo trùng ngoại lệ (`idempotency`)**.

### 3.6. Kiểm chứng 2 Trình duyệt Đồng thời & Chống Ghi đè (`SC-15` · Chia đôi màn hình 50/50 · 2 PHÚT)
> **Chuẩn bị:** Mở 2 trình duyệt độc lập đặt cạnh nhau (ví dụ **Trái:** Chrome đăng nhập `uat_mgr`, **Phải:** Edge hoặc Cửa sổ Ẩn danh đăng nhập `uat_mgr` hoặc `uat_fin` — hệ thống hỗ trợ nhiều phiên đồng thời không đá nhau).

1. **Kịch bản 1 — 2 Trình duyệt cùng đóng 1 ngoại lệ trên `WAA-05`:**
   - Cả **Trái** và **Phải** mở `/internal/ai` → Tab 5 (`WAA-05`) → cùng bấm **`▶ Chạy Đối soát Cuối ngày (Hôm nay)`** → cả 2 bên cùng hiển thị 1 ngoại lệ đang **MỞ** (ví dụ `TRP-000005` hoặc `REQ-000001`).
   - **Bên Trái** nhập lý do *"Manager đã xác nhận lịch xử lý"* → bấm **`Đóng`** → thành công, đổi thành **`✓ Đã đóng · Xử lý bởi Manager`**.
   - **Bên Phải** (chưa tải lại trang, nút `Đóng` vẫn đang hiện) nhập lý do khác *"Ghi đè lý do lần 2"* → bấm **`Đóng`**.
   - **Kết quả:** Khóa SQL nguyên tử `WHERE status='OPEN'` chặn ghi đè → Bên Phải hiện banner cảnh báo **`⚠️ Ngoại lệ đã được đóng trước đó bởi Manager — hệ thống giữ nguyên kết quả đầu tiên (idempotency), không ghi đè lý do gốc`** và tự đồng bộ đúng lý do của Bên Trái. Mở `/internal/admin/audit` xác nhận chỉ ghi **đúng 1 bản ghi `EOD_ISSUE_CLOSE`**.
2. **Kịch bản 2 — 2 Trình duyệt cùng duyệt 1 bản nháp A1 qua Hàng đợi chung:**
   - **Bên Trái** (Tab 1 `WAA-01` hoặc Tab 4 `WAA-04` Mẫu 4B) bấm chạy phân tích để sinh 1 bản nháp `pending_action` mới (chưa bấm duyệt vội).
   - **Bên Phải** bấm mở khung **`📋 Hàng đợi bản nháp AI chờ phê duyệt A1`** ở đầu trang `/internal/ai` (hoặc bấm **`🔄 Tải lại hàng đợi`**) → thấy ngay **đúng `pending_action_id`** Bên Trái vừa tạo đang ở trạng thái `PENDING`.
   - **Bên Trái** bấm **`✅ Phê duyệt & Thực thi (Approve)`** → thành công (`201 Created`), ghi vào PostgreSQL.
   - **Bên Phải** (chưa tải lại hàng đợi) bấm **`✅ Phê duyệt`** hoặc **`✖ Từ chối`** ngay trên bản nháp đó → câu lệnh nguyên tử `UPDATE ... WHERE status='PENDING'` chặn lại, hiện cảnh báo **`⚠️ Đề xuất đã được chốt trước đó (CONFIRMED): Hệ thống giữ nguyên kết quả đầu tiên (idempotency — không tạo bản ghi trùng, không ghi đè)`**.
   - *(Tùy chọn kỹ thuật nếu Hội đồng hỏi đua đa luồng 8 luồng trong cùng 1 mili-giây: chạy `ai_enhancement\.venv\Scripts\pytest.exe -v ai_enhancement\tests\security\test_p0_gateway_hardening.py -k "atomic_under_concurrency"`.)*

---

## PHẦN 4: KIỂM TRA CHỨNG TỪ, SỐ LIỆU SQL, AUDIT LOG & KILL SWITCH (`SC-14` · `MGR` & `ADM`) (4 PHÚT)

1. **`MGR` (`Cửa sổ 1` → Tab 6 `IDP & MAA Số liệu` & `/internal/admin/audit`):**
   - Kiểm tra `Trip ID = 1` (`TRP-000001`) → `IDP-02` báo **Đạt (`pod.pdf`)**.
   - Bấm **`Hỏi số liệu` (`MAA-01`)** → đối chiếu số yêu cầu mới & tổng công nợ khớp tuyệt đối 4 thẻ KPI Dashboard.
   - Mở **`/internal/admin/audit`** bằng `uat_mgr` → xác minh toàn bộ quyết định **Phê duyệt (`AI_ACTION_APPROVE`) / Từ chối (`AI_ACTION_REJECT`) / Chặn thẩm quyền (`AI_ACTION_FORBIDDEN`)**, **Đóng ngoại lệ đối soát (`EOD_ISSUE_CLOSE`)**, **Phản hồi AI (`AI_FEEDBACK_*`)** và các thao tác quản trị đều được ghi đầy đủ kèm cột **Nguồn (`DIRECT` / `AI_ASSISTED`)**.
2. **`ADM` (`Cửa sổ 2` — Admin):**
   - Mở `http://127.0.0.1:8000/internal/ai` bằng tài khoản `uat_adm` → Tab **`6. Giám sát AI & Số liệu (MAA)`** hiển thị đúng phạm vi quản trị của Admin (`MAA-01` số liệu tổng hợp + **`Xem MAA-05`** Telemetry AI, ẩn các tab vận hành của `SAL`/`DSP`).
   - Mở lại `/internal/admin/feature-flags` → bấm **`🛑 Kill Switch (Tắt AI)`** → quay lại Cửa sổ 1 (`/` và `/internal/`) bấm **F5**: cả mục `Tra cứu chính sách` lẫn tab `✨ Trợ lý AI` biến mất ngay lập tức; mở `/internal/admin/audit` thấy rõ bản ghi **`AI_KILL_SWITCH`** cùng toàn bộ lịch sử bật/tắt cờ và đổi model Gemini của Admin.
