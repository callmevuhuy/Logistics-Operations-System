---
doc_id: POL-TRN-001
title: Chính sách Vận tải Hàng hóa & Điều phối Phương tiện
version: "2.0"
status: ACTIVE
effective_date: "2026-01-01"
access_level: staff
module: transport
usable_as_evidence: true
---

## 2.1 Nguyên tắc kiểm tra xe và tài xế trước điều phối
Mọi chuyến vận tải (`TRANSPORT`) chỉ được phép gán xe có trạng thái `ACTIVE`, tải trọng thiết kế (`capacity_kg`) lớn hơn hoặc bằng trọng lượng dự kiến (`planned_weight_kg`), và tài xế có trạng thái `ACTIVE`. Lịch giữ xe dùng chung giữa dịch vụ vận tải (`TRANSPORT`) và cho thuê xe không tài xế (`RENTAL`) theo khoảng nửa mở `[start_at, end_at)` (`BR-07`, `BR-08`).

## 2.2 Quy tắc xe đang sử dụng thực tế (BR-09)
Ngay cả khi thời gian kết thúc dự kiến của chuyến trước hoặc hợp đồng thuê trước đã trôi qua, nếu phương tiện chưa thực sự kết thúc chuyến hoặc chưa hoàn tất trả xe (`actual_released_at`), hệ thống nghiêm cấm bắt đầu chuyến kế tiếp hoặc bàn giao xe (`IN_USE` lock). Khi điều phối viên đề xuất gia hạn (`proposed_end_at`) gây xung đột lịch kế tiếp, hệ thống cảnh báo danh sách lịch trùng để điều phối viên xử lý thủ công, tuyệt đối không tự động ghi đè.

## 2.3 Xử lý cân nặng thực tế và chứng từ giao hàng (TRN-03, TRN-04)
Tại mốc nhận hàng (`PICKED_UP`), nếu `actual_weight_kg` vượt quá `capacity_kg` của xe đang gán, hệ thống từ chối chuyển trạng thái và giữ nguyên chuyến ở `ASSIGNED` để điều phối đổi xe phù hợp. Khi ghi nhận mốc giao hàng (`DELIVERED`), bắt buộc có thời điểm giao, tên người nhận, kết quả giao và tối thiểu 01 chứng từ đính kèm hợp lệ (PDF/JPG/PNG ≤ 5 MB). Trường hợp giao thất bại phải mở sự cố (`Incident`) và giữ chuyến ở `IN_TRANSIT`.

## 2.4 Hủy đơn vận tải trước thực thi (BR-15)
Đơn hàng vận tải chỉ được hủy khi chuyến chưa qua mốc `PICKED_UP`, chưa có thanh toán hiệu lực và không có phụ phí `PENDING` hoặc `APPROVED`. Việc hủy đơn giải phóng toàn bộ lịch `resource_bookings` đang giữ (`HELD`) trong cùng giao dịch.
