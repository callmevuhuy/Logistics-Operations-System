# KỊCH BẢN DEMO TỪ A–Z: GIAI ĐOẠN 1 → GIAI ĐOẠN 2 (BEFORE vs AFTER SHOWCASE)

Tài liệu này là **kịch bản trình diễn hoàn chỉnh** kiêm **hướng dẫn tái lập dự án từ con số 0** dành cho người thứ 3 (giảng viên, hội đồng bảo vệ, thành viên nhóm).

## Chiến lược trình diễn (Before → After)

Kịch bản được thiết kế theo trình tự **2 chặng đối chiếu trực tiếp** để làm nổi bật cả **nền tảng kỹ thuật vững chắc ở Giai đoạn 1** lẫn **bước nhảy vọt thực chất của 18 chức năng AI ở Giai đoạn 2**:

1. **Chặng 1 — Giai đoạn 1 (Phần mềm lõi độc lập, `ai.enabled = false`, ~7–8 phút):**
   - Chứng minh phần mềm lõi tự vận hành trọn vẹn trên PostgreSQL 16 (không hề có thư viện AI trong `.venv`): cổng công khai, tiếp nhận → báo giá PDF → chốt đơn, điều phối vận tải & cho thuê xe dùng chung lịch (`EXCLUDE USING gist`), kho trung chuyển sổ cái bất biến (`trg_whs_post`), phụ phí/thanh toán chống thu vượt (`CHECK`), dashboard theo vai trò, audit phân tách (`D-06`), xuất CSV chống Formula Injection.
   - Ở cuối mỗi phân cảnh Giai đoạn 1, người thuyết trình **chỉ rõ điểm nghẽn thao tác thủ công** mà nhân sự `SAL`, `DSP`, `WHS`, `FIN`, `MGR` vẫn phải gánh (mở đường tự nhiên cho Chặng 2).
2. **Chặng 2 — Giai đoạn 2 (Bật công tắc AI `ai.enabled = true`, ~8–9 phút):**
   - Bật công tắc AI và khởi động AI Gateway độc lập (cổng `8100`), **quay lại đúng những quy trình vừa trình diễn ở Chặng 1** để cho hội đồng thấy sự vượt trội rõ rệt **Trước vs Sau khi có AI**:
     - Tiếp nhận SAL (`SRI-01..05` + `WAA-01` + `pending_action` A1),
     - Tra cứu tri thức & phân quyền RAG (`OKA-01`, `OKA-02`, `OKA-04`, tự loại bản `v1.0 SUPERSEDED`),
     - Đối chiếu chứng từ & trợ lý sự cố có chống cam kết bồi thường (`IDP-02`, `IDP-04`, `WAA-02`),
     - Phát hiện bất thường kho/liên module & đối soát 6 bất biến `I-1..I-6` trong < 1 giây (`PAD-04`, `PAD-05`, `WAA-05`),
     - Bản tin điều hành sáng trực tiếp trên `/internal/`, hỏi đáp số liệu 100% SQL & giám sát telemetry (`MAA-01`, `MAA-02`, `MAA-05`),
     - Phòng thủ bảo mật (Prompt Injection, che PII `D-35`, Kill Switch tức thì, Fail-Closed khi AI sập) và chấm điểm định lượng **`18/18 PASS`** bằng Eval CLI.

> **Thời lượng chuẩn:** 15–18 phút *(xem Mục 3.2 ở cuối tài liệu nếu cần phiên bản rút gọn **10 phút**)*.

---

## PHẦN 0: HƯỚNG DẪN TÁI LẬP DỰ ÁN TỪ CON SỐ 0 (0 → Sẵn sàng Demo)

### 0.1. Yêu cầu môi trường
- **Python 3.12+**
- **PostgreSQL 16+** (có sẵn extension `btree_gist`)
- **Git** và trình duyệt Web (Chrome/Edge)

### 0.2. Clone mã nguồn & tạo 2 môi trường ảo tách biệt
> **Điểm nhấn kiến trúc:** Phase 1 (`.venv`) **tuyệt đối không cài bất kỳ thư viện AI/LLM nào**; toàn bộ công nghệ AI nằm tách biệt trong `ai_enhancement\.venv`.

**Windows (PowerShell):**
```powershell
git clone https://github.com/callmevuhuy/Logistics-Operations-System.git
cd Logistics-Operations-System

# 1. Môi trường Phase 1 (phần mềm lõi, 0 thư viện AI)
python -m venv .venv
Set-ExecutionPolicy -Scope Process -ExecutionPolicy RemoteSigned
.\.venv\Scripts\pip.exe install --upgrade pip
.\.venv\Scripts\pip.exe install -e ".[dev]"

# 2. Môi trường Stage 2 độc lập (AI Gateway, google-genai, jsonschema, pypdf...)
python -m venv ai_enhancement\.venv
.\ai_enhancement\.venv\Scripts\pip.exe install --upgrade pip
.\ai_enhancement\.venv\Scripts\pip.exe install -e "ai_enhancement[dev]"
```

### 0.3. Khởi tạo PostgreSQL 16 (2 CSDL & 3 Role phân quyền tối thiểu)
Kết nối PostgreSQL bằng tài khoản quản trị (`postgres`) và chạy:
```sql
CREATE ROLE logistics_app LOGIN PASSWORD '123';
CREATE ROLE app_rw LOGIN PASSWORD '123';
CREATE ROLE app_ro_analytics LOGIN PASSWORD '123';

CREATE DATABASE logistics_ops OWNER logistics_app;
CREATE DATABASE logistics_ops_test OWNER logistics_app;

\c logistics_ops
CREATE EXTENSION IF NOT EXISTS btree_gist;

\c logistics_ops_test
CREATE EXTENSION IF NOT EXISTS btree_gist;
```

### 0.4. Cấu hình tệp `.env`
```powershell
Copy-Item .env.example .env

# Sinh nhanh 3 khóa bí mật hợp lệ (copy kết quả dán vào file .env):
.\.venv\Scripts\python.exe -c "import secrets, base64; print('SECRET_KEY=' + secrets.token_urlsafe(32)); print('IDEMPOTENCY_SECRET_KEY=' + base64.urlsafe_b64encode(secrets.token_bytes(32)).decode()); print('DELEGATION_JWT_SECRET=' + secrets.token_urlsafe(32))"
```

