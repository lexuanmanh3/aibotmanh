# Pilot Codex Cloud cho AIBotManh

[Issue #8](https://github.com/lexuanmanh3/aibotmanh/issues/8) kiểm tra một lượt trên workspace Codex Cloud cô lập với fixture. Trước khi chạy, đối chiếu [Issue #4–#7](https://github.com/lexuanmanh3/aibotmanh/issues), PR mở và claim nhìn thấy trên GitHub. Dừng nếu đụng phạm vi worker khác. O05 thuộc #4; #5 và #6 đã có bản sửa trên `main`. Giữ nguyên quy trình duyệt của [Development Controller](DEVELOPMENT_CONTROLLER.md).

## Thiết lập Linux x86_64

Dùng CPython 3.14 trong môi trường Cloud (pilot dùng 3.14.10) và checkout sạch chứa đúng SHA của `main`. Đối chiếu `git rev-parse HEAD` với `git ls-remote origin refs/heads/main`. Chạy từ thư mục gốc của bản sao Git dùng riêng cho pilot vì các script ghi đè báo cáo trong `docs/reports/`.

```bash
set -e
uname -sm
python3.14 --version
git rev-parse HEAD
git status --short
python3.14 -m venv .venv
pilot_dir=$(mktemp -d)
mkdir "$pilot_dir/home"
.venv/bin/python -m pip --isolated install --no-cache-dir --require-hashes \
  --only-binary=:all: --index-url https://pypi.org/simple -r requirements-linux.lock.txt

# Lock Linux cung cấp runtime. TestClient cần thêm các wheel thuần Python đã ghim ở lock dev.
awk '/^(httpx|httpcore|certifi)==/' requirements-dev.lock.txt > "$pilot_dir/test-wheels.txt"
.venv/bin/python -m pip --isolated install --no-cache-dir --require-hashes \
  --only-binary=:all: --index-url https://pypi.org/simple -r "$pilot_dir/test-wheels.txt"
```

Nếu Python chưa có trên PATH, dùng đường dẫn tuyệt đối tới CPython 3.14 do môi trường cung cấp. Dùng lock phù hợp nền tảng để giữ đúng hash của wheel native `pydantic_core`. Giữ các tham số kiểm hash khi cài wheel. File danh sách wheel bổ sung nằm ở thư mục tạm.

## Kiểm thử fixture

Dùng token và DB tạm do test tạo. Các lệnh sau chạy trong môi trường tối giản với HOME tạm để tránh mang theo cấu hình provider, Telegram hoặc URL PostgreSQL. Chạy từ checkout dùng riêng đã thiết lập ở trên. Ghi exit code của từng lệnh và số PASS/FAIL/SKIP từ stdout hoặc báo cáo của script.

```bash
fixture() {
  env -i PATH=/usr/bin:/bin HOME="$pilot_dir/home" "$@"
}
set +e
fixture .venv/bin/python -m pip check; echo "pip check exit=$?"
fixture .venv/bin/python scripts/check_repository.py; echo "repository exit=$?"
fixture .venv/bin/python scripts/run_checks.py; echo "regression exit=$?"
fixture .venv/bin/python scripts/smoke_http.py; echo "HTTP smoke exit=$?"
git diff --check; echo "diff check exit=$?"
```

Hồi quy ghi `docs/reports/tests.json`; HTTP smoke chạy Uvicorn trên loopback, dùng SQLite tạm và ghi `docs/reports/http-smoke.json`. Giữ generated reports trong checkout pilot. PostgreSQL integration tự SKIP khi thiếu DB fixture chuyên dụng. Nếu cần so với bước browser của CI và môi trường có Chromium tương thích, chạy `fixture "$(command -v node)" scripts/browser_smoke.cjs` từ cùng shell. Báo riêng lỗi khởi động trình duyệt nếu runner dừng trước các assertion.

## Giới hạn và bàn giao

Pilot này xác minh khả năng chạy fixture trên Cloud mà không cần máy cá nhân, VPS hay API mô hình trả phí riêng. Kết quả áp dụng cho môi trường và SHA đã kiểm tra. Hạn mức Codex Cloud phụ thuộc gói và workspace. Nghiệm thu live, container, F05, C01c và O06 vẫn theo [checklist](MASTER_TASKS.md).

Nếu phát hiện thiếu hướng dẫn setup, chỉ sửa tài liệu pilot và đưa lên nhánh `codex/cloud-pilot-*` qua Draft PR. Ghi SHA, kết quả Cloud và link CI theo đúng SHA. Nếu quyền GitHub chặn, ghi lỗi cụ thể để owner cấp quyền vào đúng repository.
