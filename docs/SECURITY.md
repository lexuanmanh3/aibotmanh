# Bảo mật và quản trị tích hợp

## Phạm vi hiện tại

Ứng dụng cho một owner trên localhost. `APP_TOKEN` ở process environment, so sánh bytes constant-time; secret không nhúng vào HTML/localStorage/URL. Không có cookie auth hoặc CORS mở mặc định. API bảo vệ bằng bearer; dashboard/health/OpenAPI không chứa project data. SQL parameterized và output UI qua textContent. Network model dùng HTTPS từ xa, chặn redirect và không dùng proxy môi trường, chỉ endpoint operator cấu hình.

Không có nhiều user, RBAC, RLS, TLS server, rate limiter, tổng request-body limit, tamper-proof logs hoặc egress firewall trong code hiện tại. Validation giới hạn field và response model không thay thế tất cả các cơ chế đó. Mô hình không được cấp tools nên prompt injection hiện có thể làm sai draft nhưng chưa có đường tool execution trong ứng dụng. Không expose MVP lên Internet.

## Threat model và kiểm soát

| Mối đe dọa | Kiểm soát hiện tại | Kiểm soát bắt buộc trước mở rộng |
|---|---|---|
| Lộ API key/token qua Git/log | Env, ignore file nhạy cảm, sanitized provider error, pattern scan | Secret store/scoped keys/rotation và CI secret scan toàn lịch sử |
| Project data lẫn nhau | Query/context theo project, test cross-project | Identity/membership, composite FK, RLS, cache/vector policy |
| Prompt injection từ web/Memory | Dữ liệu trong user context, không model tools | Tool gateway enforced capability, sandbox, adversarial eval |
| SSRF/browser LAN access | Chưa có crawler; model URL chỉ operator config | URL scheme/domain allowlist, DNS+redirect revalidation và network deny private/link-local/metadata |
| Supply-chain/skill độc hại | Không auto install, reviewed wheel hashes/advisories | Pin release/digest, SBOM, source review hooks, isolated worker |
| Duplicate run/late completion | Atomic task claim, run token, manual recovery | Durable lease/heartbeat, idempotency/outbox, reconciliation |
| Tự publish/nâng skill | Chưa có tool publish/skill execution | Approval immutable version+destination+expiry, least privilege adapter |
| Tốn phí/vòng lặp tự trị | Chạy thủ công, token/timeout giới hạn | Atomic budget reserve, max depth/pages/time, concurrency/quota, kill switch |
| XSS từ output AI | textContent; không render Markdown HTML | Nếu thêm renderer phải sanitize + CSP kiểm thử |
| Exfil qua model/proxy | Provider cấu hình riêng, không forward redirect/proxy | Project egress consent, approved endpoints, DLP/sensitivity filter |
| DB/backup riêng bị chia sẻ | data/backups ignored; runbook | ACL, encryption at rest, retention/purge; rà đồng bộ OneDrive |

Endpoint model remote HTTPS không đồng nghĩa endpoint đáng tin. Đây là cấu hình owner kiểm soát, không nhận URL tùy ý từ API/model. Không dùng key OpenAI làm fallback cho generic provider; local HTTP chỉ hợp lệ trên loopback/localhost. HTTPS nội bộ nếu operator cấu hình vẫn cần tin cậy và network policy trước nhiều user.

## Quy trình dependency thực hiện trong đợt này

1. `pip --isolated install --dry-run --ignore-installed --only-binary=:all: --index-url https://pypi.org/simple --report ...` chỉ giải dependency/tải wheel, không thực thi source/build backend.
2. `scripts/review_dependencies.py` kiểm artifact HTTPS ở files.pythonhosted.org, `.whl`, SHA256 trùng metadata release PyPI, không yanked; hỏi OSV querybatch và PyPI vulnerabilities. Check không truy cập được hoặc có advisory thì fail, chưa tạo lock mới.
3. Đọc project URLs/license trong metadata; lưu [runtime report](reports/dependencies-runtime.json) và [dev report](reports/dependencies-dev.json). Đây là review provenance/known vulnerabilities, không tuyên bố đã audit hết source wheel hoặc dependency hoàn toàn an toàn.
4. Cài bằng requirements có `--require-hashes` và `--only-binary=:all:` trong `.venv`. `pip check` và test trước khi chấp nhận.

Lock hiện tại chỉ pin artifact tương ứng môi trường đã giải, gồm wheel CPython 3.14 Windows AMD64. Refresh lock khi đổi môi trường/phiên bản; không bỏ hash check để làm cài đặt chạy qua. Báo cáo advisory chỉ phản ánh thời điểm truy vấn, không là chứng nhận lâu dài. Công cụ review phụ thuộc API công khai; không gửi source riêng, chỉ tên package và version.

Tái tạo resolution bằng `.in`, review trước cài; không cài pip-audit/browser/framework tự động chỉ vì tài liệu có ví dụ. Những công cụ scan bổ sung cũng cần được kiểm tra trước khi đưa vào môi trường. Khi vendor/reuse OSS giữ license/notices tương ứng đúng pin; xem [RESEARCH](RESEARCH.md).

## Secrets, dữ liệu và sự cố

Token tối thiểu 32 byte không chứng minh entropy; dùng `secrets.token_urlsafe(32)`. Giữ key theo project/provider, giới hạn spend ở provider khi có. `.env.example` không có secret và không tự load. `.gitignore` không chặn file đã tracked, OneDrive sync, screenshot hoặc clipboard; review index/diff trước commit. `check_repository.py` chỉ pattern scan candidate files, không quét entropy hay toàn lịch sử.

Không log raw provider body, key, full environment, raw private prompt hoặc chain-of-thought. Các lỗi model chỉ lưu event code; feedback vẫn là dữ liệu riêng trong SQLite, cần backup/private handling. Lịch sử Git trước phiên có 2 commit; không khẳng định sạch secrets toàn lịch sử chỉ từ quét working tree.

Nếu phát hiện secret thật bị commit/log: dừng action liên quan, revoke/rotate ở provider, xác định phạm vi file/history/export, xử lý artifact theo quyền, ghi incident không chứa secret. Không chỉ xóa dòng trong commit mới rồi coi secret cũ hết hiệu lực. Việc rewrite history/share notification thực hiện theo phạm vi người dùng cho phép.

Phân loại dữ liệu trước pilot: public evidence, internal brand, confidential product/customer và restricted credentials. Key không vào Memory/embedding. Consent cloud riêng cho project; delete/revoke phải lan tới vectors/cache/artifacts và được tái áp dụng sau restore backup.
