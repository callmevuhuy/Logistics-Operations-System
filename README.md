# Hệ Thống Quản Lý Vận Hành Logistics (Logistics Operations System)

> **Ngữ cảnh dự án:** Dự án học thuật xây dựng hệ thống quản lý vận hành nội bộ kết hợp cổng thông tin công khai cho một doanh nghiệp Logistics (đơn vị tiền tệ **VNĐ nguyên**, múi giờ **Asia/Ho_Chi_Minh**), chia làm 2 giai đoạn tách biệt:
> - **Giai đoạn 1 (Phase 1 + Phase 1.1 — ĐÃ HOÀN THÀNH 100%):** Phần mềm vận hành lõi độc lập, không chứa thư viện AI/LLM, nhưng đã tích hợp đầy đủ các cổng kết nối (hooks `H-01..H-09`) cho Giai đoạn 2.
> - **Giai đoạn 2 (Stage 2 — ĐÃ HOÀN THÀNH 18/18 CHỨC NĂNG AI, tag `stage2-v1.0.0`):** Dịch vụ tăng cường AI độc lập (`ai_enhancement/`, `.venv` riêng) bổ sung **18/28 chức năng AI** theo chế độ **Dual-Backend (`gemini` + `rule` offline)**, chỉ hoạt động ở mức tự động hóa **A0/A1** (không bao giờ ghi trực tiếp vào CSDL Phase 1).

---

## 1. Tổng quan nghiệp vụ & Trạng thái dự án

### Phạm vi nghiệp vụ cốt lõi (Phase 1)
Hệ thống quản lý trọn vòng đời **Yêu cầu dịch vụ → Báo giá (PDF) → Đơn hàng xác nhận → Thực thi vận hành → Theo dõi thu tiền thủ công** cho 3 dịch vụ:
1. **Vận tải hàng hóa (`TRANSPORT`):** Điều phối xe & tài xế, ghi nhận các mốc thực tế (lấy hàng/giao hàng/hoàn tất), xử lý sự cố và gia hạn lịch.
2. **Cho thuê xe tải không tài xế (`RENTAL`):** Giữ lịch xe dùng chung với vận tải, đổi xe, biên bản giao/nhận xe kèm số công-tơ-mét và chứng từ đính kèm bắt buộc.
3. **Kho trung chuyển (`WAREHOUSE`):** Quản lý lô hàng, sổ cái phiếu nhập/xuất (`POSTED` bất biến), xuất kho liên kết chuyến vận tải, phiếu điều chỉnh tồn kho do Quản lý duyệt và đóng lô.

### Phân quyền 7 vai trò (RBAC cưỡng chế phía Backend)
| Mã | Vai trò | Phạm vi chính |
|---|---|---|
| `GST` | Khách công khai | Xem trang dịch vụ CMS, gửi yêu cầu dịch vụ, tra cứu bằng mã + token bí mật |
| `SAL` | Kinh doanh (Sales) | Quản lý khách hàng, tiếp nhận/làm rõ yêu cầu, tạo/gửi báo giá, ghi nhận phản hồi, đề xuất phụ phí/hủy đơn |
| `DSP` | Điều phối (Dispatch) | Quản lý đội xe/tài xế, lịch dùng chung (`resource_bookings`), vận tải (`TRANSPORT`) & cho thuê (`RENTAL`) |
| `WHS` | Thủ kho (Warehouse) | Quản lý lô kho, ghi nhận phiếu nhập/xuất, đề xuất điều chỉnh tồn kho, xem chuyến vận tải lấy hàng tại kho |
| `FIN` | Tài chính (Finance) | Ghi nhận thanh toán, đảo bút toán (reversal), theo dõi công nợ & lịch sử gia hạn hạn thanh toán |
| `MGR` | Quản lý (Manager) | Duyệt phụ phí, duyệt hủy đơn, duyệt điều chỉnh kho, xem toàn bộ audit log & báo cáo điều hành |
| `ADM` | Quản trị (Admin) | Quản lý tài khoản/vai trò, danh mục chuẩn, trang CMS, service credentials, feature flags & audit cấu hình |

