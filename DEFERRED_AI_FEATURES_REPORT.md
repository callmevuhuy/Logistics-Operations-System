# BÁO CÁO TỔNG HỢP CÁC CHỨC NĂNG AI BỊ HOÃN / LƯỢC BỎ (STAGE 2 — `DEFERRED`)

> **Dự án:** Hệ thống Quản lý Vận hành Logistics & Tăng cường Trí tuệ Nhân tạo (`Logistics Operations System`)  
> **Quyết định tham chiếu:** [`D-40`](docs/06_DECISIONS.md), [`D-45`](docs/06_DECISIONS.md), [`Q-18`](docs/06_DECISIONS.md)  
> **Nguồn đối chiếu:** [`docs/10_STAGE2_AI_ANALYSIS.md`](docs/10_STAGE2_AI_ANALYSIS.md) · [`docs/14_AI_REQUIREMENT_CARDS.md`](docs/14_AI_REQUIREMENT_CARDS.md)

---

## 1. Tổng quan quyết định phạm vi (`D-45`)

Trong tài liệu phân tích Stage 2, có tổng cộng **28 yêu cầu AI** thuộc 6 nhóm (`SRI`, `OKA`, `IDP`, `PAD`, `WAA`, `MAA`). Theo quyết định [`D-45`](docs/06_DECISIONS.md), dự án chốt triển khai **18/28 chức năng (~64%)** ở trạng thái `APPROVED` và chủ động xếp **10/28 chức năng (~36%)** vào trạng thái **`DEFERRED`** (tạm hoãn / lược bỏ khỏi phạm vi thực thi Stage 2 hiện tại).

Nguyên tắc cốt lõi theo [`AGENTS_STAGE2.md`](AGENTS_STAGE2.md):
- Chỉ xây dựng các chức năng có đủ dữ liệu đầu vào rõ ràng, đo lường được một cách trung thực và mang lại giá trị thực tế cao.
- Không triển khai các bài toán ML dự báo/nhân quả hoặc OCR phức tạp khi chưa có dữ liệu lịch sử thực tế hay tập ảnh scan thật — tránh tình trạng "AI ảo" hoặc đánh giá sai lệch trên dữ liệu giả lập.
- Không xây agent thao tác trên những thực thể/quy trình chưa tồn tại ở Phase 1.

---

## 2. Bảng tổng hợp nhanh 10 chức năng `DEFERRED`

| STT | Mã | Tên chức năng | Nhóm | Mức | Điểm sơ bộ (`docs/10`) | Tầng gốc | Nhóm nguyên nhân chính |
|---|---|---|---|---|---|---|---|
| 1 | `PAD-01` | Dự báo nguy cơ chuyến trễ | Anomaly | A0 | 27 / 35 | T3 | Thiếu dữ liệu lịch sử thực tế (`Q-18`) |
| 2 | `PAD-02` | Dự báo nhu cầu xe | Anomaly | A0 | 23 / 35 | T4 | Thiếu dữ liệu chuỗi thời gian nhiều mùa (`Q-18`) |
| 3 | `PAD-03` | Dự báo khoản phải thu quá hạn | Anomaly | A0 | 25 / 35 | T3 | Thiếu lịch sử thanh toán nhiều tháng (`Q-18`) |
| 4 | `MAA-03` | Tóm tắt hiệu quả và nguyên nhân (causal KPI) | Analytics | A0 | 25 / 35 | T4 | Thiếu dữ liệu nhiều kỳ & rủi ro suy diễn sai (`Q-18`) |
| 5 | `MAA-04` | Tìm nguyên nhân sự cố lặp lại (NLP clustering) | Analytics | A0 | 22 / 35 | T4 | Thiếu tập dữ liệu sự cố thực tế đủ lớn (`Q-18`) |
| 6 | `IDP-01` | Phân loại và trích xuất chứng từ scan (OCR) | Documents | A1 | 25 / 35 | T3 | Thiếu bộ ảnh scan chữ viết tay/nghiêng mờ (`Q-18`) |
| 7 | `IDP-03` | Đối chiếu chéo toàn bộ bộ chứng từ | Documents | A1 | 22 / 35 | T4 | Phụ thuộc trực tiếp vào `IDP-01` |
| 8 | `WAA-03` | Agent phân luồng khiếu nại | Agent | A1 | 20 / 35 | T4 | Phase 1 chưa có thực thể Khiếu nại (`D-40`) |
| 9 | `WAA-04` | Agent phân tích đề nghị thay đổi đơn | Agent | A1 | 25 / 35 | T3 | Phase 1 chưa có thực thể Yêu cầu thay đổi (`D-40`) |
| 10 | `OKA-03` | So sánh phiên bản & phân tích ảnh hưởng chính sách | Knowledge | A0 | 21 / 35 | T4 | Tần suất dùng thấp, thiếu kho nhiều phiên bản |