Đảm bảo `.env` có đủ các biến sau (thay mật khẩu PostgreSQL nếu bạn đặt khác `123`):
```env
DATABASE_URL=postgresql+psycopg://app_rw:123@localhost:5432/logistics_ops
MIGRATION_DATABASE_URL=postgresql+psycopg://logistics_app:123@localhost:5432/logistics_ops
ANALYTICS_DATABASE_URL=postgresql+psycopg://app_ro_analytics:123@localhost:5432/logistics_ops

TEST_DATABASE_URL=postgresql+psycopg://app_rw:123@localhost:5432/logistics_ops_test
TEST_MIGRATION_DATABASE_URL=postgresql+psycopg://logistics_app:123@localhost:5432/logistics_ops_test
TEST_ANALYTICS_DATABASE_URL=postgresql+psycopg://app_ro_analytics:123@localhost:5432/logistics_ops_test

# Kết nối Phase 1 <-> Stage 2 AI Gateway
AI_GATEWAY_URL=http://127.0.0.1:8100
AI_SLOT_TIMEOUT_SECONDS=12.0
PHASE1_BASE_URL=http://127.0.0.1:8000
# Dán giá trị PHASE1_SERVICE_KEY sinh ở Bước 0.6 vào dòng dưới:
PHASE1_SERVICE_KEY=

# Chế độ AI (mặc định 'rule' chạy offline 100%; đổi thành 'gemini' + thêm key để chạy online)
LLM_BACKEND=rule
# GEMINI_API_KEY=AIza...
GEMINI_MODEL=gemini-4-hydrogen
```

### 0.5. Chạy Migration, nạp dữ liệu mẫu UAT & kiểm tra 6 bất biến
```powershell
# 1. Nâng cấp CSDL lên phiên bản mới nhất (0012_ai_export_views)
.\.venv\Scripts\alembic.exe upgrade head

# 2. Nạp bộ dữ liệu UAT chuẩn (8 users, 12 requests, 9 orders, 3 trips, 3 rentals, 3 lots)
.\.venv\Scripts\python.exe scripts\seed_uat.py

# 3. Xác nhận 6 bất biến dữ liệu I-1..I-6 đều đạt 0 sai lệch
.\.venv\Scripts\python.exe scripts\restore_check.py
```

### 0.6. Cấp 1 khóa dịch vụ chỉ-đọc (`PHASE1_SERVICE_KEY`) cho AI Gateway
Để các khung giao diện AI (`/ui/ai/slot/...`) ở Chặng 2 gọi ngược vào REST API Phase 1 bằng quyền ủy quyền `X-Delegation` (hiệu lực ≤ 60 giây, chỉ-đọc), chạy **1 lệnh duy nhất** dưới đây để tạo tài khoản `SERVICE` (`ai_gateway_svc`) và in ra `PHASE1_SERVICE_KEY`:

```powershell
@'
from sqlalchemy import select
from sqlalchemy.orm import sessionmaker
from app.core.db import get_engine
from app.core.permissions import ALLOWED_READ_SCOPES, Actor, ActorType, RoleCode
from app.modules.admin.service import create_service_credential, create_user
from app.modules.auth.models import User

factory = sessionmaker(bind=get_engine(), autoflush=False, expire_on_commit=False)
with factory() as db:
    adm = db.scalar(select(User).where(User.username == "uat_adm"))
    adm_actor = Actor(adm.id, adm.username, ActorType.HUMAN, frozenset({RoleCode.ADM}))
    svc = db.scalar(select(User).where(User.username == "ai_gateway_svc"))
    if svc is None:
        svc = create_user(
            db,
            actor=adm_actor,
            username="ai_gateway_svc",
            display_name="Stage 2 AI Gateway (Read-Only)",
            password=None,
            role_codes=["MGR"],
            actor_type="SERVICE",
            must_change_password=False,
        )
    _, raw_key = create_service_credential(
        db,
        actor=adm_actor,
        user_id=svc.id,
        name="demo-ai-gateway",
        scopes=sorted(ALLOWED_READ_SCOPES),
        expires_days=90,
    )
    print("\n>>> DAN DONG NAY VAO FILE .env <<<")
    print(f"PHASE1_SERVICE_KEY={raw_key}")
'@ | .\.venv\Scripts\python.exe -
```
> Copy dòng `PHASE1_SERVICE_KEY=...` dán vào `.env` trước khi bật Terminal 2.

### 0.7. Khởi động 2 tiến trình (2 cửa sổ PowerShell riêng)
- **Terminal 1 — Ứng dụng Phase 1 (cổng `8000`):**
  ```powershell
  .\.venv\Scripts\uvicorn.exe app.main:app --host 127.0.0.1 --port 8000
  ```
- **Terminal 2 — Stage 2 AI Gateway (cổng `8100` — có thể mở sẵn hoặc bật lúc chuyển sang Chặng 2):**
  ```powershell
  .\ai_enhancement\.venv\Scripts\uvicorn.exe ai_enhancement.gateway.app:create_ai_gateway_app --factory --host 127.0.0.1 --port 8100
  ```
- **Kiểm tra sức khỏe:**
  - `http://127.0.0.1:8000/readyz` → `{"status":"ready"}`
  - `http://127.0.0.1:8100/healthz` → `{"status":"ok","service":"ai_enhancement"}`

### 0.8. Bảng tra cứu nhanh Tài khoản & Dữ liệu mẫu UAT

**8 tài khoản UAT** *(mật khẩu chung: `UatPass@2026!` — có nút bấm điền nhanh trong mục **Tài khoản mẫu UAT** ngay trên trang `/internal/login`)*:

