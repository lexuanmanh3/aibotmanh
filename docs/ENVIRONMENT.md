# Kiểm tra môi trường

Thực hiện 2026-11-30 (Asia/Bangkok), trong sandbox của phiên Codex. Đây là quan sát tại thời điểm kiểm tra, không phải benchmark.

| Hạng mục | Kết quả thực tế |
|---|---|
| Hệ điều hành | Windows AMD64, `.NET OSVersion`: `10.0.26300.0` |
| Shell | Windows PowerShell 5.1, build `26100.9818` |
| CPU | Intel64 Family 6 Model 154 Stepping 4; 12 logical processors; chưa đọc được tên thương mại/số core vật lý |
| RAM | Win32 `GlobalMemoryStatusEx`: 7.68 GiB tổng; 0.82 GiB khả dụng tại lúc đo |
| Ổ chứa repository | `shutil.disk_usage`: 371.46 GiB tổng; 148.75 GiB trống |
| GPU | Chưa xác định; CIM bị từ chối, `nvidia-smi` không có trên PATH; không kết luận máy không có GPU |
| Python | 3.14.0, `Python314/python.exe`; `py -0p` không liệt kê interpreter dù `python` chạy được |
| pip | 25.2; `pip` không trên PATH, dùng `python -m pip` |
| uv | Không tìm thấy trên PATH |
| Node.js / npm | v24.19.0 / 11.17.0; dùng `npm.cmd`, `npm.ps1` bị ExecutionPolicy chặn |
| Git | 2.55.0.windows.4; nhánh `main`; baseline `06080a0`; ban đầu working tree sạch |
| Docker | CLI 28.5.1; daemon không kết nối được qua pipe `docker_engine`; config người dùng không đọc được trong sandbox |
| PostgreSQL | `psql` không trên PATH; chưa xác minh có service PostgreSQL ở ngoài sandbox hay không |
| Secret/cấu hình | `APP_TOKEN`, `OPENAI_API_KEY`, `OPENAI_MODEL`, `LLM_API_KEY`, `LLM_MODEL`, `DATABASE_URL` không được đặt trong process khi kiểm tra; chỉ kiểm tra có/không, không in giá trị |
| Dependency ban đầu | Chưa có FastAPI, Uvicorn, Pydantic, Starlette, HTTPX hoặc test runner ngoài stdlib |
| Dependency sau chuẩn bị | `.venv` riêng; 14 package runtime, 17 package với test; [runtime](reports/dependencies-runtime.json), [dev](reports/dependencies-dev.json) |

`Get-CimInstance` cho OS/CPU/GPU/RAM trả Access denied. RAM và ổ đĩa sau đó được đọc bằng API hệ điều hành/Python không cần nâng quyền. Không thay ExecutionPolicy, không khởi động Docker, không cài PostgreSQL/browser/framework agent, không sửa registry hoặc firewall.

Kết nối PyPI từ sandbox ban đầu bị WinError 10013. Các lệnh đọc metadata/advisory và cài wheel đã kiểm tra chạy qua sandbox escalation được chấp nhận. Không ghi nhận auto-review từ chối. Một số lệnh Git có cảnh báo không đọc được global ignore; không đọc nội dung config hoặc credential để né lỗi.

## Hệ quả triển khai

Máy có ít RAM trống ở thời điểm đo. Giai đoạn hiện tại dùng API + SQLite, một tiến trình và thao tác AI theo yêu cầu. Không khởi động cùng lúc browser crawler, PostgreSQL, n8n, OpenClaw, nhiều worker và local LLM trên máy này mà chưa đo tải. Chưa có benchmark để chọn model local.

P1: đo lại RAM khi giảm ứng dụng nền; chọn một worker nhẹ, crawler tách tiến trình với concurrency 1 ban đầu. Có thể đặt PostgreSQL/crawler trên máy khác sau khi đánh giá chi phí, quyền truy cập và dữ liệu được phép gửi. Đây là phương án thiết kế, chưa provision dịch vụ.

Khi chuyển OS/Python phải tạo lại lock wheel, kiểm tra advisory, chạy migration và test. Không gán khả năng tương thích Linux/Python 3.11 cho lock hiện tại chỉ vì source Python có thể chạy trên các phiên bản đó.

## Môi trường kiểm thử macOS ARM64 (2026-12-02)

| Hạng mục | Kết quả thực tế |
|---|---|
| Hệ điều hành | macOS `26.5.2` (Darwin `25.5.0`, `arm64`) |
| CPU / RAM | Apple M1 (8 cores), 8 GiB RAM |
| Ổ chứa repository | 228 GiB tổng; ~35 GiB khả dụng tại lúc kiểm tra |
| Python hệ thống | `/usr/bin/python3` (Python `3.9.6`, pip `21.2.4`) — không đủ yêu cầu Python >= 3.10 của codebase và wheel lock 3.14 |
| Python triển khai | CPython `3.14.10` (`aarch64-apple-darwin`, xác minh SHA256 chính thức từ `astral-sh/python-build-standalone` release `20261201`) trong user-space; SQLite `3.54.1` có FTS5 và `tkinter` |
| Node.js / npm | `v24.19.0` / `11.17.0` |
| Trình duyệt cài sẵn | Google Chrome `158.0.8127.88` (`/Applications/Google Chrome.app`) |
| Git | `2.50.1 (Apple Git-155)` |
| CLI ngoài (`uv`, `codex`, `gh`, `brew`) | Không có trên PATH; không tự cài script từ web |
| Dependency sau chuẩn bị | `.venv` riêng (Python `3.14.10`); 14 package runtime ([requirements-macos.lock.txt](../requirements-macos.lock.txt), [report](reports/dependencies-macos-runtime.json)) và 17 package dev ([requirements-dev-macos.lock.txt](../requirements-dev-macos.lock.txt), [report](reports/dependencies-macos-dev.json)) đều qua review PyPI SHA256 và OSV |
| Secret/cấu hình | `APP_TOKEN`, `LLM_*`, `OPENAI_*`, `CODING_GITHUB_TOKEN`, `DATABASE_URL` đều chưa đặt trong shell kiểm tra |
