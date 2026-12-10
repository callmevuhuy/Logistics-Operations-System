# BÁO CÁO TỔNG HỢP CÁC CHỨC NĂNG AI BỊ HOÃN / LƯỢC BỎ (STAGE 2 — `DEFERRED`)

> **Dự án:** Hệ thống Quản lý Vận hành Logistics & Tăng cường Trí tuệ Nhân tạo (`Logistics Operations System`)  
> **Cập nhật trạng thái:** 2026-12-10 *(Đồng bộ sau đợt Overhaul `P-1 → P5` & Redo `WAA-01..05`)*  
> **Quyết định tham chiếu:** [`D-40`](docs/06_DECISIONS.md), [`D-45`](docs/06_DECISIONS.md), [`D-50`](docs/06_DECISIONS.md), [`D-52`](docs/06_DECISIONS.md), [`Q-18`](docs/06_DECISIONS.md)  
> **Nguồn đối chiếu:** [`docs/10_STAGE2_AI_ANALYSIS.md`](docs/10_STAGE2_AI_ANALYSIS.md) · [`docs/14_AI_REQUIREMENT_CARDS.md`](docs/14_AI_REQUIREMENT_CARDS.md) · [`PROJECT_REPORT.md`](PROJECT_REPORT.md)

---

## 1. Tổng quan quyết định phạm vi hiện tại (20/28 + `WAA-06` vs. 8/28 `DEFERRED`)

Trong tài liệu phân tích SRS Giai đoạn 2 ban đầu, có tổng cộng **28 yêu cầu AI** thuộc 6 nhóm (`SRI`, `OKA`, `IDP`, `PAD`, `WAA`, `MAA`). Sau 2 mốc triển khai chính:
1. **Mốc `D-45` (Đợt đầu):** Chốt triển khai **18/28** chức năng lõi và tạm hoãn **10/28** chức năng (`DEFERRED`).
2. **Đợt Overhaul & Redo (`D-50` + Redo `WAA-01..05`):**
   - Bổ sung **`WAA-06`** (Dynamic Bounded ReAct Investigation Agent) nhằm chứng minh năng lực Agent lập kế hoạch đa bước thật.
   - **Mở khóa và triển khai đầy đủ lại `WAA-03` (Phân luồng Khiếu nại) và `WAA-04` (Rà soát & Phân tích Đề nghị Thay đổi đơn)** bằng cách tận dụng an toàn các bảng/API sẵn có của Phase 1 (`communication_logs`, `service_orders`, `due-date`, `resource_bookings`) kết hợp lưu trạng thái phân tích tại AI DB — không phá vỡ bất biến CSDL Phase 1.

**Tổng kết trạng thái hiện tại:**
- **Đã triển khai:** **20/28 (~71%)** yêu cầu từ SRS gốc **+ `WAA-06`** = **21 năng lực AI** (đang ở trạng thái `Academic Prototype` theo `D-52`).
- **Còn tạm hoãn / lược bỏ (`DEFERRED`):** **8/28 (~29%)** yêu cầu thuộc 3 nhóm nguyên nhân không thể "giả lập cho có" trong khuôn khổ đồ án học thuật.

Nguyên tắc giữ vững theo [`AGENTS_STAGE2.md`](AGENTS_STAGE2.md):
- Chỉ xây dựng các chức năng có dữ liệu đầu vào rõ ràng, kiểm chứng được trung thực và mang lại giá trị nghiệp vụ thật.
- **Không triển khai ML dự báo chuỗi thời gian hoặc OCR ảnh chụp thực tế** khi chưa có dữ liệu vận hành nhiều tháng hay kho ảnh scan thật — tránh tạo ra "AI ảo" với độ chính xác không đáng tin cậy.

---

## 2. Chức năng đã được MỞ KHÓA từ `DEFERRED` sang `ĐANG TRIỂN KHAI`

