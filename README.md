# AIBotManh — Personal AI OS

Workspace AI cá nhân, lấy **VIMICRO** làm dự án đầu tiên, ưu tiên SEO, Content, Research và Memory. Runtime local đã có owner và project reader/editor credentials, durable queue/worker, lease/cancel/pause, budget reservation, versioned drafts/approval, Knowledge ingestion/version/FTS/owner verification và dashboard dùng dữ liệu thật. Nguồn phát triển chính: [MASTER_TASKS](docs/MASTER_TASKS.md), [SYSTEM_BLUEPRINT](docs/SYSTEM_BLUEPRINT.md), [SYSTEM_SIMULATION](docs/SYSTEM_SIMULATION.md), [UI_SPECIFICATION](docs/UI_SPECIFICATION.md).

Manager hiện resolve project và tạo task; registry giới hạn capabilities, mỗi job draft chạy một text adapter. Chưa có LLM Multi-Agent DAG planner, web research, pgvector, SEO metrics, Skills, scheduler hoặc Continuous Learning. Không có dữ liệu hiệu quả SEO/nghiên cứu VIMICRO thật được tạo để giả hoàn thành.

Đã bổ sung **Coding agent**: tab Lập trình dành cho owner, giao việc qua GitHub runner riêng, kiểm thử và tạo nhánh/Draft PR để review, không tự merge/deploy. Có lựa chọn Vilao (mặc định) hoặc OpenAI, skill riêng được review và quota/idempotency; chưa nghiệm thu lần chạy coding thật khi chưa cấu hình key/model. Xem [hướng dẫn cấu hình và giới hạn](docs/CODING_AGENT.md). Skills promotion/sandbox tổng quát vẫn chưa hoàn thành.

## Chạy trên máy hiện tại

Muốn mở nhanh bản test local bằng cửa sổ launcher, database riêng (`data/local-test/workspace.db`) và hướng dẫn thao tác từng bước, dùng `start-test.cmd` trên Windows (hoặc `.\.venv\Scripts\python.exe scripts/start_local.py`) hoặc `start-test.command` trên macOS (hoặc `.venv/bin/python scripts/start_local.py`) và xem [Hướng dẫn bản test local](docs/LOCAL_TEST.md).

Sau khi cập nhật mã nguồn từ `main`, đóng launcher đang chạy rồi mở lại từ thư mục repo. Trong
dashboard, mở [Cấu hình AI](docs/AI_CONNECTIONS.md), [luồng Agent và Local Bridge](docs/SYSTEM_INTEGRATION.md)
hoặc [OpenClaw Gateway](docs/OPENCLAW_INTEGRATION.md) để thiết lập theo dự án.

Đã kiểm thử trên **Windows AMD64 (Python 3.14.0)** và **macOS ARM64 / Apple Silicon (Python 3.14.10)**. Lock có wheel `pydantic_core` theo từng nền tảng: `requirements.txt` / `requirements-dev.txt` cho Windows AMD64, `requirements-macos.txt` / `requirements-dev-macos.txt` cho macOS ARM64, và `requirements-linux.lock.txt` cho Linux x86_64; môi trường khác phải tạo và kiểm tra lock tương ứng trước khi cài. Không cần kích hoạt virtualenv hay đổi ExecutionPolicy.

### Windows (PowerShell)

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip --isolated install --index-url https://pypi.org/simple -r requirements.txt
$env:APP_TOKEN = & .\.venv\Scripts\python.exe -c "import secrets; print(secrets.token_urlsafe(32))"
.\.venv\Scripts\python.exe -m uvicorn app:app --host 127.0.0.1 --port 8000
```

### macOS ARM64 (zsh / Terminal, Python 3.14)

```zsh
python3.14 -m venv .venv
.venv/bin/python -m pip --isolated install --index-url https://pypi.org/simple -r requirements-macos.txt
export APP_TOKEN="$(.venv/bin/python -c 'import secrets; print(secrets.token_urlsafe(32))')"
.venv/bin/python -m uvicorn app:app --host 127.0.0.1 --port 8000
```

> Lưu ý macOS: `/usr/bin/python3` mặc định của Apple (Python 3.9) không đáp ứng yêu cầu Python >= 3.10 và bộ wheel 3.14 đã review; dùng Python 3.14 riêng cho `.venv`. Hoặc mở nhanh bản test local bằng `./start-test.command` sau khi cài `.venv`.

Mở `http://127.0.0.1:8000`, nhập giá trị `APP_TOKEN` từ shell của bạn. Token phải có ít nhất 32 byte và nên được sinh ngẫu nhiên như trên. Không đưa token vào Git, URL, ảnh chụp hay log. Server không tự đọc `.env`; [.env.example](.env.example) chỉ liệt kê các biến cấu hình.

Muốn tạo bản nháp thật, cấu hình provider trong cùng shell **trước khi khởi động server**, dùng secret do bạn quản lý:

```powershell
$env:LLM_PROVIDER = 'openai'
# Đặt LLM_MODEL và LLM_API_KEY bằng cấu hình riêng; không ghi khóa vào repository.
```

