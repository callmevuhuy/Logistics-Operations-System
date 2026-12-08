# Stage 2 Hand-Written Holdout Evaluation (`backend=rule` · `D-52`)

- **Status wording (`D-52`):** Academic prototype evaluated on locked hand-written Vietnamese holdout sets (`Q-18`: no real production history yet).
- **Holdout SHA-256 lock intact:** `True` (6 files)
- **Requirements evaluated:** `7` | **Passed threshold:** `6/7`

| Requirement | n | Measured Baseline | AI Metric | 95% Wilson CI | Threshold | Status | Time (ms) |
|---|---:|---:|---:|---|---:|---|---:|
| `SRI-01` | 30 | `0.0` | `1.0` | `[0.8865, 1.0]` | >= 0.9 | **PASS** | 2.5 |
| `SRI-02` | 30 | `0.8667` | `0.9333` | `[0.7868, 0.9815]` | >= 0.85 | **PASS** | 2.0 |
| `SRI-03` | 36 | `0.1867` | `0.5672` | `[0.5601, 0.8415]` | >= 0.85 | **FAIL** | 9.7 |
| `SRI-04` | 120 | `0.2083` | `0.975` | `[0.9291, 0.9915]` | >= 0.9 | **PASS** | 6.2 |
| `SRI-05` | 30 | `0.0` | `1.0` | `[0.8865, 1.0]` | >= 0.95 | **PASS** | 0.6 |
| `OKA-01` | 36 | `0.5833` | `0.9722` | `[0.8583, 0.9951]` | >= 0.9 | **PASS** | 1104.8 |
| `OKA-02` | 22 | `0.8182` | `0.9091` | `[0.7218, 0.9747]` | >= 0.9 | **PASS** | 1104.8 |

## Detailed Metrics & Failure Analysis

### `SRI-01` (normalization_and_id_integrity, n=30)
- Zero failures on this n=30 set (note: small academic sample; 95% CI is `[0.8865, 1.0]`).

### `SRI-02` (duplicate_accuracy, n=30)
- Top failure cases (unmodified locked holdout):
  - HW-S02-03 (same_phone_diff_service): expected_dup=False got=True
  - HW-S02-08 (same_phone_completely_diff_route): expected_dup=False got=True

### `SRI-03` (service_macro_f1, n=36)
- Breakdown: `{'priority_macro_f1': 0.7796, 'service_accuracy': 0.7222}`
- By category: `{'clear_rental': '3/3', 'clear_transport': '3/4', 'clear_warehouse': '5/5', 'high_rental': '2/2', 'high_transport': '1/2', 'high_warehouse': '2/2', 'normal_transport': '0/2', 'tricky_rental_natural': '0/1', 'tricky_rental_no_diacritics': '1/1', 'tricky_rental_phrase': '0/1', 'tricky_rental_self_drive': '0/1', 'tricky_transport_full_service': '1/1', 'tricky_transport_no_diacritics': '1/1', 'tricky_transport_with_driver': '0/1', 'tricky_warehouse_natural': '1/1', 'tricky_warehouse_no_diacritics': '1/1', 'tricky_warehouse_phrase': '1/1', 'urgent_rental': '1/2', 'urgent_transport': '2/3', 'urgent_warehouse': '1/1'}`
- Top failure cases (unmodified locked holdout):
  - HW-S03-03 (tricky_transport_with_driver): expected=TRANSPORT/NORMAL got=RENTAL/NORMAL text='Bên mình muốn thuê xe tải có tài xế đi giao 800kg hàng từ Q7 xuốn'
  - HW-S03-05 (urgent_rental): expected=RENTAL/URGENT got=TRANSPORT/URGENT text='Xe công ty mình vừa hư giữa đường, cần thuê gấp xe tải 3.5 tấn kh'
  - HW-S03-06 (tricky_rental_natural): expected=RENTAL/NORMAL got=TRANSPORT/NORMAL text='Bên anh có cho mướn xác xe tải 1.5 tấn không? Tài xế bên em tự ch'
  - HW-S03-11 (high_transport): expected=TRANSPORT/HIGH got=INSUFFICIENT_INFORMATION/NORMAL text='Cần giao sớm trước trưa mai 500kg thiết bị y tế tới bệnh viện Chợ'
  - HW-S03-19 (normal_transport): expected=TRANSPORT/NORMAL got=WAREHOUSE/NORMAL text='Xin báo giá chở 18 thùng gốm sứ từ Bình Dương ra quận 1 vào thứ 5'

### `SRI-04` (slot_exact_rate, n=120)
- Top failure cases (unmodified locked holdout):
  - HW-S04-04 (plus84_phone): missed phone:+84908777666!=0908777666
  - HW-S04-05 (ky_unit): missed kg:None!=650
  - HW-S04-06 (thousand_sep_kg): missed kg:1.2!=1200

### `SRI-05` (missing_field_coverage, n=30)
- Zero failures on this n=30 set (note: small academic sample; 95% CI is `[0.8865, 1.0]`).

### `OKA-01` (recall_at_5_and_refusal, n=36)
- Breakdown: `{'recall_at_5': 0.9545, 'refusal_rate': 1.0, 'baseline_recall_at_5': 0.9545, 'baseline_refusal_rate': 0.0}`
- Top failure cases (unmodified locked holdout):
  - HW-OKA-10 (staff_rental): expected_doc=POL-RNT-001 got=['FAQ-PUB-001', 'POL-TRN-001', 'SOP-WHS-001', 'TPL-TRN-001']

### `OKA-02` (recall_at_3, n=22)
- Zero failures on this n=22 set (note: small academic sample; 95% CI is `[0.7218, 0.9747]`).