| Mã | Tên chức năng | Lý do từng hoãn (`D-45`) | Cách mở khóa & triển khai an toàn trong đợt Redo |
|---|---|---|---|
| **`WAA-03`** | Agent tiếp nhận & phân luồng khiếu nại | Phase 1 chưa có bảng ticket `complaints` riêng | Lưu hồ sơ phân loại ở AI DB (`ai_complaint_cases`), đối chiếu sự thật trực tiếp với `service_orders`, `transport_trips`, `warehouse_lots`, `pod.pdf` từ Phase 1; soạn phản hồi nhã nhặn (không hứa tiền, không tự gửi ngoài) và ghi nháp vào `communication_logs` (`entry_source=AI_ASSISTED`) sau khi nhân viên / Manager bấm Phê duyệt A1. |
| **`WAA-04`** | Agent quét đơn rủi ro & phân tích đề nghị thay đổi | Phase 1 khóa đơn sau xác nhận, chưa có thực thể `OrderChangeRequest` tổng quát | Kết hợp **Quét chủ động 4A** (phát hiện 4 đơn rủi ro thật trong DB) + **Phân tích tác động 4B/4C/4D**: tính phụ phí **100% bằng rule VND** (`SAL-08` chờ Manager duyệt), gia hạn `due_date` (`PAY-04` chờ **Finance** duyệt cập nhật thẳng Phase 1 DB), và **chặn cứng `BR-15` / `BR-09`** kèm khuyến nghị hướng xử lý cho nhân viên. |

*(Lưu ý về hiển thị UI Demo: **`PAD-04`** và **`PAD-05`** đã triển khai đầy đủ và được gộp trực tiếp kết quả vào **WAA-04** & **WAA-05** thay vì hiển thị rời rạc; **`WAA-06`** giữ nguyên mã nguồn & báo cáo kiểm định `10/10 ACs PASS`, chỉ ẩn khỏi thanh điều hướng demo chính để tập trung luồng `WAA-01 → WAA-05`.)*

---

## 3. Bảng tổng hợp 8/28 chức năng còn lại ở trạng thái `DEFERRED`

| STT | Mã | Tên chức năng | Nhóm | Mức | Điểm sơ bộ (`docs/10`) | Tầng gốc | Nhóm nguyên nhân chính |
|---|---|---|---|---|---|---|---|
| 1 | `PAD-01` | Dự báo nguy cơ chuyến trễ | Anomaly | A0 | 27 / 35 | T3 | Thiếu dữ liệu lịch sử chuyến & GPS thực tế (`Q-18`) |
| 2 | `PAD-02` | Dự báo nhu cầu đội xe theo mùa | Anomaly | A0 | 23 / 35 | T4 | Thiếu chuỗi dữ liệu thời gian nhiều mùa (`Q-18`) |
| 3 | `PAD-03` | Dự báo khoản phải thu quá hạn (ML) | Anomaly | A0 | 25 / 35 | T3 | Thiếu lịch sử hành vi thanh toán nhiều tháng (`Q-18`) |
| 4 | `MAA-03` | Tóm tắt hiệu quả theo kỳ & nguyên nhân (causal KPI) | Analytics | A0 | 25 / 35 | T4 | Thiếu dữ liệu nhiều kỳ & rủi ro ảo giác nhân–quả (`Q-18`) |
| 5 | `MAA-04` | Phân cụm tìm nguyên nhân sự cố lặp lại (NLP clustering) | Analytics | A0 | 22 / 35 | T4 | Thiếu tập bản ghi sự cố thực tế đủ lớn (`Q-18`) |
| 6 | `IDP-01` | Phân loại & trích xuất chứng từ ảnh scan (OCR) | Documents | A1 | 25 / 35 | T3 | Thiếu bộ ảnh scan thực tế (viết tay/mờ/con dấu) (`Q-18`) |
| 7 | `IDP-03` | Đối chiếu chéo toàn bộ bộ chứng từ đa tài liệu | Documents | A1 | 22 / 35 | T4 | Phụ thuộc trực tiếp vào đầu ra OCR của `IDP-01` |
| 8 | `OKA-03` | So sánh phiên bản (`diff`) & phân tích tác động chính sách | Knowledge | A0 | 21 / 35 | T4 | Tần suất thay đổi chính sách thấp, ít chu kỳ phiên bản |