### Trạng thái hiện tại
- **Phase 1 (`M0 → M10`, tag `phase1-v1.0.0`):** Hoàn thành **40/40 user stories** trong SRS, 3 kịch bản E2E (`E2E-01..03`), 24 ca kiểm thử âm (`NEG-01..24`), 12 NFRs.
- **Cơ sở dữ liệu (PostgreSQL 16, ERD v2.1 + migration `0001..0012`):** 50 bảng, 32 DB triggers, 10 views (7 view vận hành + 3 view ẩn danh `ai_export_*` cho `H-07`), ràng buộc chống trùng lịch `EXCLUDE USING gist`, phân quyền tối thiểu 3 role (`logistics_app`, `app_rw`, `app_ro_analytics`).
- **Phase 1.1 (Sẵn sàng Stage 2 — Đã hoàn thành):** Đã bổ sung đầy đủ `GET /api/v1/attachments` + `/download` (kiểm quyền theo đối tượng sở hữu + `read:attachments`), `GET /api/v1/bookings`, các route `/requests/{id}/completeness`, `/requests/{id}/timeline`, `/orders/{id}/timeline`, `/api/v1/feature-flags`, sự kiện `surcharge.proposed` & `attachment.added`, và router proxy UI AI thuần HTTP (`H-09`: `GET /ui/ai/slot/{slot}`, `POST /ui/ai/feedback`, kiểm flag trước khi gọi gateway, fail-closed 3s và lọc XSS bằng `nh3`).

---

## 2. Kiến trúc công nghệ & Cấu trúc thư mục

- **Backend:** Python 3.12 · FastAPI (sync) · SQLAlchemy 2.x · Alembic · Pydantic v2
- **Database:** PostgreSQL 16 (bắt buộc cho `btree_gist` exclusion constraints, row locks, triggers)
- **Web UI:** Jinja2 + HTMX · `nh3` (lọc HTML/XSS) · ReportLab (xuất PDF báo giá hỗ trợ Unicode tiếng Việt)
- **Bảo mật:** `argon2-cffi` (băm mật khẩu), `PyJWT` (delegation token 60s), `cryptography` (mã hóa AES-GCM secret idempotency), session phía server có idle timeout 30 phút & khóa tài khoản sau 5 lần sai/15 phút.
- **Kiểm thử & Chất lượng:** `pytest`, `httpx`, `Faker`, `ruff`, `mypy --strict`.

```text
├── app/
│   ├── core/            # config, db, security, errors, idempotency, audit/outbox, clock, permissions, files
│   ├── modules/         # auth, admin, catalogs, customers, requests, quotes, orders, surcharges,
│   │                    # payments, resources, transport, rental, warehouse, public_site, dashboard,
│   │                    # exports, attachments, ai_proxy (pure HTTP proxy H-09)
│   └── web/             # templates Jinja2 + static assets
├── ai_enhancement/      # Dịch vụ Stage 2 độc lập (.venv riêng): gateway, rag, intake, agents, documents, anomaly, analytics, eval, tests
├── migrations/          # Alembic revisions (0001..0012) + migrations/sql/ (functions, triggers, views, grants)
├── scripts/             # seed_uat.py, seed_perf.py, backup.sh, restore_check.py
├── tests/               # unit/, integration/, db/, concurrency/, e2e/, negative/, security/, perf/
├── presentation/        # Slide thuyết trình (.pptx) & ghi chú người thuyết trình (SPEAKER_NOTES.md)
├── docs/                # Toàn bộ tài liệu phân tích, SRS, ERD, quyết định, lộ trình Phase 1 & Stage 2
├── PROJECT_REPORT.md    # Báo cáo tổng kết đồ án chi tiết (Phase 1 + Stage 2)
├── DEMO_SCRIPT.md       # Kịch bản tái lập & demo Before vs After 100% trên Web UI từ A-Z
├── DEFERRED_AI_FEATURES_REPORT.md  # Báo cáo tổng hợp 10 chức năng AI bị hoãn (DEFERRED) & lý do
├── Dockerfile           # Container chạy ứng dụng Phase 1
├── docker-compose.yml   # Chạy nhanh PostgreSQL 16 + App
└── HANDOFF.md           # Trạng thái ngắn gọn nhất của dự án (≤1 trang)
```

