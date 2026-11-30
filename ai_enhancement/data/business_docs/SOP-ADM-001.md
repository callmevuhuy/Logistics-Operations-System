---
doc_id: SOP-ADM-001
title: Quy trình Tiếp nhận Yêu cầu, Báo giá & Đơn hàng Dịch vụ
version: "1.1"
status: ACTIVE
effective_date: "2026-02-01"
access_level: staff
module: commercial
usable_as_evidence: true
---

## 1.1 Quy định tiếp nhận thông tin (PUB-02, SAL-02, D-17, D-41, D-42)
Mỗi yêu cầu chỉ phục vụ đúng 01 loại dịch vụ (`TRANSPORT`, `RENTAL`, hoặc `WAREHOUSE`); muốn đổi loại dịch vụ sau khi đã báo giá phải đóng yêu cầu cũ (`CLOSED_LOST`) và tạo yêu cầu mới liên kết (`BR-02`). Yêu cầu từ website công khai (`WEBSITE`) bắt buộc đủ 100% trường dịch vụ (với `WAREHOUSE` bắt buộc `expected_inbound_at`, `expected_outbound_at` là tùy chọn theo `D-41`). Yêu cầu nội bộ (`INTERNAL`) có thể lưu tạm khi thiếu chi tiết dịch vụ, nhưng bắt buộc đủ thông tin liên hệ cơ bản (tên khách/đơn vị, người liên hệ, số điện thoại theo `D-42`) và ghi nhận danh sách trường thiếu vào `intake_missing_fields`. Không được gửi báo giá (`SENT`) khi `fn_request_missing_fields` chưa rỗng.

## 1.2 Quy tắc báo giá VNĐ và hiệu lực (BR-03, BR-04)
Tiền tệ duy nhất là VNĐ số nguyên dương (không dùng số thực, không tách thuế GTGT ngoài giá). Mỗi dòng báo giá có số lượng > 0, đơn giá ≥ 0, và ít nhất một dòng có thành tiền > 0. Mỗi yêu cầu chỉ có tối đa 01 báo giá đang hiệu lực (`SENT`); phát hành báo giá mới tự động chuyển bản cũ thành `SUPERSEDED`. Thời hạn báo giá (`valid_until`) kết thúc lúc `23:59:59` ngày hiệu lực theo giờ địa phương `Asia/Ho_Chi_Minh`.

## 1.3 Chấp nhận báo giá và tạo đơn hàng (BR-05)
Tối đa 01 đơn hàng (`ServiceOrder`) được tạo từ 01 yêu cầu khi khách chấp nhận báo giá `SENT` còn hiệu lực, kèm chứng từ xác nhận (email/Zalo/PDF/ảnh). Thao tác chấp nhận báo giá và khởi tạo đơn + bản ghi tác nghiệp (chuyến/thuê/lô) diễn ra trong cùng 01 giao dịch nguyên tử và hỗ trợ `Idempotency-Key` chống tạo trùng đơn.