---

## 3. Phân tích chi tiết từng nhóm chức năng bị hoãn

### Nhóm A — Các bài toán Dự báo ML & Phân tích nhân quả thiếu dữ liệu lịch sử thực tế (`Q-18`)
*(Gồm 5 chức năng: `PAD-01`, `PAD-02`, `PAD-03`, `MAA-03`, `MAA-04`)*

1. **`PAD-01` — Dự báo nguy cơ chuyến trễ (A0 · 27/35 · T3)**
   - **Lý do hoãn:** Mô hình dự báo trễ chuyến cần dữ liệu lịch sử chuyến đi thực tế đủ dài, kèm các tín hiệu bối cảnh như GPS, điều kiện giao thông/thời tiết. Phase 1 không có GPS và chưa có dữ liệu vận hành lịch sử thật (`Q-18`).
   - **Rủi ro nếu cố làm:** Huấn luyện và nghiệm thu mô hình dự báo trên dữ liệu tổng hợp không phản ánh phân phối thực tế, vi phạm quy tắc quản trị dữ liệu của [`docs/11_STAGE2_AI_ROADMAP.md`](docs/11_STAGE2_AI_ROADMAP.md).
   - **Phương án thay thế hiện có:** Theo dõi trực tiếp cờ quá hạn vận hành `is_operational_overdue`, lịch xe sát giờ (`PAD-05`), và trạng thái sự cố `OPEN` trong Phase 1.

2. **`PAD-02` — Dự báo nhu cầu xe theo mùa (A0 · 23/35 · T4)**
   - **Lý do hoãn:** Yêu cầu chuỗi dữ liệu thời gian (time-series) qua nhiều chu kỳ/mùa vụ thực tế mới có thể kiểm chứng hồi cứu (backtest) độ chính xác.
   - **Rủi ro nếu cố làm:** Độ tin cậy thống kê bằng 0 trên tập UAT ngắn hạn; không thể nghiệm thu khách quan.

3. **`PAD-03` — Dự báo khoản phải thu quá hạn bằng ML (A0 · 25/35 · T3)**
   - **Lý do hoãn:** Cần lịch sử thu tiền và hành vi trả nợ của khách hàng qua nhiều tháng.
   - **Phương án thay thế hiện có:** Đã được thay thế an toàn bằng cảnh báo theo quy tắc xác định (`is_overdue` từ `v_order_balance`, đơn `COMPLETED` còn nợ quá hạn) trong **`MAA-02`**, **`PAD-05`** và **`WAA-05`**.

4. **`MAA-03` — Tóm tắt hiệu quả theo kỳ & phân tích nguyên nhân (A0 · 25/35 · T4)**
   - **Lý do hoãn:** Thiếu dữ liệu so sánh qua nhiều kỳ báo cáo thực tế.
   - **Rủi ro nếu cố làm:** Rủi ro **ảo giác nhân–quả (causal hallucination)** rất cao — LLM dễ tự suy diễn nguyên nhân tăng/giảm doanh thu hoặc trễ đơn không có căn cứ định lượng.

5. **`MAA-04` — Phân cụm tìm nguyên nhân sự cố lặp lại (A0 · 22/35 · T4)**
   - **Lý do hoãn:** Thuật toán gom cụm NLP cần tập bản ghi sự cố/khiếu nại thực tế đủ lớn và đa dạng để hình thành các cụm vấn đề có ý nghĩa vận hành.

---

### Nhóm B — Các bài toán OCR & Đối chiếu bộ chứng từ đa tài liệu (`Q-18`)
*(Gồm 2 chức năng: `IDP-01`, `IDP-03`)*

6. **`IDP-01` — Phân loại và trích xuất chứng từ scan (A1 · 25/35 · T3)**
   - **Lý do hoãn:** Việc xử lý ảnh scan hóa đơn, vận đơn, biên bản giao nhận ngoài thực tế (chữ viết tay, ảnh chụp nghiêng, mờ, đóng dấu đè) đòi hỏi bộ ảnh mẫu thực tế đa dạng và pipeline OCR chuyên sâu.
   - **Phương án thay thế hiện có:** Dự án giữ lại **`IDP-02`** (kiểm tra tính đầy đủ & nhất quán số liệu chứng từ qua API + đọc PDF văn bản bằng `pypdf`) và **`IDP-04`** (tóm tắt văn bản sự cố/chứng từ kèm quy tắc chống nhận lỗi pháp lý).

