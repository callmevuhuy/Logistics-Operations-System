---
doc_id: SOP-WHS-001
title: Quy trình Nghiệp vụ Kho Trung chuyển & Sổ cái Tồn kho
version: "1.1"
status: ACTIVE
effective_date: "2026-02-01"
access_level: staff
module: warehouse
usable_as_evidence: true
---

## 3.1 Nguyên tắc sổ cái bất biến và đơn vị tính (BR-10, BR-11)
Mỗi dòng hàng trong lô (`lot_lines`) gắn cố định với 01 đơn vị tính (kiện, thùng, pallet...) và số lượng nguyên dương; nghiêm cấm cộng gộp hoặc quy đổi giữa các đơn vị khác nhau. Trọng lượng (kg) được lưu tách biệt khi cần điều xe vận tải. Tồn kho thực tế (`on_hand`) được tính duy nhất bởi sổ cái phiếu đã ghi sổ (`POSTED`): `tồn kho = Σ Nhập POSTED − Σ Xuất POSTED` (cộng/trừ điều chỉnh `POSTED`). Phiếu `DRAFT` không làm thay đổi tồn kho; phiếu `POSTED` bất biến tuyệt đối.

## 3.2 Xuất kho liên kết vận tải và chống âm kho (WHS-03)
Khi xác nhận (`POST`) phiếu xuất kho (`OUTBOUND`), hệ thống khóa dòng (`FOR UPDATE`) để ngăn xuất trùng và từ chối mọi giao dịch làm `on_hand < 0`. Nếu xuất kho gắn với đơn hàng vận tải (`transport_order_id`), hệ thống kiểm tra đơn vận tải hợp lệ và ghi nhận sự kiện đồng bộ cho bộ phận điều phối (`DSP`).

## 3.3 Phiếu điều chỉnh tồn kho và phê duyệt Quản lý (BR-12, WHS-05)
Mọi sai sót trên phiếu `POSTED` chỉ được sửa bằng phiếu điều chỉnh liên kết chứng từ nguồn, nêu rõ lý do và chờ `MGR` phê duyệt (`APPROVED`). Điều chỉnh giảm phiếu nhập không được làm tồn kho âm và tổng điều chỉnh lũy kế không được vượt quá số lượng chứng từ gốc.

## 3.4 Đóng lô hàng trung chuyển (WHS-06)
Lô hàng không tự động đóng khi tồn kho về 0. Thủ kho (`WHS`) chỉ được đóng lô (`COMPLETED`) khi: mọi dòng hàng có `on_hand = 0`, không còn phiếu `DRAFT`, không còn yêu cầu điều chỉnh hay phụ phí `PENDING`, và xác nhận không còn lịch nhập bổ sung (`closed_no_more_receipts = true`).