---

## 4. Phân tích chi tiết từng nhóm chức năng `DEFERRED`

### Nhóm A — Dự báo ML & Phân tích nhân quả thiếu dữ liệu lịch sử thực tế (`Q-18`)
*(Gồm 5 chức năng: `PAD-01`, `PAD-02`, `PAD-03`, `MAA-03`, `MAA-04`)*

1. **`PAD-01` — Dự báo nguy cơ chuyến trễ (A0 · 27/35 · T3)**
   - **Lý do hoãn:** Mô hình dự báo trễ chuyến cần dữ liệu hàng nghìn chuyến đi thực tế kèm ngữ cảnh tuyến đường, thời tiết, kẹt xe và tọa độ GPS. Phase 1 không có GPS và chưa có chuỗi dữ liệu lịch sử vận hành dài hạn.
   - **Rủi ro nếu cố làm:** Huấn luyện trên dữ liệu tổng hợp sẽ tạo độ chính xác "ảo", không có giá trị triển khai thực tế.
   - **Giải pháp thay thế đang hoạt động:** Hệ thống phát hiện rủi ro dựa trên quy tắc tất định (`is_operational_overdue`, lịch xe quay đầu `< 60 phút` trong `PAD-05` / `WAA-04` / `WAA-05`, và trạng thái sự cố mở).

2. **`PAD-02` — Dự báo nhu cầu xe theo mùa (A0 · 23/35 · T4)**
   - **Lý do hoãn:** Đòi hỏi dữ liệu chuỗi thời gian (time-series) qua nhiều tháng/quý thực tế mới có thể backtest độ sai lệch (MAPE/MAE) khách quan.

3. **`PAD-03` — Dự báo khoản phải thu quá hạn bằng ML (A0 · 25/35 · T3)**
   - **Lý do hoãn:** Cần lịch sử hành vi thanh toán của từng khách hàng qua nhiều kỳ đối soát.
   - **Giải pháp thay thế đang hoạt động:** Cảnh báo xác định theo `is_overdue` từ view `v_order_balance`, đơn `COMPLETED` còn nợ quá hạn trong **`MAA-02`**, **`WAA-04`** và **`WAA-05`**.

4. **`MAA-03` — Tóm tắt hiệu quả theo kỳ & phân tích nguyên nhân (A0 · 25/35 · T4)**
   - **Lý do hoãn:** Thiếu dữ liệu nhiều kỳ so sánh và có rủi ro **ảo giác nhân–quả (causal hallucination)** rất cao khi LLM tự suy diễn nguyên nhân tăng/giảm doanh thu mà không có bằng chứng thống kê.

5. **`MAA-04` — Phân cụm tìm nguyên nhân sự cố lặp lại (A0 · 22/35 · T4)**
   - **Lý do hoãn:** Thuật toán gom cụm (clustering) cần tập mẫu sự cố thực tế lớn và đa dạng để cho ra cụm vấn đề có ý nghĩa vận hành.

---

### Nhóm B — OCR ảnh chụp chứng từ & Đối chiếu đa tài liệu (`Q-18`)
*(Gồm 2 chức năng: `IDP-01`, `IDP-03`)*

