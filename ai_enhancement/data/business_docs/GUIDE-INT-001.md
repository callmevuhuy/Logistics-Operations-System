---
doc_id: GUIDE-INT-001
title: Sổ tay Phê duyệt Ngoại lệ & Kiểm toán Nội bộ (Dành riêng MGR/ADM)
version: "1.0"
status: ACTIVE
effective_date: "2026-02-01"
access_level: mgr_admin
module: admin
usable_as_evidence: true
---

## MGR-1 Kiểm soát ngoại lệ phê duyệt và xung đột lợi ích
Quản lý (`MGR`) chịu trách nhiệm phê duyệt 3 nhóm quyết định nhạy cảm: duyệt/từ chối phụ phí (`SAL-08`), phê duyệt yêu cầu hủy đơn (`SAL-09`), và phê duyệt điều chỉnh tồn kho (`WHS-05`). `MGR` không tự động kế thừa quyền thao tác tác nghiệp của `SAL`/`DSP`/`WHS`/`FIN` để bảo đảm tách biệt trách nhiệm (`D-06`).

## MGR-2 Phân tách nhật ký kiểm toán (`MGR` vs `ADM`)
Theo quyết định `D-06`, Quản lý (`MGR`) xem được toàn bộ nhật ký kiểm toán nghiệp vụ và tài chính, trong khi Quản trị hệ thống (`ADM`) chỉ xem nhật ký cấu hình (`user`, `role`, `service_credential`, `feature_flag`, `catalog_*`, `cms_*`) nhằm tránh lộ dữ liệu giá cả hoặc khách hàng cho tài khoản quản trị kỹ thuật. Mọi thao tác qua AI đều ghi kèm `actor_type = SERVICE`, `on_behalf_of_user_id` và `ai_run_id`.
