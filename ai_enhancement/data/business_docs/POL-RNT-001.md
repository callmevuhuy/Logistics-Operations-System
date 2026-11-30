---
doc_id: POL-RNT-001
title: Chính sách Dịch vụ Cho thuê Xe tải không Tài xế
version: "1.0"
status: ACTIVE
effective_date: "2026-01-15"
access_level: staff
module: rental
usable_as_evidence: true
---

## 4.1 Giữ lịch và đổi xe trước bàn giao (RNT-01, RNT-02)
Điều phối (`DSP`) giữ xe phù hợp loại xe và tải trọng trên bảng lịch dùng chung `resource_bookings` (`HELD`). Trước khi bàn giao (`HANDED_OVER`), có thể đổi xe hoặc hủy giữ chỗ (`RESERVED -> UNASSIGNED`). Không giữ xe cho tài xế trong dịch vụ thuê không tài xế.

## 4.2 Biên bản giao xe và nhận lại xe bắt buộc (RNT-03, RNT-04)
Khi giao xe (`HANDED_OVER`) và trả xe (`RETURNED`), bắt buộc lập biên bản hiện trạng (`HandoverReport`) kèm tối thiểu 01 ảnh/PDF chứng từ tình trạng xe, mức nhiên liệu, phụ tùng và chỉ số công-tơ-mét (`odometer_km ≥ 0`). Không lưu bản sao giấy tờ tùy thân cá nhân trong hệ thống (`A-06`). Chỉ số công-tơ-mét lúc trả xe bắt buộc lớn hơn hoặc bằng lúc giao xe.

## 4.3 Hoàn tất hợp đồng thuê và cảnh báo quá hạn (BR-06, RNT-05)
Đơn thuê xe chỉ chuyển `COMPLETED` khi có đủ cả 02 biên bản giao & trả xe, đã giải phóng xe thực tế và không còn phụ phí `PENDING`. Hoàn tất thuê xe độc lập với trạng thái thanh toán (`COMPLETED` khi chưa thu đủ tiền vẫn hợp lệ). Mọi sửa đổi bổ sung sau bàn giao dùng phụ lục ghi chú `HandoverReportNote` (append-only).
