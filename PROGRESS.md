# Tiến độ AIBotManh

Cập nhật khởi tạo 2026-11-30 (Asia/Bangkok). Baseline `06080a0`; commit chứa bản cập nhật này được xác định bằng `git log`, không tự ghi một commit hash chưa tồn tại vào báo cáo.

## Kết quả giai đoạn khởi tạo

| Yêu cầu | Kết quả và bằng chứng |
|---|---|
| Đọc source/tài liệu | Đọc toàn bộ 7 file V1 và Git history; [AUDIT](docs/AUDIT.md) |
| Audit kiến trúc/chức năng/bảo mật | Findings A01–A16, đã sửa nền và ghi nợ kỹ thuật |
| Kiểm môi trường | [ENVIRONMENT](docs/ENVIRONMENT.md); Windows/Python 3.14, dependency ban đầu thiếu, Docker daemon chưa kết nối, RAM hạn chế |
| Nghiên cứu sáu nền tảng từ nguồn chính thức | [RESEARCH](docs/RESEARCH.md); license, integration boundary, security gate; chưa cài framework |
| Xác định reuse/build | Ma trận trong RESEARCH và [ADR](docs/ADR.md) |
| Thiết kế Multi-Agent/Multi-Project/Memory/Skills/Research/Learning | [ARCHITECTURE](docs/ARCHITECTURE.md), [DATA_API](docs/DATA_API.md), [MEMORY_SKILLS_LEARNING](docs/MEMORY_SKILLS_LEARNING.md) |
| Không phụ thuộc một model | Interface/config đã code; native adapters/model router nâng cao được thiết kế; chưa live qualification |
| Tài liệu kỹ thuật và phiên Codex sau | [Mục lục](docs/README.md), [AGENTS](AGENTS.md), [ROADMAP](ROADMAP.md), [ACCEPTANCE](docs/ACCEPTANCE.md) |
| VIMICRO đầu tiên | Project/chính sách V1 giữ nguyên; [pilot intake/workflow](docs/VIMICRO.md); chưa có website/product/SEO data thật |
| Chạy mã nguồn/sửa lỗi nền | Regression và Uvicorn HTTP thực; [TEST_REPORT](docs/TEST_REPORT.md), [reports](docs/reports/tests.json) |
| Commit | Code, tài liệu và reports được gộp trong commit local của đợt khởi tạo; xem `git log -1` để xác nhận hash thực; không push |

## Chức năng có implementation

- Local bearer auth, project list/create, task create/list/routing keyword, Memory manual list/create.
- Tạo bản nháp qua OpenAI hoặc endpoint generic Chat Completions cấu hình; trả 503 khi thiếu model/key, 502 khi provider lỗi.
- Task claim nguyên tử, state conflict, run token, recovery thủ công, chặn completion muộn; review approve/revise lưu riêng feedback.
- Project scope cho task actions/context, pagination/index, lifecycle DB rõ ràng và migration additive từ V1.
- SQLite backup/restore không ghi đè, dependency wheel/hash locks và scripts kiểm chứng.
- Dashboard phục vụ HTTP thật; source/JS được kiểm tra, chưa có full browser interaction test.

Các ghi chú test/mock nằm trong DB tạm; không seed business data để giả hoàn thành. Ba Memory bootstrap là policy từ repository V1, không phải claim sản phẩm/insight đã nghiên cứu.

## Phần chưa có hoặc chưa xác minh

| Module | Trạng thái |
|---|---|
| Provider AI thật | Chưa chạy vì process không có API key/model thật; protocol loopback/mock đã kiểm |
| Multi-Agent/DAG/durable queue/budget | Thiết kế; nhãn agent hiện không phải runtime agent |
| PostgreSQL/pgvector/RLS | Thiết kế; chưa cài/chạy/migrate |
| Autonomous Research/crawl/search/evidence | Thiết kế; chưa tích hợp, chưa research VIMICRO thật |
| SEO GSC/GA4/rank/keyword metrics | Chưa có tài sản được xác nhận và dữ liệu thật |
| Content factual quality | Chưa có draft nghiệp vụ đủ evidence/chuyên gia nghiệm thu |
| Semantic Memory/version/delete | Thiết kế; hiện chọn 20 ghi nhớ mới nhất |
| Skills/scheduler/OpenClaw/n8n/publish | Thiết kế và gate; chưa cài/bật |
| Continuous Learning/fine-tuning | Thiết kế candidate/eval/review; chưa học tự động |
| Multi-user/production security/load | Chưa RBAC/RLS, rate limit hoặc benchmark production; chỉ localhost single-owner |

## Kiểm thử gần nhất

20 regression tests đã qua, gồm backup/restore, nâng schema V1, auth, scope, revision, concurrent claim, recovery fence và provider loopback. 8 HTTP smoke checks đã qua với Uvicorn thật; không gọi AI thật. Dependency integrity, JS syntax, repository links/secrets và diff được ghi trạng thái cuối tại [TEST_REPORT](docs/TEST_REPORT.md). Không dùng các test này để tuyên bố năng lực nghiên cứu hoặc tác động SEO.

Ưu tiên tiếp: P1-01 đầu vào VIMICRO; P1-02/03 data/worker foundation; P1-04/06 evidence và Memory; sau đó research/SEO/content pilot thật. Không cần trì hoãn tài liệu/code độc lập chỉ vì còn thiếu credential, nhưng không báo live integration thành công trước khi có bằng chứng.