6. **`IDP-01` — Phân loại & trích xuất chứng từ scan (A1 · 25/35 · T3)**
   - **Lý do hoãn:** Ảnh biên bản giao nhận (POD), hóa đơn, phiếu kho ngoài thực tế thường có chữ viết tay, chụp nghiêng, ánh sáng yếu và con dấu đè lên số tiền. Sai 1 chữ số VNĐ sẽ làm sai lệch công nợ trực tiếp.
   - **Giải pháp thay thế đang hoạt động:** **`IDP-02`** kiểm tra sự đầy đủ & nhất quán chứng từ (đọc PDF văn bản bằng `pypdf`, bắt quá tải, lệch > 25%, thiếu POD, odo giật lùi) và **`IDP-04`** tóm tắt văn bản sự cố kèm Anti-Liability Guard.

7. **`IDP-03` — Đối chiếu chéo toàn bộ bộ chứng từ (A1 · 22/35 · T4)**
   - **Lý do hoãn:** Phụ thuộc trực tiếp vào đầu ra trích xuất OCR nhiều loại chứng từ của `IDP-01`.

---

### Nhóm C — Quản trị tri thức tần suất sử dụng thấp
*(Gồm 1 chức năng: `OKA-03`)*

8. **`OKA-03` — So sánh phiên bản (`diff`) & phân tích tác động chính sách (A0 · 21/35 · T4)**
   - **Lý do hoãn:** Tần suất ban hành phiên bản chính sách mới rất thấp trong doanh nghiệp vừa và nhỏ; chưa có kho lịch sử nhiều chu kỳ phiên bản để đánh giá tác động.
   - **Giải pháp thay thế đang hoạt động:** Bộ giải xung đột phiên bản (`ACTIVE` vs `SUPERSEDED` trong `ai_enhancement/rag/versioning.py`) cùng cơ chế `IndexBundle` SHA-256 & **hot-rollback `< 1s`** đã bảo vệ toàn bộ truy vấn `OKA-01` và `OKA-02` không bao giờ trích dẫn nhầm bản cũ (`POL-TRN-001 v1.0`).

---

## 5. Điều kiện mở khóa ở các giai đoạn tiếp theo

| Nhóm còn `DEFERRED` | Điều kiện tiên quyết để chuyển sang `APPROVED` |
|---|---|
| `PAD-01`, `PAD-02`, `PAD-03`, `MAA-03`, `MAA-04` | Hệ thống đi vào vận hành thực tế tối thiểu **3–6 tháng** tích lũy dữ liệu lịch sử chuẩn hóa (và GPS/telemetry cho `PAD-01`), thiết lập đánh giá tách theo thời gian (*time-based backtest*) và cập nhật `privacy_notice_version v2.0` (`Q-20`). |
| `IDP-01`, `IDP-03` | Thu thập bộ ảnh scan/chụp chứng từ logistics thực tế đã gán nhãn; đánh giá mô hình Vision/OCR chuyên dụng trên tập holdout ảnh thật với ngưỡng sai số chữ số tiền VNĐ = 0%. |
| `OKA-03` | Doanh nghiệp phát hành nhiều chu kỳ cập nhật bộ `Business_Documents` và có nhu cầu tự động đối chiếu tác động quy trình định kỳ. |

---

## 6. Tài liệu tham chiếu
- [`PROJECT_REPORT.md`](PROJECT_REPORT.md) — Báo cáo tổng kết Stage 2 (21 năng lực AI + đo chọn Gemini + kiểm định).
- [`demo/DEMO_SCRIPT.md`](demo/DEMO_SCRIPT.md) & [`demo/DEMO_SCENARIOS_AI.xlsx`](demo/DEMO_SCENARIOS_AI.xlsx) — Kịch bản demo 100% Web UI (`SC-01 → SC-14`).
- [`docs/06_DECISIONS.md`](docs/06_DECISIONS.md) — Nhật ký quyết định `D-40`, `D-45`, `D-50`, `D-52`, `D-55`, `Q-18`, `Q-20`.
- [`docs/10_STAGE2_AI_ANALYSIS.md`](docs/10_STAGE2_AI_ANALYSIS.md) & [`docs/14_AI_REQUIREMENT_CARDS.md`](docs/14_AI_REQUIREMENT_CARDS.md).