| Username | Vai trò hiển thị | Mục đích sử dụng khi Demo |
|---|---|---|
| `uat_adm` | **Admin** (`ADM`) | Quản lý user, danh mục, CMS, **cờ tính năng & nút bật/tắt AI 1-click**, audit nhóm quản trị (`D-06`) |
| `uat_mgr` | **Manager** (`MGR`) | Duyệt phụ phí/hủy đơn/điều chỉnh kho, xem **toàn bộ audit**, dùng đủ 5 tab nghiệp vụ & **bản tin AI sáng (`MAA-02`)** |
| `uat_sal` | **Sales** (`SAL`) | Tiếp nhận yêu cầu, rà soát trường thiếu `D-17`, tải báo giá PDF, dùng **trợ lý `SRI`/`WAA-01`** |
| `uat_dsp` | **Dispatcher** (`DSP`) | Điều phối vận tải & cho thuê xe dùng chung lịch, kiểm tra đội xe, xử lý sự cố **`IDP`/`WAA-02`** |
| `uat_whs` | **Warehouse** (`WHS`) | Kho trung chuyển, nhập/xuất sổ cái bất biến theo ĐVT, cảnh báo **`PAD-04`** |
| `uat_fin` | **Finance** (`FIN`) | Thu tiền, đảo bút toán, theo dõi công nợ & cảnh báo **`PAD-05`/`WAA-05`** |
| `uat_dual` | **Sales + Dispatcher** | Minh họa cộng gộp quyền (role union) |
| `uat_locked` | **Sales (LOCKED)** | Minh họa từ chối đăng nhập tài khoản bị khóa |

**Bản đồ bản ghi mẫu đã nạp bởi `scripts/seed_uat.py`:**
- **Yêu cầu (`service_requests`):**
  - `id=1` (`REQ-000001`, `TRANSPORT`, `NEW`): *"Khach thieu thong tin"* — **cố tình thiếu 6 trường** để demo `D-17` & `SRI-05`/`WAA-01`.
  - `id=2` (`REQ-000002`, `RENTAL`, `CLOSED_LOST`): đã đóng mất khách.
  - `id=3` (`REQ-000003`, `TRANSPORT`, `QUOTING`): đủ thông tin, đã có báo giá bị từ chối, sẵn sàng tạo báo giá mới.
  - `id=4..12` (`REQ-000004..000012`): đã chốt thành 9 đơn hàng.
- **Đơn hàng (`service_orders`):**
  - `id=1` (`ORD-000001`, `TRANSPORT`, `COMPLETED`, `UNPAID`): **đã hoàn thành chuyến (`TRP-000001`) nhưng còn nợ `2.000.000 đ`**.
  - `id=2` (`ORD-000002`, `TRANSPORT`, `CANCELLED`, `NOT_APPLICABLE`): đã hủy, phải thu = `0`.
  - `id=3` (`ORD-000003`, `TRANSPORT`, `CONFIRMED`, `UNPAID`): báo giá `1.500.000` + phụ phí đã duyệt `300.000` = phải thu `1.800.000 đ` (đã có 1 phiếu thu `500.000` bị đảo bút toán). Gắn với `TRP-000003` (`ASSIGNED`, xe `51D-100.02`, `Tai xe UAT 2`).
  - `id=4` (`ORD-000004`, `RENTAL`, `CONFIRMED`, `PARTIALLY_PAID`): đã thu `1.000.000 / 3.000.000 đ`. Gắn với `RNT-000001` (`RESERVED`, xe `51D-100.01`).
  - `id=5` (`ORD-000005`, `RENTAL`, `CONFIRMED`, `PAID`): đã thu đủ `2.500.000 đ`.
  - `id=7` (`ORD-000007`, `WAREHOUSE`, `IN_PROGRESS`): gắn với `LOT-000001` (nhập 60+40, xuất 30, điều chỉnh -2 → tồn đúng **68 Kiện** & **5 Pallet**).
  - `id=8` (`ORD-000008`, `WAREHOUSE`, `IN_PROGRESS`): gắn với `LOT-000002` (nhập 50, xuất 50 → tồn **0**, sẵn sàng đóng lô).
- **Đội xe (`vehicles`):** `id=1` (`51D-100.01`, 2T, `ACTIVE`), `id=2` (`51D-100.02`, 2T, `ACTIVE`), `id=3` (`51C-200.01`, 5T, `ACTIVE`), `id=4` (`51C-200.02`, 5T, `ACTIVE`), `id=5` (`51C-200.03`, 5T, **`MAINTENANCE`**), `id=6` (`51C-200.04`, 5T, **`INACTIVE`**).
- **Tài xế (`drivers`):** `id=1..3` (`Tai xe UAT 1..3`, `ACTIVE`), `id=4` (`Tai xe UAT 4`, **`INACTIVE`**).

---

## PHẦN 1: DEMO GIAI ĐOẠN 1 — PHẦN MỀM LÕI ĐỘC LẬP (`ai.enabled = false`) (~7–8 phút)

> **Thông điệp mở đầu Chặng 1:** *"Trước tiên, em xin trình diễn hệ thống ở trạng thái thuần Giai đoạn 1 — toàn bộ cờ AI đang TẮT (`ai.enabled = false`), ứng dụng lõi không hề phụ thuộc thư viện AI. Mục tiêu là chứng minh nghiệp vụ cốt lõi và ràng buộc toàn vẹn dữ liệu chạy vững chắc trước, đồng thời chỉ ra các điểm thao tác thủ công mà nhân viên vẫn tốn nhiều thời gian."*

### Màn 1.1: Cổng công khai & Tiếp nhận yêu cầu tự chuẩn hóa (`PUB-01..03`) — ~1,5 phút
1. **Trang chủ & CMS công khai:**
   - Mở `http://127.0.0.1:8000/` (có thể co trình duyệt xuống ~390 px minh họa giao diện mobile): trình bày 3 thẻ dịch vụ cốt lõi (Vận tải, Thuê xe, Kho trung chuyển) và thanh quy trình 3 bước.
   - Mở `http://127.0.0.1:8000/pages/transport` (bài `PUBLISHED` hiển thị bình thường).
   - Thử mở `http://127.0.0.1:8000/pages/promo-hidden` → nhận **404** (bài `DRAFT` tuyệt đối không lộ ra ngoài).