---

## 3. Hướng dẫn tái lập dự án từ đầu (cho người thứ 3)

### Yêu cầu môi trường
- **Python 3.12+**
- **PostgreSQL 16+** (đã cài đặt và đang chạy dịch vụ)
- **Git**

### Bước 1: Clone mã nguồn và tạo môi trường ảo Python

**Windows (PowerShell):**
```powershell
git clone https://github.com/callmevuhuy/Logistics-Operations-System.git
cd Logistics-Operations-System
python -m venv .venv
Set-ExecutionPolicy -Scope Process -ExecutionPolicy RemoteSigned
.\.venv\Scripts\Activate.ps1
pip install --upgrade pip
pip install -e ".[dev]"
```

**Linux / macOS:**
```bash
git clone https://github.com/callmevuhuy/Logistics-Operations-System.git
cd Logistics-Operations-System
python3.12 -m venv .venv
source .venv/bin/activate
pip install --upgrade pip
pip install -e ".[dev]"
```

### Bước 2: Khởi tạo 2 cơ sở dữ liệu và 3 role PostgreSQL 16

Kết nối PostgreSQL bằng tài khoản quản trị (`postgres`) và chạy đoạn SQL sau (đổi mật khẩu theo máy của bạn):

```sql
-- 1. Tạo 3 role theo nguyên tắc quyền tối thiểu (D-43)
CREATE ROLE logistics_app LOGIN PASSWORD '123';
CREATE ROLE app_rw LOGIN PASSWORD '123';
CREATE ROLE app_ro_analytics LOGIN PASSWORD '123';

-- 2. Tạo 2 database: chạy ứng dụng & chạy test
CREATE DATABASE logistics_ops OWNER logistics_app;
CREATE DATABASE logistics_ops_test OWNER logistics_app;

-- 3. Bật extension btree_gist trên cả 2 DB (bắt buộc cho ràng buộc chống trùng lịch)
\c logistics_ops
CREATE EXTENSION IF NOT EXISTS btree_gist;

\c logistics_ops_test
CREATE EXTENSION IF NOT EXISTS btree_gist;
```

### Bước 3: Cấu hình file `.env`

Sao chép file mẫu và điền thông tin DB cùng các khóa bí mật ngẫu nhiên (**không commit `.env` lên Git**):

```powershell
Copy-Item .env.example .env
```

Sinh nhanh các khóa bí mật hợp lệ bằng Python:
```powershell
python -c "import secrets, base64; print('SECRET_KEY=' + secrets.token_urlsafe(32)); print('IDEMPOTENCY_SECRET_KEY=' + base64.urlsafe_b64encode(secrets.token_bytes(32)).decode()); print('DELEGATION_JWT_SECRET=' + secrets.token_urlsafe(32))"
```

Cập nhật các chuỗi kết nối DB trong `.env` khớp với Bước 2:
```env
DATABASE_URL=postgresql+psycopg://app_rw:123@localhost:5432/logistics_ops
MIGRATION_DATABASE_URL=postgresql+psycopg://logistics_app:123@localhost:5432/logistics_ops
ANALYTICS_DATABASE_URL=postgresql+psycopg://app_ro_analytics:123@localhost:5432/logistics_ops

TEST_DATABASE_URL=postgresql+psycopg://app_rw:123@localhost:5432/logistics_ops_test
TEST_MIGRATION_DATABASE_URL=postgresql+psycopg://logistics_app:123@localhost:5432/logistics_ops_test
TEST_ANALYTICS_DATABASE_URL=postgresql+psycopg://app_ro_analytics:123@localhost:5432/logistics_ops_test
```

### Bước 4: Chạy Alembic migration & nạp dữ liệu mẫu UAT

