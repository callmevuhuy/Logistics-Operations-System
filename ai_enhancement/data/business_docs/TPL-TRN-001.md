---
doc_id: TPL-TRN-001
title: Biểu mẫu & Hướng dẫn Xử lý Sự cố Vận tải (SLA Nội bộ)
version: "1.0"
status: ACTIVE
effective_date: "2026-01-15"
access_level: staff
module: transport
usable_as_evidence: true
---

## TPL-1 Quy trình mở và xử lý sự cố chuyến hàng (TRN-05)
Khi phát sinh sự cố trên đường (`WEATHER_DELAY`, `VEHICLE_BREAKDOWN`, `ACCIDENT`, `FAILED_DELIVERY`, `CARGO_DAMAGE`, `ROUTE_BLOCK`), điều phối (`DSP`) ghi nhận ngay bản ghi `Incident` ở trạng thái `OPEN` gồm: loại sự cố, thời điểm phát sinh thực tế (`occurred_at`), người xử lý (`handler_name`), dự kiến khắc phục và chứng từ hiện trường (nếu có). Chuyến vẫn giữ trạng thái hiện hành (không nhảy cóc sang `COMPLETED`/`DELIVERED`).

## TPL-2 Mẫu thông báo khách hàng khi phát sinh sự cố / trễ lịch
Kính gửi Quý khách [Tên đơn vị/Liên hệ], chúng tôi xin thông báo chuyến hàng thuộc đơn `[ORDER_CODE]` hiện đang ghi nhận tình huống phát sinh tại thời điểm `[OCCURRED_AT]`. Đội điều phối đang phối hợp xử lý theo phương án dự phòng và dự kiến cập nhật mốc tiếp theo vào `[EXPECTED_RESOLUTION_AT]`.
**Nguyên tắc bắt buộc về trách nhiệm:** Mọi thông báo nháp chỉ nêu sự kiện khách quan đã được xác minh trên hệ thống; tuyệt đối **không tự ý thừa nhận lỗi pháp lý, cam kết mức bồi thường tài chính hay miễn giảm cước** khi chưa có phê duyệt chính thức bằng văn bản của Quản lý (`MGR`).

## TPL-3 Đóng sự cố và đề xuất gia hạn/phụ phí (nếu có)
Sau khi xử lý xong, `DSP` cập nhật `resolution_note` để đóng sự cố sang `RESOLVED`. Nếu kéo dài thời gian làm ảnh hưởng lịch xe kế tiếp, sử dụng chức năng gia hạn chuyến (`/extend`) để kiểm tra xung đột `resource_bookings`. Nếu phát sinh chi phí cầu đường/lưu ca cần thu thêm, chuyển `SAL` đề xuất phụ phí kèm chứng từ (`POL-FIN-001 §5.3`).