Hoặc đặt `LLM_PROVIDER=openai-compatible`, `LLM_BASE_URL` tới endpoint đã tin cậy và có đường dẫn phiên bản, `LLM_MODEL`, `LLM_API_KEY`. Chỉ chấp nhận HTTPS từ xa hoặc HTTP trên loopback/localhost; máy chủ local có thể không cần key. `OPENAI_MODEL` và `OPENAI_API_KEY` vẫn là fallback khi provider là `openai`. Không tự chuyển sang provider khác hay tự retry request tính phí. Adapter generic chỉ hỗ trợ giao thức Chat Completions, chưa hỗ trợ native API của mọi nhà cung cấp.

`DB_PATH` mặc định là `data/workspace.db`, được tính từ thư mục repository. Database chỉ khởi tạo khi server startup. Bản nâng cấp schema SQLite giữ dữ liệu cũ; sao lưu riêng trước khi nâng cấp trên dữ liệu thật. Chỉ bind `127.0.0.1`. Thư mục này nằm trong OneDrive: cấu hình nơi lưu database và backup riêng phù hợp dữ liệu cá nhân; `.gitignore` không kiểm soát đồng bộ OneDrive.

Khi chạy với PostgreSQL, dùng `AIBOTMANH_DATABASE_URL` cho API và worker.
[Chuẩn bị database và chuyển dữ liệu SQLite](docs/POSTGRESQL.md)

## Kiểm thử và bằng chứng

```powershell
.\.venv\Scripts\python.exe -m pip --isolated install --index-url https://pypi.org/simple -r requirements-dev.txt
.\.venv\Scripts\python.exe scripts/run_checks.py
.\.venv\Scripts\python.exe scripts/smoke_http.py
.\.venv\Scripts\python.exe -m pip check
.\.venv\Scripts\python.exe scripts/check_repository.py
node scripts/browser_smoke.cjs
```

Trên macOS ARM64 dùng `requirements-dev-macos.txt` và `.venv/bin/python`:

```zsh
.venv/bin/python -m pip --isolated install --index-url https://pypi.org/simple -r requirements-dev-macos.txt
.venv/bin/python scripts/run_checks.py
.venv/bin/python scripts/smoke_http.py
.venv/bin/python -m pip check
.venv/bin/python scripts/check_repository.py
node scripts/browser_smoke.cjs
```

Regression dùng database tạm, provider mock và HTTP server loopback. HTTP smoke chạy Uvicorn thật. Browser smoke dùng Edge/Chrome cài sẵn, profile/DB riêng và model fixture được gắn nhãn; không tự cài browser hoặc dùng profile cá nhân. Chúng kiểm phần mềm, không chứng minh AI quality. Xem [báo cáo kiểm thử](docs/TEST_REPORT.md), [tiến độ](PROGRESS.md) và [checklist chính thức](docs/MASTER_TASKS.md). [CI/Docker](docs/CI_SETUP.md) ghi rõ các bước còn blocked.

## Hành vi cần biết

- `research`, `seo`, `content`, `qa` có capability text draft; `design` chưa có image adapter nên bị chặn, không trả ảnh giả.
- Duyệt yêu cầu đúng artifact_version_id, gắn hash/action/destination/expiry. Draft acceptance chỉ chuyển `approved`, không đăng bài hoặc tự học.
- Enqueue qua task detail hoặc API có Idempotency-Key; chạy worker trong process có cùng DB/model config: `.\.venv\Scripts\python.exe scripts/worker.py`. Hoặc owner dùng nút Xử lý một job. Queue/worker tồn tại thật, chưa distributed deployment.
- Pause/cancel và quyền tool được kiểm server-side; budget mặc định 100 requests/200000 output token vòng đời project, có thể đổi bởi owner. Unknown usage giữ upper bound; currency cost chưa priced không ghi 0 giả.
- Nhiệm vụ `running` quá 300 giây hoặc nhiệm vụ cũ không có timestamp có thể phục hồi thủ công về `failed`. Sau đó người dùng quyết định chạy lại; kết quả cũ trả muộn bị loại bỏ.
- API project data/actions yêu cầu project_id và authorization. APP_TOKEN là owner toàn workspace; owner cấp reader/editor token theo project qua credential API, chỉ lưu hash và có revoke. Chưa PostgreSQL RLS hoặc enterprise identity.
- Danh sách có limit 1–100/offset; dashboard phân trang tasks/Memory/logs. Context ưu tiên Knowledge đã owner xác nhận, còn hạn, có version/hash/excerpt; Memory thủ công vẫn unverified (tối đa 20/200 mục theo keyword). Tổng source text 16000 UTF8 byte; 10 review gần nhất. Xem [Knowledge runtime](docs/KNOWLEDGE.md); source URL nhập vẫn provided_not_fetched, không giả crawl.
- `/health` chỉ kiểm tra liveness. Không có API key thì gọi chạy AI trả `503`, không tạo thành công giả.

[Mục lục kỹ thuật](docs/README.md) · [Hướng dẫn Codex](AGENTS.md) · [Audit](docs/AUDIT.md) · [Kiến trúc](docs/ARCHITECTURE.md)
