---
doc_id: POL-FIN-001
title: Chính sách Công nợ, Phụ phí & Thanh toán Thủ công
version: "1.0"
status: ACTIVE
effective_date: "2026-01-15"
access_level: staff
module: finance
usable_as_evidence: true
---

## 5.1 Công thức phải thu và nguyên tắc chống thu vượt (BR-13, BR-14)
Đối với đơn hàng chưa hủy:
`Phải thu (receivable) = Giá báo giá + Tổng phụ phí ĐÃ DUYỆT (APPROVED)`
`Đã thu ròng (collected_total) = Tổng phiếu thu POSTED − Tổng phiếu đảo (reversal)`
`Còn phải thu (outstanding) = Phải thu − Đã thu ròng`
Phụ phí ở trạng thái `PENDING` hoặc `REJECTED` không cộng vào công nợ phải thu. Hệ thống cưỡng chế ở mức CSDL không cho phép thu vượt tổng phải thu (`collected_total <= quoted_amount + approved_surcharge_total`). Nếu đơn hàng bị hủy hợp lệ (`CANCELLED`), phải thu hiệu lực về `0` và trạng thái thanh toán chuyển thành `NOT_APPLICABLE`.

## 5.2 Đảo bút toán và quá hạn công nợ (PAY-03, PAY-04)
Phiếu thu đã ghi sổ (`POSTED`) là bất biến. Nhân viên tài chính (`FIN`) chỉ được sửa sai bằng cách tạo phiếu đảo (`REVERSED`) toàn bộ số tiền của phiếu thu đó với lý do bắt buộc; mỗi phiếu thu chỉ được đảo tối đa 01 lần. Cờ quá hạn (`is_overdue`) bật khi `ngày hiện tại (Asia/Ho_Chi_Minh) > due_date` VÀ `outstanding > 0` (đúng ngày đến hạn chưa tính là quá hạn).

## 5.3 Đề xuất và phê duyệt phụ phí (SAL-08)
Nhân viên (`SAL`/`DSP`/`WHS`) chỉ được đề xuất phụ phí khi đơn chưa `COMPLETED`/`CANCELLED`, bắt buộc đính kèm chứng từ giải trình. Chỉ Quản lý (`MGR`) có quyền duyệt (`APPROVED`) hoặc từ chối (`REJECTED`). Không được đóng hoặc hủy đơn khi vẫn còn phụ phí `PENDING`.
