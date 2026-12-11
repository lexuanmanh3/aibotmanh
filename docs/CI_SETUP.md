# F05 — config, CI và Docker local

## Trạng thái nghiệm thu

Config validation, body-size enforcement, DB readiness, backup/restore và CI workflow đã có code. **F05 chưa được đánh dấu hoàn thành toàn bộ**: Docker daemon `dockerDesktopLinuxEngine` không có pipe trên máy lúc kiểm tra, chưa build/run image; chưa có base-image digest qua security review. Git Auto Sync đã hoạt động khi chọn GCM account `lexuanmanh3`; [GitHub Actions run 46338113365](https://github.com/lexuanmanh3/aibotmanh/actions/runs/46338113365) trên `001c63a` đã qua mọi step Windows/Python 3.14. CI này không thay thế kiểm thử container còn thiếu.

Runtime kiểm owner token trước startup; thiếu token vẫn có thể import module để cấu hình/test, nhưng startup fail closed. `AIBOTMANH_MAX_BODY_BYTES` mặc định 1048576, hợp lệ 1024–8388608; giới hạn cả Content-Length và streamed body. `AIBOTMANH_WORKER_LEASE_SECONDS` mặc định 180, 30–3600. `/health` là liveness, `/ready` kiểm DB, không gọi provider hoặc trả secret.

## CI

Workflow `.github/workflows/ci.yml` chạy Windows/Python 3.14 phù hợp lock hiện tại: hashed wheel install → pip check → regression → Uvicorn HTTP smoke → repository/diff checks. Chỉ `contents:read`, không deploy, không persist credential, không lấy key nghiệp vụ hoặc chạy pull_request_target. Không coi workflow file tồn tại là CI đã xanh.

Pin chính chủ đã đối chiếu tag và manifest: [actions/checkout v5.1.0](https://github.com/actions/checkout/tree/fbc6f3992d24b796d5a048ff273f7fcc4a7b6c09), [actions/setup-python v7.1.0](https://github.com/actions/setup-python/tree/6d4fd22b20465ccc0f7354476588e8df7c9ca0e0). Đã đọc manifest/quyền, không tuyên bố audit toàn bộ bundled dependencies của Actions. Workflow giới hạn tác động trong runner test, không cài các action vào máy local.

## Browser smoke có sandbox trên Linux

Job `linux-browser` chạy trên GitHub-hosted Ubuntu 24.04 khi push hoặc mở PR, với Google Chrome có sẵn trên runner. Job chạy regression, HTTP smoke và toàn bộ browser smoke mặc định. Các lệnh cài giữ hash từ lock Linux và lấy ba wheel kiểm thử thuần Python (`httpx`, `httpcore`, `certifi`) từ lock dev.

Chromium Linux cần user namespace hoạt động hoặc SUID helper đúng cấu hình. Trong Codex Cloud đã kiểm tra, `/usr/lib/chromium/chrome-sandbox` có owner `nobody` và nằm trên mount chỉ đọc có `nosuid`. Thử riêng đường user namespace cho kết quả `No usable sandbox`; thao tác tạo user namespace có ánh xạ UID cũng thất bại vì `/proc/self/uid_map` chỉ đọc.

Runner giữ sandbox mặc định và ghi stderr lúc Chromium khởi động nếu trình duyệt thoát hoặc DevTools không mở. Để chạy trong Cloud, cần image do nền tảng cung cấp có user namespace sử dụng được hoặc SUID helper root-owned, mode `4755` trên mount cho phép SUID. Với image đáp ứng điều kiện, đặt `AIBOTMANH_TEST_BROWSER` thành đường dẫn trình duyệt phù hợp rồi chạy `node scripts/browser_smoke.cjs`. Kết quả Linux CI áp dụng cho máy GitHub-hosted; xác minh Cloud cần chạy lại trên image đã có sandbox hoạt động.

## Docker setup có gate

Dockerfile không mặc định kéo latest. Chọn official Python 3.14 Debian image theo [nguồn chính thức](https://hub.docker.com/_/python), review source/base packages/advisories/SBOM và ghi digest trước khi đặt `AIBOTMANH_PYTHON_IMAGE=python@sha256:<digest-đã-duyệt>` trong môi trường riêng. Không nhập placeholder như một digest thật. Chưa chọn/pull base image trong đợt này.

`requirements-linux.lock.txt` pin wheel Linux x86_64 CPython 3.14, được kiểm nguồn/hash/yanked/PyPI/OSV trước tạo lock; [bằng chứng](reports/dependencies-linux.json). Dùng đúng tag manylinux2014, giữ cùng version với runtime Windows. Resolution đầu dùng sai platform tag dẫn tới downgrade không phù hợp; advisory gate đã từ chối, không có package đó được cài hoặc đưa vào lock cuối.

Sau khi owner có Docker daemon chạy và base image đã review:

```powershell
# APP_TOKEN và AIBOTMANH_PYTHON_IMAGE phải được cấu hình riêng, không commit giá trị.
docker compose config --quiet
docker compose up --build
```

Compose chỉ publish 127.0.0.1:8000, api + worker dùng cùng named volume local, non-root UID/GID 10001, root filesystem readonly, /tmp tmpfs, cap_drop ALL và no-new-privileges. Secret chỉ truyền qua environment, không COPY .env/key/database vào image; không dùng compose config không có --quiet để in secret.

Phải kiểm CRUD/auth/queue/restart/pause/backup trên container thật trước nghiệm thu F05. Không dùng SQLite named volume chung giữa nhiều host; không mount Docker socket hoặc thư mục người dùng. Dừng bằng `docker compose down` giữ named volume; không tự chạy down -v để tránh mất dữ liệu. Container local HTTP model endpoint phải cấu hình phù hợp network riêng; localhost trong container là container đó.
