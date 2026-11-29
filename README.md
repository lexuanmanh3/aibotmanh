# AIBotManh — Personal AI OS

Workspace AI cá nhân, lấy **VIMICRO** làm dự án đầu tiên, ưu tiên SEO, Content, Research và Memory. Hiện chạy được MVP **một người dùng trên localhost**: quản lý dự án, phân tuyến nhiệm vụ bằng từ khóa, ghi nhớ thủ công, gọi mô hình tạo bản nháp và duyệt/chỉnh sửa bản nháp.

Multi-Agent runtime, nghiên cứu web, pgvector, đo lường SEO, Skills, lịch tự động và Continuous Learning mới ở mức thiết kế. Không có dữ liệu hiệu quả SEO hay kết quả nghiên cứu VIMICRO thực tế được tạo trong đợt khởi tạo.

## Chạy trên máy hiện tại

Đã kiểm thử trên Windows AMD64, Python **3.14.0**. Lock hiện tại chứa wheel `pydantic_core` cho CPython 3.14/Windows AMD64; môi trường khác phải tạo và kiểm tra lock tương ứng trước khi cài. Không cần kích hoạt virtualenv hay đổi ExecutionPolicy.

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip --isolated install --index-url https://pypi.org/simple -r requirements.txt
$env:APP_TOKEN = & .\.venv\Scripts\python.exe -c "import secrets; print(secrets.token_urlsafe(32))"
.\.venv\Scripts\python.exe -m uvicorn app:app --host 127.0.0.1 --port 8000
```

Mở `http://127.0.0.1:8000`, nhập giá trị `APP_TOKEN` từ shell của bạn. Token phải có ít nhất 32 byte và nên được sinh ngẫu nhiên như trên. Không đưa token vào Git, URL, ảnh chụp hay log. Server không tự đọc `.env`; [.env.example](.env.example) chỉ liệt kê các biến cấu hình.

Muốn tạo bản nháp thật, cấu hình provider trong cùng shell **trước khi khởi động server**, dùng secret do bạn quản lý:

```powershell
$env:LLM_PROVIDER = 'openai'
# Đặt LLM_MODEL và LLM_API_KEY bằng cấu hình riêng; không ghi khóa vào repository.
```

Hoặc đặt `LLM_PROVIDER=openai-compatible`, `LLM_BASE_URL` tới endpoint đã tin cậy và có đường dẫn phiên bản, `LLM_MODEL`, `LLM_API_KEY`. Chỉ chấp nhận HTTPS từ xa hoặc HTTP trên loopback/localhost; máy chủ local có thể không cần key. `OPENAI_MODEL` và `OPENAI_API_KEY` vẫn là fallback khi provider là `openai`. Không tự chuyển sang provider khác hay tự retry request tính phí. Adapter generic chỉ hỗ trợ giao thức Chat Completions, chưa hỗ trợ native API của mọi nhà cung cấp.

`DB_PATH` mặc định là `data/workspace.db`, được tính từ thư mục repository. Database chỉ khởi tạo khi server startup. Bản nâng cấp schema SQLite giữ dữ liệu cũ; sao lưu riêng trước khi nâng cấp trên dữ liệu thật. Chỉ bind `127.0.0.1`. Thư mục này nằm trong OneDrive: cấu hình nơi lưu database và backup riêng phù hợp dữ liệu cá nhân; `.gitignore` không kiểm soát đồng bộ OneDrive.

## Kiểm thử và bằng chứng

```powershell
.\.venv\Scripts\python.exe -m pip --isolated install --index-url https://pypi.org/simple -r requirements-dev.txt
.\.venv\Scripts\python.exe scripts/run_checks.py
.\.venv\Scripts\python.exe scripts/smoke_http.py
.\.venv\Scripts\python.exe -m pip check
.\.venv\Scripts\python.exe scripts/check_repository.py
```

Regression dùng database tạm, provider mock và HTTP server loopback của bộ test. Smoke test khởi chạy Uvicorn thật rồi dừng và xóa database test. Chúng xác minh phần mềm, không chứng minh mô hình có năng lực nghiên cứu hoặc tạo nội dung đúng. Xem [báo cáo kiểm thử](docs/TEST_REPORT.md), [tiến độ](PROGRESS.md) và [lộ trình](ROADMAP.md).

## Hành vi cần biết

- `research`, `seo`, `content` hiện là nhãn phân tuyến cho cùng một lời gọi tạo bản nháp; `design` không tạo ảnh.
- Duyệt chỉ chuyển trạng thái sang `approved`; không đăng bài và không tự đưa phản hồi vào Memory.
- Nhiệm vụ `running` quá 300 giây hoặc nhiệm vụ cũ không có timestamp có thể phục hồi thủ công về `failed`. Sau đó người dùng quyết định chạy lại; kết quả cũ trả muộn bị loại bỏ.
- API `run`, `review`, `recover`, `events` yêu cầu query `project_id`. Client V1 gọi chỉ bằng task ID phải cập nhật. Đây là phạm vi thao tác, chưa phải phân quyền nhiều người dùng.
- Danh sách API có `limit` từ 1–100 và `offset`; dashboard có phân trang nhiệm vụ và Memory. Prompt dùng tối đa 20 ghi nhớ gần nhất và 10 lượt review gần nhất.
- `/health` chỉ kiểm tra liveness. Không có API key thì gọi chạy AI trả `503`, không tạo thành công giả.

[Mục lục kỹ thuật](docs/README.md) · [Hướng dẫn Codex](AGENTS.md) · [Audit](docs/AUDIT.md) · [Kiến trúc](docs/ARCHITECTURE.md)