```powershell
# Chạy migration cho DB chính (Alembic tự dùng MIGRATION_DATABASE_URL)
alembic upgrade head

# Nạp dữ liệu mẫu UAT tổng hợp (tài khoản mẫu, danh mục, CMS, đơn hàng, chuyến xe, kho, thanh toán)
python scripts/seed_uat.py

# Kiểm tra toàn vẹn 6 bất biến dữ liệu I-1..I-6 trên DB chính
python scripts/restore_check.py
```

**Tài khoản mẫu sau khi chạy `scripts/seed_uat.py`** *(chỉ dùng cho demo/học thuật cục bộ, mật khẩu mặc định: `UatPass@2026!`)*:
- `uat_adm` (`ADM`) · `uat_mgr` (`MGR`) · `uat_sal` (`SAL`) · `uat_dsp` (`DSP`) · `uat_whs` (`WHS`) · `uat_fin` (`FIN`) · `uat_dual` (`SAL+DSP`) · `uat_locked` (bị khóa)

### Bước 5: Khởi chạy ứng dụng

```powershell
uvicorn app.main:app --host 127.0.0.1 --port 8000 --reload
```

**Các đường dẫn chính sau khi chạy:**
- Trang công khai & gửi yêu cầu dịch vụ: `http://127.0.0.1:8000/`
- Cổng đăng nhập nội bộ: `http://127.0.0.1:8000/internal/login`
- Tài liệu OpenAPI (Swagger UI): `http://127.0.0.1:8000/api/v1/docs`
- Health / Readiness checks: `http://127.0.0.1:8000/healthz` và `http://127.0.0.1:8000/readyz`

### Tùy chọn chạy nhanh bằng Docker Compose
```powershell
docker compose up --build
```
*(Xem chi tiết cấu hình triển khai, sao lưu & phục hồi tại [docs/runbook.md](docs/runbook.md).)*

---

## 4. Bộ lệnh kiểm thử & xác minh chất lượng

Trước khi chạy `tests/db` hoặc `pytest`, đảm bảo DB test (`logistics_ops_test`) đã được migrate (conftest tự migrate hoặc chạy thủ công bằng `MIGRATION_DATABASE_URL=...`).

```powershell
# 1. Lint, format và static type checking (strict mypy)
ruff format --check .
ruff check .
mypy app scripts

# 2. Bộ test chính (unit + integration + negative + security)
pytest -q

# 3. Bộ test ràng buộc/trigger/quyền PostgreSQL (chạy dưới role app_rw)
pytest -q tests/db

# 4. Bộ test tranh chấp đồng thời & idempotency trên PostgreSQL thật (NFR-05)
pytest -q tests/concurrency

# 5. Bộ test End-to-End 3 dịch vụ & kiểm thử hiệu năng
pytest -q tests/e2e
pytest -q tests/perf

# 6. Kiểm tra nâng/hạ migration Alembic
alembic upgrade head
alembic downgrade -1
alembic upgrade head
```

---

## 5. Giai đoạn 2 (Stage 2 — AI Enhancement — ĐÃ TRIỂN KHAI HOÀN CHỈNH 18/18)

Giai đoạn 2 được triển khai tách biệt hoàn toàn trong gói độc lập `ai_enhancement/` (có môi trường ảo riêng `ai_enhancement/.venv` để Phase 1 không chứa bất kỳ thư viện AI/LLM nào) và kết nối với Phase 1 qua hợp đồng chuẩn tại [docs/12_AI_INTEGRATION_CONTRACT.md](docs/12_AI_INTEGRATION_CONTRACT.md):

