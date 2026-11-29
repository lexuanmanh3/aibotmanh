# Nghiên cứu nền tảng và quyết định tái sử dụng

Đối chiếu tài liệu chính thức trong phiên khởi tạo 2026-11-30 (Asia/Bangkok). Các URL upstream là tài liệu động, không phải pin phiên bản. **Chưa cài, chạy, audit toàn bộ source hoặc chứng minh tương thích** sáu nền tảng dưới đây. Các quyết định chọn adapter là đề xuất kiến trúc của AIBotManh; muốn tích hợp phải qua cổng kiểm tra cuối tài liệu.

## OpenClaw

Tài liệu mô tả routing nhiều agent, workspace/session/identity riêng; truy cập giữa agent vẫn cần policy phù hợp. Security guide giới hạn một trust boundary cho mỗi gateway; persona riêng không đủ tạo cách ly tenant không tin nhau. Xem [multi-agent routing](https://docs.openclaw.ai/concepts/multi-agent), [security](https://docs.openclaw.ai/gateway/security) và [sandboxing](https://docs.openclaw.ai/gateway/sandboxing).

**Quyết định:** adapter kênh giao tiếp/assistant tùy chọn P2. Backend AIBotManh giữ task, project, budget, approval, evidence. Không lấy session memory OpenClaw làm knowledge store chính. Không cấp toàn filesystem, Docker socket, key của mọi project hoặc quyền publish cho gateway. Các trust boundary khác nhau cần instance/credential/OS identity khác nhau. [LICENSE của repository](https://github.com/openclaw/openclaw/blob/main/LICENSE) đang ghi MIT; khi chọn release phải lưu đúng license/notices và kiểm advisory của release đó.

## GPT Researcher

[Introduction chính thức](https://docs.gptr.dev/docs/gpt-researcher/getting-started/introduction) trình bày planner tạo câu hỏi, execution tìm/crawl nguồn, tóm tắt rồi tổng hợp báo cáo. Không suy diễn các mô tả về tốc độ, chi phí hoặc tính chính xác thành kết quả trên VIMICRO. [Security overview upstream](https://github.com/assafelovic/gpt-researcher/security) cần được đọc trước khi expose service.

**Quyết định:** tận dụng research engine qua worker/service riêng P1, không fork UI hoặc thay orchestration trung tâm. Adapter phải trả source records và citation mapping, không chỉ chuỗi Markdown. AIBotManh kiểm tra URL/evidence, giới hạn số vòng/budget và buộc review claim nông nghiệp.

[LICENSE](https://github.com/assafelovic/gpt-researcher/blob/master/LICENSE) được đọc là Apache-2.0; [pyproject trên nhánh main](https://github.com/assafelovic/gpt-researcher/blob/main/pyproject.toml) trong kết quả tra cứu có metadata MIT. Đây là sự khác nhau cần xác minh trên **một commit/release cố định**, chưa kết luận về gói sẽ cài. Không chép code hoặc phân phối lại trước khi chốt license/notices tại pin.

## Crawl4AI

[Quick start](https://docs.crawl4ai.com/core/quickstart/) mô tả AsyncWebCrawler, browser/run configuration, HTML-to-Markdown và trích xuất CSS/XPath/LLM. [Self-hosting guide](https://docs.crawl4ai.com/core/self-hosting/) hiện mô tả thay đổi trust boundary, authentication và declarative hooks ở dòng 0.9.x; không dùng hướng dẫn triển khai cũ để suy ra mặc định bảo mật của release khác.

**Quyết định:** tận dụng extraction/browser riêng P1; ưu tiên extraction không LLM khi đủ. Chạy dưới identity hạn chế, browser profile tạm, network egress chặn LAN/metadata/loopback và kiểm redirect/DNS; không share cookie cá nhân hoặc secrets. Không bật code hook tùy ý. Tôn trọng robots/điều kiện website và giới hạn request. AIBotManh tự xây evidence normalization, checksum, provenance và retention.

[LICENSE upstream](https://github.com/unclecode/crawl4ai/blob/main/LICENSE) chứa Apache-2.0 và phần attribution bổ sung. README và license có thể diễn đạt khác; phải giữ notices/attribution theo đúng pin đã duyệt trước khi sử dụng/phân phối. Chưa có bản Crawl4AI nào được đưa vào dependency hiện tại.

## n8n

[Queue mode](https://docs.n8n.io/deploy/host-n8n/configure-n8n/scaling/enable-queue-mode.md) mô tả main, Redis và worker để mở rộng execution. [Security](https://docs.n8n.io/deploy/host-n8n/configure-n8n/security.md) và [SSRF protection](https://docs.n8n.io/deploy/host-n8n/configure-n8n/security/enable-ssrf-protection.md) là nguồn cấu hình hardening; bảo vệ trong ứng dụng cần đi cùng kiểm soát mạng.

**Quyết định:** connector/trigger automation tùy chọn P2, ban đầu chỉ đọc/nhận event; không tạo database task/approval thứ hai. Workflow gọi API qua service identity có scope và idempotency. Code/community node bị tắt mặc định cho đến khi review; webhook ký HMAC, timestamp, nonce, chống replay. Hỏng n8n không làm mất task vì outbox ở backend.

[LICENSE chính thức](https://github.com/n8n-io/n8n/blob/master/LICENSE.md) dùng Sustainable Use License với giới hạn sử dụng và ngoại lệ enterprise. Xếp n8n vào **source-available/fair-code**, không coi như thư viện MIT/Apache có thể nhúng hoặc bán lại tùy ý. Trước OEM/hosting cho bên thứ ba phải đánh giá điều khoản của phiên bản và cách sử dụng cụ thể; bản thiết kế này chỉ chọn adapter cho hệ thống cá nhân/nội bộ.

## PostgreSQL

[Row security](https://www.postgresql.org/docs/current/ddl-rowsecurity.html) hỗ trợ policy cho từng hàng nhưng owner, superuser và BYPASSRLS có ngoại lệ. [SQL dump](https://www.postgresql.org/docs/current/backup-dump.html) và [continuous archiving](https://www.postgresql.org/docs/current/continuous-archiving.html) là hai cơ sở cho kế hoạch phục hồi. [License](https://www.postgresql.org/about/licence/) là PostgreSQL License.

**Quyết định:** data store chính P1 cho nhiều worker và dữ liệu evidence/memory. Dùng transaction, composite FK theo project, outbox, task lease và RLS defense-in-depth bằng role không sở hữu bảng/không BYPASSRLS. Không giả định thêm `project_id` tự động tạo phân quyền. Chọn major còn hỗ trợ và kiểm tra ma trận pgvector/driver/backup trước triển khai; trang `current` có thể chuyển major nên tài liệu vận hành phải pin major thực tế. Chưa cài server/client/driver PostgreSQL trong đợt này.

## pgvector

[README chính thức](https://github.com/pgvector/pgvector) mô tả exact nearest-neighbor, HNSW, IVFFlat và filtered approximate retrieval. ANN có thể trả thiếu kết quả sau lọc; iterative scans hỗ trợ mở rộng tìm kiếm. [LICENSE](https://github.com/pgvector/pgvector/blob/master/LICENSE) dùng điều khoản PostgreSQL; [changelog](https://github.com/pgvector/pgvector/blob/master/CHANGELOG.md) cần đọc khi pin và nâng cấp.

**Quyết định:** dùng extension của PostgreSQL P1, không thêm vector database riêng ban đầu. Với corpus nhỏ dùng exact + project filter làm baseline. Chỉ bật HNSW khi đo được lợi ích và recall theo từng project; kiểm tra RLS, plan, deleted/unapproved memory. Lưu embedding model/version/dimension và không trộn vector của các model khác nhau. Index không thay thế truy xuất evidence, quyền truy cập hoặc xác minh độ đúng của knowledge.

## Tự phát triển và tái sử dụng

| Thành phần | Tái sử dụng dự kiến | Phần AIBotManh phải sở hữu |
|---|---|---|
| HTTP/API/UI | FastAPI, Uvicorn, Pydantic đã có dependency được kiểm tra | Domain API, state machine, dashboard và validation |
| Kênh assistant | OpenClaw tùy chọn | Project mapping, authorization, audit, approval |
| Research | GPT Researcher tùy chọn, search provider thay được | Plan contract, evidence graph, claim validation, budget/cancel |
| Crawl | Crawl4AI tùy chọn | URL policy, network sandbox, provenance, retention |
| Automation | n8n tùy chọn | Event contract, outbox, dedup, destination approval |
| Storage | PostgreSQL + pgvector | Schema, RLS, migration, quality/recall evaluation |
| Model access | Provider APIs / compatible endpoints | Capability registry, routing policy, cost ledger, data-egress policy |
| Memory/Skills/Learning | Storage/search primitives từ OSS | Consent, scoped knowledge, versioned skill registry, eval/promotion/rollback |

## Cổng kiểm tra trước tích hợp

1. Chọn repository chính chủ và release/commit/image digest cụ thể; lưu nguồn và checksum. Không chạy script cài đặt từ trang web.
2. Đọc license, NOTICE, dependency tree, build/runtime hooks và security policy/advisory tại pin. Nguồn không xác minh được hoặc advisory chưa xử lý thì dừng tích hợp đó.
3. Lập SBOM, scan dependency/image; liệt kê outbound network, filesystem, credential và công cụ được phép. Đánh giá thêm Chromium/Playwright nếu dùng browser.
4. Chạy PoC cách ly, dữ liệu test được gắn nhãn; không mount thư mục người dùng, SSH key, Docker socket hoặc cookies thật.
5. Chạy contract/security/failure tests trong [ACCEPTANCE](ACCEPTANCE.md), rồi live test nhỏ bằng nguồn thật được phép truy cập. Ghi actual cost, nguồn, thời gian; không lấy mock làm kết quả pilot.
6. Cập nhật decision, pin/lock, notices, rollback và bằng chứng trước khi bật integration. Các bước kiểm này không tạo quyền publish hoặc gửi dữ liệu riêng ra ngoài.

Một số đường dẫn upstream trả 404 hoặc chuyển trang (GPT Researcher architecture/Python-package, n8n license URL cũ, Crawl4AI docker-deployment). Quyết định ở đây dùng các trang truy cập được đã liên kết, không suy diễn nội dung của trang lỗi.