7. **`IDP-03` — Đối chiếu chéo toàn bộ bộ chứng từ (A1 · 22/35 · T4)**
   - **Lý do hoãn:** Phụ thuộc trực tiếp vào đầu ra trích xuất đa tài liệu của `IDP-01`. Khi `IDP-01` chưa triển khai trên ảnh scan thực tế thì `IDP-03` chưa đủ điều kiện đầu vào.

---

### Nhóm C — Các Agent phụ thuộc thực thể chưa có ở Phase 1 (`D-40`)
*(Gồm 2 chức năng: `WAA-03`, `WAA-04`)*

8. **`WAA-03` — Agent phân luồng khiếu nại (A1 · 20/35 · T4)**
   - **Lý do hoãn:** Theo quyết định [`D-40`](docs/06_DECISIONS.md), Phase 1 chưa định nghĩa thực thể `Complaint` và quy trình xử lý khiếu nại chuẩn trong SRS.
   - **Ghi chú tích hợp:** Trong `SRI-03` (phân loại tiếp nhận), hệ thống vẫn giữ nhãn `COMPLAINT` ở mức **chỉ gắn nhãn tham khảo (`label-only`)** để hỗ trợ nhân viên nhận biết, không kích hoạt workflow tự động.

9. **`WAA-04` — Agent phân tích đề nghị thay đổi đơn (A1 · 25/35 · T3)**
   - **Lý do hoãn:** Phase 1 chưa có thực thể `OrderChangeRequest` (các thay đổi sau khi có đơn hiện xử lý qua phụ phí `SAL-08`, hủy đơn `SAL-09`, hoặc gia hạn chuyến/thuê xe). Tương tự `WAA-03`, `SRI-03` vẫn hỗ trợ nhãn tham khảo `CHANGE_REQUEST` theo `D-40`.

---

### Nhóm D — Chức năng quản trị tri thức tần suất sử dụng thấp
*(Gồm 1 chức năng: `OKA-03`)*

10. **`OKA-03` — So sánh phiên bản (`diff`) & phân tích ảnh hưởng chính sách (A0 · 21/35 · T4)**
    - **Lý do hoãn:** Tần suất thay đổi chính sách/SOP rất thấp, đồng thời hệ thống chưa có kho lưu trữ lịch sử nhiều phiên bản tài liệu nghiệp vụ thực tế (`Q-01`, `Q-15`).
    - **Phương án thay thế hiện có:** Module RAG hiện tại đã có sẵn bộ giải xung đột phiên bản (`ACTIVE` vs `SUPERSEDED` trong `ai_enhancement/rag/versioning.py`) phục vụ **`OKA-01`** và **`OKA-02`** để đảm bảo không bao giờ tư vấn nhầm tài liệu hết hiệu lực.

---

## 4. Điều kiện mở khóa nếu triển khai ở các giai đoạn sau

| Nhóm bị hoãn | Điều kiện tiên quyết để đưa từ `DEFERRED` sang `APPROVED` |
|---|---|
| `PAD-01`, `PAD-02`, `PAD-03`, `MAA-03`, `MAA-04` | Vận hành thực tế tích lũy tối thiểu 3–6 tháng dữ liệu lịch sử chuẩn hóa (và GPS/telemetry nếu cần `PAD-01`), có tập backtest theo thời gian (time-based split) và xác nhận `privacy_notice_version v2.0` (`Q-20`). |
| `IDP-01`, `IDP-03` | Thu thập bộ ảnh scan/chụp chứng từ logistics thực tế có gán nhãn từ Process Owner & Data Steward; chọn engine OCR phù hợp và đo F1 trên tập holdout ảnh thật. |
| `WAA-03`, `WAA-04` | Bổ sung đặc tả SRS và triển khai thực thể `complaints` / `order_change_requests` cùng API tương ứng ở **Phase 1.2**. |
| `OKA-03` | Doanh nghiệp phát hành nhiều chu kỳ cập nhật `Business_Documents` và có nhu cầu rà soát tác động thay đổi chính sách định kỳ. |

---

## 5. Tài liệu tham chiếu
- [`docs/06_DECISIONS.md`](docs/06_DECISIONS.md) — Nhật ký quyết định `D-40`, `D-45`, `Q-18`, `Q-20`.
- [`docs/10_STAGE2_AI_ANALYSIS.md`](docs/10_STAGE2_AI_ANALYSIS.md) — Bảng chấm điểm chi tiết 28 yêu cầu AI theo 7 tiêu chí.
- [`docs/14_AI_REQUIREMENT_CARDS.md`](docs/14_AI_REQUIREMENT_CARDS.md) — Trạng thái registry chính thức của toàn bộ 28 yêu cầu (`18 PILOT` / `10 DEFERRED`).
- [`PROJECT_REPORT.md`](PROJECT_REPORT.md) — Báo cáo tổng kết toàn dự án (Phase 1 + Stage 2).