- **Phạm vi đã triển khai (`D-45`, `D-52` — 18/28 chức năng AI ở trạng thái `IN_EVAL` — academic prototype, giới hạn `Q-18` dữ liệu tổng hợp & holdout viết tay):**
  - *Tiếp nhận thông minh (`SRI-01..05`):* Chuẩn hóa bảo toàn định danh, phát hiện trùng lặp, phân loại dịch vụ/ý định/ưu tiên (`D-40`), trích xuất thực thể tiếng Việt cục bộ (`D-35`), sinh câu hỏi làm rõ theo `/completeness`.
  - *Trợ lý tri thức & SOP (`OKA-01, OKA-02, OKA-04`):* RAG cục bộ phân mảnh H2 + bundle SHA-256 + rollback nóng (`active_index.json`), lọc quyền `public/staff/mgr_admin`, giải xung đột `ACTIVE`/`SUPERSEDED`, trích dẫn `[DOC_ID §SECTION vX.Y]`, từ chối trung thực khi thiếu căn cứ.
  - *Kiểm tra chứng từ & bảng kê (`IDP-02, IDP-04`):* Đối chiếu cân nặng/tải trọng/odometer/chứng từ PDF và tóm tắt sự cố chống tự nhận trách nhiệm pháp lý.
  - *Cảnh báo bất thường (`PAD-04, PAD-05`):* Bắt lệch tồn kho `I-1`, nhập trễ, điều chỉnh cao, lịch xe sát giờ (`BR-09`), đơn hoàn tất còn nợ quá hạn.
  - *Agent quy trình có kiểm soát (`WAA-01, WAA-02, WAA-05`):* Orchestrator giới hạn bước/retry + JSON Schema & RBAC Dispatcher + luồng nháp A1 `pending_action` (con người xác nhận cuối qua Phase 1 API với `Idempotency-Key` & `entry_source=AI_ASSISTED`).
  - *Báo cáo điều hành & giám sát AI (`MAA-01, MAA-02, MAA-05`):* Hỏi đáp phân tích bám 100% số liệu từ `/api/v1/metrics/{id}`, báo cáo đầu ngày theo vai trò, watermark consumer cho `outbox_events`, và bảng điều khiển `MAA-05` theo dõi chất lượng/độ trễ/token/cảnh báo.
- **Chế độ Dual-Backend học thuật (`D-46`, `D-47`, `D-49`):** Hỗ trợ cả **Gemini Developer API** (mặc định **`gemini-4-hydrogen`**, tự động failover sang `gemini-2.5-flash`/`gemini-2.5-flash-lite` với đủ 6 lớp bảo vệ: tắt retry ẩn SDK, chuyển đổi OpenAPI Schema + fallback plain-JSON, `ThinkingConfig` theo dòng model, auto-discovery + multi-hop failover 404/503/504, che khóa `AIza...`, Round-1 safety gate) và **chế độ `rule` offline deterministic** (mặc định, chạy 100% không cần mạng/API key).
- **Giao diện trình diễn Web trực quan (100% trên trình duyệt):** Cổng nội bộ `/internal/` hiển thị tên vai trò tự nhiên (`Admin`, `Manager`, `Sales`, `Dispatcher`, `Warehouse`, `Finance`), chia tab nghiệp vụ theo đúng quyền hạn, kèm công tắc **1-Click Bật AI / Kill Switch** cho Admin và **Bảng trình diễn 8 kịch bản AI Giai đoạn 2** (bao gồm kiểm định 18/18 PASS trực tiếp trên Web).

### Chạy dịch vụ & kiểm thử Stage 2 (`ai_enhancement/`)

```powershell
# 1. Tạo virtualenv riêng cho Stage 2 (chạy 1 lần)
python -m venv ai_enhancement\.venv
.\ai_enhancement\.venv\Scripts\pip install -e "ai_enhancement[dev]"

# 2. Chạy AI Gateway (tùy chọn bật Gemini bằng biến AI_LLM_BACKEND=gemini và GEMINI_API_KEY)
.\ai_enhancement\.venv\Scripts\uvicorn ai_enhancement.gateway.app:create_ai_gateway_app --factory --host 127.0.0.1 --port 8100

# 3. Kiểm tra lint, type strict, unit/contract/security tests Stage 2
.\ai_enhancement\.venv\Scripts\ruff check --config ai_enhancement\pyproject.toml ai_enhancement
.\ai_enhancement\.venv\Scripts\mypy --config-file ai_enhancement\pyproject.toml ai_enhancement
.\ai_enhancement\.venv\Scripts\python -m pytest -q ai_enhancement\tests

# 4. Chạy bộ đánh giá tự động 18/18 chức năng (xuất báo cáo & model cards trong ai_enhancement/artifacts/)
.\ai_enhancement\.venv\Scripts\python -m ai_enhancement.eval run --requirement ALL --split test --backend rule
.\ai_enhancement\.venv\Scripts\python -m ai_enhancement.eval run --requirement ALL --split holdout --backend rule
```