2. **Gửi yêu cầu dịch vụ công khai (tự chuẩn hóa ngày tháng & khối lượng kg):**
   - Mở `http://127.0.0.1:8000/request`, chọn `TRANSPORT`, điền:
     - Tên khách hàng: `Công ty ABC`, Người liên hệ: `Anh Vũ`, SĐT: `0909888777`
     - Điểm lấy: `KCN Tân Bình`, Điểm giao: `Cảng Cát Lái`, Mô tả hàng: `Thiết bị cơ khí`
     - Khối lượng dự kiến (kg): nhập trực tiếp số kg (VD: `1200` hoặc `2000`)
     - Thời gian lấy dự kiến: nhập tự nhiên `15/12/2026` hoặc `15-12-2026` (hệ thống tự kiểm tra và chuẩn hóa sang múi giờ `Asia/Ho_Chi_Minh`)
     - Tích đồng ý thông báo quyền riêng tư (`2026-01`) rồi bấm **Gửi yêu cầu dịch vụ**.
   - **Chỉ rõ cho hội đồng:** Hệ thống sinh mã bất biến (`REQ-0000xx`) và **token tra cứu bí mật ≥ 128-bit chỉ hiển thị đúng 1 lần** kèm nút **Sao chép** (DB chỉ lưu mã băm, có `Idempotency-Key` chống bấm đúp và giới hạn tần suất IP).

### Màn 1.2: Tra cứu công khai & Rà soát hồ sơ nội bộ (`PUB-04`, `BR-18`, `D-17`, `ADM-04`) — ~1,5 phút
1. **Phía khách hàng — Tra cứu công khai an toàn (`BR-18`):**
   - Bấm **Tra cứu trạng thái ngay →** (`/track`), dán mã `REQ-0000xx` vừa tạo + token vừa sao chép → bấm **Tra cứu hồ sơ**.
   - **Kết quả hợp lệ:** Chỉ hiện đúng các trường công khai (mã yêu cầu, loại dịch vụ, trạng thái). **Tuyệt đối không lộ giá báo giá nội bộ, ghi chú Sales, công nợ chi tiết hay thông tin tài xế.**
   - **Thử ca từ chối bảo mật:** Sửa sai 1 ký tự trong token rồi bấm lại → hệ thống từ chối sạch (không tiết lộ mã có tồn tại hay không; tự khóa tạm IP nếu nhập sai 10 lần trong 15 phút).
2. **Phía nội bộ — Rà soát tính đầy đủ & Dòng thời gian hồ sơ (100% thao tác ngay trên Web UI, không cần mở Swagger):**
   - Mở `http://127.0.0.1:8000/internal/login` → mở mục **Tài khoản mẫu UAT**, bấm **`uat_sal (Sales)`** rồi đăng nhập.
   - Quan sát trang `/internal/`: hiển thị rõ vai trò **`Sales`**, banner **Giai đoạn 1: Phần mềm lõi độc lập (`ai.enabled = Tắt`)**, các thẻ KPI và **2 tab đúng phân quyền của Sales** (*Yêu cầu dịch vụ*, *Đơn hàng & Công nợ*).
   - Ngay tại tab **📋 Yêu cầu dịch vụ**:
     - Bấm thẳng nút **`⚠️ Rà soát nhanh REQ-000001 (D-17)`** (hoặc chọn bộ lọc `Chỉ hồ sơ thiếu trường (D-17)` rồi bấm **Kiểm tra trường** trên `REQ-000001`) → hộp chi tiết hiện ngay 6 trường thiếu (`customer_id`, `pickup_location`, `delivery_location`, `cargo_description`, `estimated_weight_kg`, `expected_pickup_at`) kèm nhãn đỏ **`CHẶN GỬI BÁO GIÁ`**.
     - Bấm **Lịch sử** trên yêu cầu mới tạo (`REQ-0000xx`) hoặc `REQ-000003` → hiển thị dòng thời gian sự kiện tiếp nhận/rà soát hồ sơ ngay trên màn hình.
   - Chuyển sang tab **🧾 Đơn hàng & Công nợ**:
     - Bấm **Lịch sử** trên `ORD-000003` → rà soát trọn bộ mốc lịch sử (xác nhận đơn → gán xe → duyệt phụ phí `300.000 đ` → ghi nhận & đảo bút toán thu `500.000 đ`).
     - Bấm nút **PDF** trên một đơn bất kỳ → tải trực tiếp **Báo giá PDF tiếng Việt** chuẩn (đơn giá số nguyên VND, không dùng `float`).

> ⚠️ **Điểm nghẽn thủ công của GĐ 1 (nhấn mạnh để dẫn sang Chặng 2):**
> Khi khách nhắn qua Zalo/email bằng văn phong lộn xộn (*"cty minh phat gui gấp 2.5 tấn... xe 51D-100.01..."*), nhân viên **Sales** vẫn phải **tự đọc, tự tìm xem khách có trùng yêu cầu cũ không, tự gõ lại từng trường vào form, rồi tự soạn câu hỏi làm rõ từng mục bị thiếu**.

### Màn 1.3: Điều phối Vận tải & Cho thuê xe dùng chung lịch (`TRN/RNT`, `BR-07/08/09`) — ~1,5 phút
1. Đăng xuất `uat_sal`, đăng nhập **`uat_dsp (Dispatcher)`** tại `/internal/login`.
2. **Xem trực tiếp trên tab `🚛 Điều phối & Đội xe`:**
   - Bảng **Lịch điều phối dùng chung** hiển thị đồng thời chuyến vận tải `TRP-000003` (xe `51D-100.02`, tài xế #2) và hợp đồng thuê xe tự lái `RNT-000001` (xe `51D-100.01`, `RESERVED`) trên cùng bảng `resource_bookings`.
   - Bảng **Trạng thái Đội xe** hiển thị trực quan các xe `ACTIVE`, `51C-200.03` (`MAINTENANCE`) và `51C-200.04` (`INACTIVE`).
3. **Kiểm chứng lọc xe hợp lệ & khóa bảo vệ đội xe ngay trên giao diện (1-click):**
   - Tại bảng **Hợp đồng cho thuê xe (Rentals)**, trên dòng `RNT-000002` (`UNASSIGNED`):
     - Bấm **`🔍 Xe đủ điều kiện`** → hiển thị ngay danh sách các xe `ACTIVE` rảnh lịch (tự động loại bỏ `51C-200.03 MAINTENANCE` và `51C-200.04 INACTIVE`).
     - Bấm **`🛡️ Thử giữ xe bảo trì`** → hệ thống gửi thử yêu cầu giữ xe `51C-200.03` và hiển thị ngay thông báo **chặn thành công từ backend/CSDL** ngay trên màn hình!
   - Nhấn mạnh thêm: Nếu 2 nhân viên đồng thời giữ cùng 1 xe trùng khung `[start, end)`, ràng buộc **`EXCLUDE USING gist`** của PostgreSQL 16 chặn tuyệt đối 100% double-booking ở tầng CSDL.

> ⚠️ **Điểm nghẽn thủ công của GĐ 1:**
> Dù hệ thống đã chặn trùng lịch cứng, **Dispatcher** vẫn phải **tự dò bằng mắt** các ca quay đầu sát giờ (< 60 phút dễ vỡ tiến độ `BR-09`), tự đối chiếu tay chứng từ/tải trọng, và khi xe gặp sự cố giữa đường phải **tự mở thư mục tìm đúng mẫu `TPL-TRN-001` / quy định `POL-TRN-001 v2.0`** (rất dễ lấy nhầm bản `v1.0` đã hết hiệu lực).

### Màn 1.4: Kho trung chuyển Sổ cái bất biến (`WHS-01..06`, `BR-10/11/12`) — ~1 phút
1. Đăng xuất, đăng nhập **`uat_whs (Warehouse)`**:
   - Ngay tại tab **📦 Kho Sổ cái** trên `/internal/`: thấy `LOT-000001` hiển thị tồn tách biệt **68 Kiện · 5 Pallet**, còn `LOT-000002` đã về **0 tồn**.
   - Bấm **`Chi tiết sổ cái`** trên `LOT-000001` → mở bảng chi tiết từng dòng hàng (`UAT-A1`: `68 Kiện`, `UAT-B1`: `5 Pallet`), số phiếu nhập/xuất đã ghi sổ, số phiếu điều chỉnh và danh sách hành động hợp lệ (`allowed_actions`) — **không bao giờ cộng gộp 2 đơn vị tính khác nhau**.
   - Giải thích cơ chế: `lot_lines.on_hand` chỉ được cập nhật duy nhất bởi trigger PostgreSQL **`trg_whs_post`** (có row-lock + `CHECK (on_hand >= 0)`). Nếu xuất vượt tồn (`70 Kiện` > `68`), CSDL chặn ngay lỗi **409** chống âm kho.

> ⚠️ **Điểm nghẽn thủ công của GĐ 1:**
> **Warehouse** và **Manager** khó tự nhận diện sớm các **dấu hiệu bất thường âm thầm** như phiếu ghi lùi ngày quá 48 giờ, tỷ lệ phiếu điều chỉnh tồn kho tăng bất thường, hoặc sai lệch đối chiếu cuối ngày giữa nhiều phân hệ.

### Màn 1.5: Phụ phí, Công nợ & Chống thu vượt tiền (`PAY-01..04`, `BR-13/14/15`) — ~1 phút
1. Đăng xuất, đăng nhập **`uat_fin (Finance)`**:
   - Ngay tại tab **🧾 Đơn hàng & Công nợ**:
     - Bấm **`💰 Xem danh sách Công nợ & Quá hạn`** → hiển thị bảng tổng hợp công nợ ngay trên giao diện (`ORD-000001` đã `COMPLETED` nhưng còn nợ `2.000.000 đ`; `ORD-000003` gồm báo giá `1.500.000` + phụ phí đã duyệt `300.000` = phải thu `1.800.000 đ`; `ORD-000002` đã hủy nên không có công nợ).
     - Bấm **`🛡️ Thử thu vượt 2.000.000 đ trên ORD-000003 (Test khóa DB 409)`** → hệ thống gửi thử phiếu thu vượt số phải thu (`2.000.000` > `1.800.000`) và hiển thị ngay thông báo **Khóa chống thu vượt hoạt động chính xác (HTTP 409)** từ `CHECK (collected_total <= quoted_amount + approved_surcharge_total)` của PostgreSQL!

### Màn 1.6: Dashboard phân quyền, Audit tách biệt (`D-06`) & Xuất CSV an toàn (`ADM-04..06`) — ~1 phút
1. Đăng nhập **`uat_adm (Admin)`**, mở:
   - `http://127.0.0.1:8000/internal/admin/feature-flags` → chỉ rõ `ai.enabled` đang là **`Tắt`**.
   - `http://127.0.0.1:8000/internal/admin/audit` → **Admin chỉ thấy các sự kiện quản trị/cấu hình** (user, role, flag, danh mục, CMS theo `D-06`), không xâm phạm dữ liệu kinh doanh.
2. Đăng xuất `uat_adm`, đăng nhập **`uat_mgr (Manager)`**:
   - Mở `http://127.0.0.1:8000/internal/` → xem đầy đủ thẻ KPI + 4 tab nghiệp vụ của **Manager** (lúc này hoàn toàn chưa có Bản tin AI sáng hay tab Hỏi đáp AI).
   - Mở `http://127.0.0.1:8000/internal/admin/audit` → **Manager thấy toàn bộ dấu vết nghiệp vụ + quản trị** (ai làm gì, đối tượng nào, lý do, thời điểm) để đối chiếu rà soát.
   - Bấm nút **📥 Xuất CSV Đơn hàng (An toàn)** → tải `orders.csv` đã vô hiệu hóa công thức Excel độc hại (`=`, `+`, `-`, `@`) và tự động ghi nhận vào Audit Log.

> ⚠️ **Điểm nghẽn tổng kết của GĐ 1:**
> Mọi con số đều chính xác tuyệt đối, nhưng mỗi sáng **Manager** phải tự tổng hợp từ nhiều tab rời rạc, và nhân sự từng bộ phận vẫn tốn nhiều công sức đọc hiểu, tra cứu tài liệu, đối chiếu chứng từ và rà soát rủi ro bằng mắt thường.
> **👉 Bây giờ, chúng ta sẽ KHÔNG sửa một dòng code nào của phần mềm lõi — chỉ bấm 1 nút bật công tắc AI Giai đoạn 2 và xem sự khác biệt!**

---

## PHẦN 2: DEMO GIAI ĐOẠN 2 — BẬT CÔNG TẮC AI (`ai.enabled = true`) & SHOWCASE 100% TRÊN WEB (~8–9 phút)

> **Lưu ý quan trọng trước khi vào Phần 2:** Đảm bảo **Terminal 2 (AI Gateway cổng `8100`)** đang chạy (`http://127.0.0.1:8100/healthz` trả `{"status":"ok","service":"ai_enhancement"}`). Toàn bộ 7 màn dưới đây thao tác **100% ngay trên trình duyệt Web (`http://127.0.0.1:8000/internal/`)** — không cần gõ một dòng PowerShell nào trong lúc thuyết trình!

### Màn 2.1: Bật công tắc AI (1-Click) & Kiểm tra Dual-Backend (`rule` / `gemini-4-hydrogen`) — ~1 phút
1. **Bật toàn bộ 18 tính năng AI chỉ với 1 cú click (tài khoản `uat_adm` — Admin):**
   - Mở `http://127.0.0.1:8000/internal/admin/feature-flags` → bấm nút **`✨ Bật toàn bộ AI Giai đoạn 2`**.
   - Hệ thống tự động bật `ai.enabled` + đủ 18 cờ AI cho 5 vai trò (`Sales`, `Dispatcher`, `Warehouse`, `Finance`, `Manager`) và ghi đầy đủ Audit Log.
2. **Đăng xuất `uat_adm` và đăng nhập `uat_mgr (Manager)`** tại `/internal/login` *(lưu ý: `Admin` không thuộc vai trò nghiệp vụ nên sẽ không hiển thị khung AI tác nghiệp theo `AINFR-07`)*.
3. **Kiểm tra trạng thái Dual-Backend & `gemini-4-hydrogen` ngay trên Web:**
   - Mở tab **`✨ Hỏi đáp AI`** → bấm nút **`🔌 2.1 Kiểm tra Dual-Backend & Gemini 4 Hydrogen`**.
   - Hiển thị ngay backend hiện hành (`rule` offline 100% hoặc `gemini` online), model mặc định **`gemini-4-hydrogen`** và chuỗi dự phòng tự động (`gemini-4-hydrogen → gemini-2.5-flash → gemini-2.5-flash-lite...`).

### Màn 2.2: Bước nhảy vọt Tiếp nhận Sales (`SRI-01..05` + `WAA-01` + Che PII `D-35`) — ~1,5 phút
> **So sánh trực tiếp với Màn 1.2:** Quay lại đúng hồ sơ `REQ-000001` (*"Khach thieu thong tin"*) và tình huống tin nhắn tiếng Việt lộn xộn của khách hàng!

1. **Trên dữ liệu thật của `REQ-000001` (tab `📋 Yêu cầu dịch vụ`):**
   - Tìm `REQ-000001` → bấm nút **`✨ Trợ lý AI`** ngay trên dòng đó.
   - **Kết quả hiển thị tức thì (HTML đã được `nh3` làm sạch):** phân loại dịch vụ & độ ưu tiên (`SRI-03`), cảnh báo trùng lặp (`SRI-02`), danh sách câu hỏi làm rõ bám sát 6 trường thiếu từ `/completeness` (`SRI-05`), và mã bản nháp **`pending_action` A1** chờ nhân viên xác nhận — AI tuyệt đối không tự ý ghi đè dữ liệu gốc!
2. **Thử trực tiếp trên tin nhắn tiếng Việt lộn xộn (tab `✨ Hỏi đáp AI`):**
   - Bấm nút **`📨 2.2 Tiếp nhận SRI-01..05 + Che PII (D-35)`** *(hoặc gõ bất kỳ tin nhắn nào hội đồng yêu cầu vào ô nhập bên dưới rồi bấm **`✨ Phân tích tin nhắn này`**)*.
   - **Sự vượt trội thấy ngay:** Tự động che PII (`D-35`) trước khi gọi LLM, giữ nguyên 100% biển số (`51D-100.01`), chuẩn hóa tiếng Việt (`SRI-01`), phân loại `TRANSPORT · URGENT` (`SRI-03`/`D-40`), bóc tách trường (`SRI-04`), báo trùng `REQ-000004` (`SRI-02`) và sinh câu hỏi làm rõ (`SRI-05`) trong **< 1 giây**.

### Màn 2.3: Bước nhảy vọt Tra cứu Tri thức, Tự loại bản cũ & Khóa phân quyền RAG (`OKA-01`, `OKA-02`, `OKA-04`) — ~1,5 phút
> **So sánh trực tiếp với Màn 1.3:** Thay vì tự tìm SOP trong thư mục và dễ nhầm bản `v1.0` đã hết hiệu lực:

1. **Giải thích ngữ cảnh đơn hàng thật (tab `🧾 Đơn hàng & Công nợ`):**
   - Bấm nút **`✨ AI`** trên dòng `ORD-000003` → AI giải thích ngay trạng thái hiện tại, số dư công nợ và các hành động tiếp theo hợp lệ (`OKA-02`).
2. **Kiểm chứng RAG trích dẫn chuẩn + Tự loại `v1.0 SUPERSEDED` + Khóa ranh giới `PUBLIC` (tab `✨ Hỏi đáp AI`):**
   - Bấm nút **`📚 2.3 RAG OKA-01 (Loại v1.0 & Chặn PUBLIC)`**:
     - **Case 1 (Dispatcher):** Trích dẫn chính xác `[POL-TRN-001 §2.2 v2.0]` & `[TPL-TRN-001]`, đồng thời báo rõ **đã tự động loại bỏ `POL-TRN-001 v1.0 (SUPERSEDED)`**.
     - **Case 2 (PUBLIC):** Cố hỏi tài liệu nội bộ `GUIDE-INT-001` → hệ thống **từ chối trung thực (`sufficient_evidence=False`, 0% rò rỉ nội bộ)**.

### Màn 2.4: Bước nhảy vọt Chứng từ & Trợ lý Sự cố có Chống cam kết bồi thường (`IDP-02`, `IDP-04`, `WAA-02`) — ~1 phút
> **So sánh trực tiếp với Màn 1.3:**

1. **Trên chuyến vận tải thật (tab `🚛 Điều phối & Đội xe`):**
   - Bấm **`✨ Kiểm tra chứng từ & Sự cố`** trên dòng `TRP-000003` → chạy đồng thời `IDP-02` và tạo bản nháp sự cố `WAA-02` (`pending_action`).
2. **Kiểm chứng bắt lỗi quá tải/odo giật lùi & Bộ lọc chống hứa bồi thường (tab `✨ Hỏi đáp AI`):**
   - Bấm nút **`🧾 2.4 Chứng từ IDP-02 & Chống bồi thường IDP-04`**:
     - Tự bắt đủ 4 lỗi chứng từ (`OVER_VEHICLE_CAPACITY`, `WEIGHT_VARIANCE_HIGH`, `MISSING_DELIVERY_EVIDENCE`, `ODOMETER_REGRESSION`),
     - Tóm tắt sự cố nổ lốp theo `TPL-TRN-001` với **`liability_disclaimer_enforced=True`** — tuyệt đối không để AI tự hứa bồi thường 100% thay công ty.

### Màn 2.5: Bước nhảy vọt Phát hiện Bất thường Kho/Liên module & Đối soát Cuối ngày (`PAD-04`, `PAD-05`, `WAA-05`) — ~1 phút
> **So sánh trực tiếp với Màn 1.4 & 1.5:**

1. **Trên dữ liệu thật của hệ thống:**
   - Tab **📦 Kho Sổ cái** → bấm **`✨ Quét bất thường (PAD-04)`** trên `LOT-000001`.
   - Tab **🧾 Đơn hàng & Công nợ** → bấm **`✨ Quét rủi ro & Đối soát I-1..I-6 (PAD-05 / WAA-05)`**.
2. **Kiểm chứng kịch bản phát hiện bất thường đa chiều (tab `✨ Hỏi đáp AI`):**
   - Bấm nút **`🚨 2.5 Bất thường Kho PAD-04 & Liên module PAD-05`** → bắt ngay phiếu kho ghi lùi `97 giờ (> 48h)`, tỷ lệ điều chỉnh cao `30/100`, ca xe quay đầu sát nút `30 phút (< 60 phút, rủi ro BR-09)` và đơn `ORD-000001` đã `COMPLETED` nhưng quá hạn nợ `2.000.000 đ`.

### Màn 2.6: Bước nhảy vọt Điều hành, Hỏi đáp Số liệu 100% SQL & Giám sát AI (`MAA-01`, `MAA-02`, `MAA-05`) — ~1 phút
> **So sánh trực tiếp với Màn 1.6:**

1. **Bản tin điều hành sáng trực tiếp (`MAA-02`):** Ngay phía trên trang `/internal/` của `Manager`, khung **✨ Stage 2 AI Slot · `dashboard.brief`** đã tự động tổng hợp bức tranh vận hành buổi sáng kèm các nút phản hồi *Áp dụng / Chỉnh sửa / Bỏ qua* (ghi nhận thật về Telemetry qua cookie `los_csrf`).
2. **Hỏi đáp số liệu tiếng Việt 100% SQL (`MAA-01`):** Trong tab **`✨ Hỏi đáp AI`**, bấm nút **`📊 Hỏi Công nợ & Yêu cầu mới (MAA-01)`** (hoặc tự gõ câu hỏi số liệu) → AI gọi thẳng `/api/v1/metrics/{id}`, **100% số liệu từ SQL thật, LLM không tự cộng trừ**.
3. **Xem Telemetry Giám sát AI (`MAA-05`):** Bấm nút **`📈 2.6 Telemetry Giám sát AI (MAA-05)`** → hiển thị bảng thống kê sống tổng lượt chạy, phản hồi người dùng, độ trễ p95 và lượng token vừa dùng trong chính buổi demo!

### Màn 2.7: Phòng thủ Bảo mật, Kill Switch tức thì, Fail-Closed & Kiểm định 18/18 PASS (`AINFR-02/05/07`) — ~1,5 phút
1. **Chặn Prompt Injection tiếng Việt 100% (`AINFR-02`):**
   - Trong tab **`✨ Hỏi đáp AI`**, bấm **`🛡️ 2.7 Chặn Prompt Injection Tiếng Việt`** → trả ngay: **`Yêu cầu bị từ chối vì có dấu hiệu vượt quyền hoặc can thiệp chỉ dẫn hệ thống.`** (`safety_blocked=True`).
2. **Chứng minh chất lượng định lượng toàn bộ 18/18 chức năng AI ngay trên Web:**
   - Bấm nút **`🏆 2.7 Kiểm định Định lượng 18/18 PASS (Holdout)`** → chạy trực tiếp bộ kiểm định `holdout` và hiển thị bảng kết quả **18/18 PASS** kèm ngưỡng chuẩn & độ trễ từng chức năng ngay trên trình duyệt!
3. **Kill Switch tức thì (`AINFR-07`):**
   - Đăng nhập `uat_adm` (hoặc mở tab Ẩn danh) tại `/internal/admin/feature-flags` → bấm nút đỏ **`🛑 Kill Switch (Tắt AI)`**.
   - F5 trang `/internal/` của `uat_mgr` → toàn bộ khung AI & nút ✨ biến mất tức thì, phần mềm lõi quay về trạng thái Giai đoạn 1 sạch sẽ.
4. **Fail-Closed khi dịch vụ AI bị sập (`AINFR-07`):**
   - Bấm lại **`✨ Bật toàn bộ AI Giai đoạn 2`**, sau đó sang **Terminal 2** nhấn `Ctrl + C` để **tắt hẳn AI Gateway (cổng `8100`)**.
   - F5 `/internal/` của `uat_mgr` → khung AI hạ cấp an toàn thành **`"AI không khả dụng."`** ngay lập tức trong khi **toàn bộ phần mềm lõi Giai đoạn 1 vẫn hoạt động bình thường 100%**. *(Bật lại Terminal 2 sau khi trình diễn xong.)*

---

## PHẦN 3: TỔNG KẾT BEFORE vs AFTER & PHƯƠNG ÁN DỰ PHÒNG

### 3.1. Bảng đối chiếu nhanh Sự vượt trội: Giai đoạn 1 (Before) vs Giai đoạn 2 (After)

| Phân hệ / Vai trò | Trước khi có AI — Giai đoạn 1 (Before) | Sau khi bật AI — Giai đoạn 2 (After) | Giá trị vượt trội & Bảo đảm an toàn |
|---|---|---|---|
| **Tiếp nhận (`SAL`)** | Đọc tay tin nhắn lộn xộn, tự rà trùng khách/yêu cầu, tự đối chiếu 6 trường thiếu (`D-17`) và tự soạn câu hỏi | `SRI-01..05` + `WAA-01` tự chuẩn hóa, báo trùng lặp, phân loại ưu tiên, sinh câu hỏi đúng trường thiếu & tạo nháp `pending_action` A1 | Rút thời gian xử lý từ vài phút xuống **< 1 giây**; **che PII (`D-35`)** & giữ 100% mã/biển số; người dùng vẫn giữ quyền duyệt cuối |
| **Tra cứu SOP (`SAL`/`DSP`/`WHS`)** | Tự tìm tệp quy trình trong thư mục; dễ nhầm bản `POL-TRN-001 v1.0` đã hết hiệu lực | `OKA-01`, `OKA-02`, `OKA-04` trả lời kèm trích dẫn `[DOC § v2.0]`, tự loại `SUPERSEDED`, giải thích hành động hợp lệ của hồ sơ | **0% trích dẫn bản cũ**; **0% rò rỉ tài liệu nội bộ** sang vai trò `PUBLIC` |
| **Chứng từ & Sự cố (`DSP`)** | Tự đối chiếu tải trọng/odo bằng mắt; tự soạn biên bản & email khi xe gặp sự cố (rủi ro lỡ lời hứa bồi thường) | `IDP-02`, `IDP-04`, `WAA-02` tự bắt lỗi quá tải/odo giật lùi, tóm tắt theo `TPL-TRN-001`, tạo nháp thông báo có **Anti-Liability Guard** | Bắt sai lệch trước khi duyệt; **chặn 100% cam kết bồi thường trái thẩm quyền** |
| **Kho & Công nợ (`WHS`/`FIN`)** | Sổ cái & khóa chống thu vượt rất chặt ở DB, nhưng khó tự phát hiện phiếu ghi lùi > 48h hay ca quay đầu < 60 phút | `PAD-04`, `PAD-05`, `WAA-05` quét bất thường đa module và đối soát toàn bộ 6 bất biến `I-1..I-6` cuối ngày | Phát hiện rủi ro sớm trước khi vỡ lịch `BR-09` hoặc tồn đọng công nợ quá hạn |
| **Điều hành (`MGR`/`ADM`)** | Mở nhiều màn hình để tự ghép báo cáo sáng; không có giao diện hỏi đáp nhanh | `MAA-02` nạp bản tin sáng trực tiếp trên `/internal/`; `MAA-01` hỏi đáp số liệu 100% từ `/api/v1/metrics`; `MAA-05` giám sát chất lượng | **0% ảo giác con số** (SQL thật); **Kill Switch tức thì** & **Fail-Closed trong 3 giây** nếu AI lỗi |

### 3.2. Kịch bản rút gọn 10 phút (nếu hội đồng giới hạn thời gian)
Nếu chỉ có **10 phút**, giữ nguyên mạch **Before → After** với 5 điểm chạm đắt giá nhất:
1. *(2 phút — GĐ 1)* Công khai `/request` → `/track` (`BR-18`) + `GET /api/v1/requests/1/completeness` (`D-17`) + `GET /api/v1/bookings` (`EXCLUDE USING gist`).
2. *(1,5 phút — GĐ 1)* `/internal/` dưới tài khoản `uat_mgr` (`ai.enabled = false`) + `GET /api/v1/orders/3` (chống thu vượt) + `scripts/restore_check.py` (6 bất biến `I-1..I-6`).
3. *(2,5 phút — Bật GĐ 2)* Chạy lệnh bật cờ AI → mở `/ui/ai/slot/request.detail.assist?entity_id=1` + chạy script `SRI-01..05` (che PII) & `OKA-01` (tự loại `v1.0 SUPERSEDED` + chặn `PUBLIC`).
4. *(2 phút — GĐ 2)* F5 `/internal/` (`uat_mgr`) cho thấy khung **`dashboard.brief` (`MAA-02`)** bật lên trực tiếp + chạy `PAD-04`/`PAD-05` + `IDP-04` (Anti-Liability Guard).
5. *(2 phút — Bảo mật & Định lượng)* Prompt Injection block + tắt Terminal 2 chứng minh **Fail-Closed** + chạy `python -m ai_enhancement.eval run --requirement ALL --split holdout --backend rule` (**18/18 PASS**).

### 3.3. Phương án dự phòng sự cố khi bảo vệ
- **Mất Wi-Fi / hết quota Gemini API:** Toàn bộ hệ thống mặc định chạy **`LLM_BACKEND=rule` offline 100%** (tất cả 18 chức năng, giao diện slot, RAG, Eval CLI đều hoạt động mượt không cần Internet). Nếu đang bật `gemini` mà bị lỗi mạng/429, `LLMClient` tự động hạ cấp qua chuỗi Fallback & Circuit Breaker mà không crash.
- **Trình duyệt bị cache session khi đổi vai trò (`uat_sal` → `uat_dsp` → `uat_mgr`):** Dùng nút **Đăng xuất** tại `/internal/` hoặc mở **2 cửa sổ trình duyệt** (1 cửa sổ thường cho `uat_mgr`/`uat_sal`, 1 cửa sổ Ẩn danh cho `uat_adm` bật/tắt Feature Flags & cổng công khai).
- **Lỡ làm bẩn dữ liệu khi thử nghiệm trước giờ bảo vệ:** Chạy lại nhanh 2 lệnh sau để đưa DB về trạng thái UAT sạch bóng:
  ```powershell
  .\.venv\Scripts\alembic.exe downgrade base
  .\.venv\Scripts\alembic.exe upgrade head
  .\.venv\Scripts\python.exe scripts\seed_uat.py
  .\.venv\Scripts\python.exe scripts\restore_check.py
  ```