---

## 6. Mục lục tài liệu dự án (`docs/`)

| Tài liệu | Nội dung chính |
|---|---|
| [PROJECT_REPORT.md](PROJECT_REPORT.md) | Báo cáo tổng kết đồ án (ý tưởng, kiến trúc, công nghệ, kế thừa, lộ trình & kết quả eval) |
| [DEMO_SCRIPT.md](DEMO_SCRIPT.md) | Hướng dẫn tái lập từ 0 & kịch bản demo Before vs After (100% thao tác trên Web UI) |
| [DEFERRED_AI_FEATURES_REPORT.md](DEFERRED_AI_FEATURES_REPORT.md) | Báo cáo phân tích chi tiết 10/28 chức năng AI bị hoãn (`DEFERRED`) & điều kiện mở khóa |
| [presentation/Logistics_Operations_AI_Presentation.pptx](presentation/Logistics_Operations_AI_Presentation.pptx) | Bộ 14 slide thuyết trình bảo vệ đồ án |
| [presentation/SPEAKER_NOTES.md](presentation/SPEAKER_NOTES.md) | Ghi chú lời thoại thuyết trình từng slide + bộ Q&A hội đồng |
| [HANDOFF.md](HANDOFF.md) | Trạng thái mới nhất của dự án (≤1 trang) |
| [AGENTS.md](AGENTS.md) / [AGENTS_STAGE2.md](AGENTS_STAGE2.md) | Quy tắc kỹ thuật bắt buộc cho Phase 1 và Stage 2 |
| [docs/01_ROADMAP.md](docs/01_ROADMAP.md) | Lộ trình các mốc Phase 1 (`M0 → M10`) |
| [docs/02_ARCHITECTURE.md](docs/02_ARCHITECTURE.md) | Kiến trúc hệ thống & quy ước module |
| [docs/04_BACKLOG_TRACEABILITY.md](docs/04_BACKLOG_TRACEABILITY.md) | Bảng truy vết 40 user stories, E2E, NEG & NFR |
| [docs/06_DECISIONS.md](docs/06_DECISIONS.md) | Nhật ký quyết định thiết kế (`D-01..D-49`) & câu hỏi mở |
| [docs/08_DOMAIN_RULES.md](docs/08_DOMAIN_RULES.md) | Tóm tắt toàn bộ Business Rules (`BR-01..18`) & NFRs |
| [docs/09_ERD_AND_DB_DESIGN.md](docs/09_ERD_AND_DB_DESIGN.md) | Đặc tả CSDL ERD v2.1 (50 bảng, 32 triggers, 10 views, grants) |
| [docs/10_STAGE2_AI_ANALYSIS.md](docs/10_STAGE2_AI_ANALYSIS.md) | Phân tích 28 yêu cầu AI & quyết định chốt 18 chức năng |
| [docs/11_STAGE2_AI_ROADMAP.md](docs/11_STAGE2_AI_ROADMAP.md) | Lộ trình chi tiết Stage 2 (`S0 → S8`), tái sử dụng & Gemini hardening |
| [docs/12_AI_INTEGRATION_CONTRACT.md](docs/12_AI_INTEGRATION_CONTRACT.md) | Hợp đồng tích hợp Phase 1 ↔ Stage 2 (Auth, API, Outbox, UI slots) |
| [docs/13_STAGE2_AI_ARCHITECTURE.md](docs/13_STAGE2_AI_ARCHITECTURE.md) | Kiến trúc Stage 2, vòng đời mô hình, registry & rollback |
| [docs/14_AI_REQUIREMENT_CARDS.md](docs/14_AI_REQUIREMENT_CARDS.md) | Thẻ yêu cầu chi tiết & trạng thái cho 28 chức năng AI |
| [docs/runbook.md](docs/runbook.md) | Sổ tay vận hành, sao lưu, phục hồi & xử lý sự cố |
