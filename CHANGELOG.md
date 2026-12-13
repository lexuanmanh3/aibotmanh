# Changelog — AIBotManh

## 2026-12-13 — O05 bounded DAG và checkpoint

- Kiểm đồ thị/vai trò/dự án, bắt buộc Content → QA; thực thi các bước độc lập có giới hạn
  theo workflow và dự án, dùng queue và ngân sách hiện có.
- Schema v17 lưu claim/kết quả từng bước, phục hồi checkpoint local và Content đã có phản hồi,
  chặn replay provider mơ hồ, giữ idempotency mặc định v16 và fencing khi pause/cancel.
- API, Agent Registry và chi tiết nhiệm vụ đọc trạng thái bước thật. Thêm regression về race,
  restart tiến trình, budget, migration/restore và assertion HTTP/browser.

## 2026-12-13 — Phân quyền editor

Thêm luồng editor tạo nhiệm vụ từ giao diện, kiểm tra API từ phía owner và kiểm tra giới hạn quyền ghi, duyệt và thu hồi.

## 2026-12-12 — Playwright với API và luồng nghiệp vụ

Mở rộng Playwright từ form tĩnh sang Uvicorn, kiểm tra API và chạy lại các luồng CDP trong cùng Chromium đã xác minh sandbox. Thêm kiểm tra quyền reader và thu hồi token.

## 2026-12-12 — Chromium sandbox trên Codex Cloud

Thêm `scripts/playwright_sandbox_smoke.py` cho Linux với Playwright Python 1.62.0 và Chromium tại `/usr/lib/chromium/chromium`. Cần quyền tạo user namespace. Bài kiểm thử dừng khi thiếu lớp bảo vệ bắt buộc và không tự tắt sandbox.

## 2026-12-09 — Mã nguồn tham khảo cho bộ Skill SEO

- Lưu nguyên bản năm thư mục Skill SEO, kèm bản quyền MIT, tài liệu tham chiếu và ca đánh giá.

## 2026-12-09 — Skill kiểm tra SEO kỹ thuật

- Mở mục Skills để owner chạy kiểm tra SEO trên các trang crawl đã lưu của dự án. Kết quả
  lưu bằng chứng và mức ưu tiên trong nhiệm vụ. Danh mục hiển thị thêm bốn ứng viên SEO theo nguồn ghim.

## 2026-12-08 — Schema của công cụ Knowledge

- Tool Registry hiển thị schema đầu vào, biên nhận, phiên bản và SHA-256 cho phép kiểm Knowledge.
  API dùng cùng schema đầu ra để xác thực biên nhận.

## 2026-12-08 — Phân biệt phiên chạy System Auditor

- Lọc báo cáo Auditor của Controller theo API đang phục vụ. Giữ lịch sử Auditor độc lập, phân
  biệt lỗi thật với Telegram đang khởi động, và giảm kiểm SQLite khi chưa tới giờ chạy mới.

## 2026-12-08 — Giám sát runtime theo giờ

- Ghi snapshot vận hành và CI đúng main trong Controller, giới hạn một lượt mỗi giờ theo dự án.
  Lấy thông tin bằng yêu cầu đọc, lưu mã trạng thái và dùng lại hàng đợi Telegram cho cảnh báo.

## 2026-12-08 — Báo cáo Issue #7 qua Telegram

- Thêm hàng đợi báo cáo và biên nhận đã xác nhận, kiểm CI đúng SHA và thử lại có giới hạn theo
  phản hồi Telegram. Loại Issue điều phối và hai bản sửa đã có khỏi luồng tự nhận.

## 2026-12-08 — Cấu hình AI và tích hợp trên LaunchAgent

- Dùng lại khóa kho provider của launcher, kiểm cấu hình model theo dự án trong System Auditor,
  hỗ trợ tham chiếu file Sheets và token Gateway riêng trong Keychain.
- Thêm công cụ MCP chỉ đọc bản xem trước của một nguồn Sheets đã ghim theo dự án.

## 2026-12-08 — Kết nối MCP local theo dự án

- Thêm client Streamable HTTP và giao diện owner đọc danh mục, thử một tool chỉ đọc có tên,
  schema và tham số đã duyệt. Dùng quyền project hiện có và xử lý trạng thái chưa cấu hình.

## 2026-12-07 — Tool Registry và kiểm tra Knowledge

- Thêm danh mục công cụ nội bộ, thao tác kiểm tra `knowledge.read` và biên nhận theo dự án.
  Schema v16 bổ sung bảng kiểm tra. Runtime local nhận workspace v15 cho lần nâng bổ sung.

## 2026-12-07 — Danh mục Tools và Skills của OpenClaw

- Thêm chức năng đọc metadata từ Gateway cho agent được gán trong dự án. Dashboard báo trạng
  thái thiếu cấu hình hoặc thiếu RPC và chỉ hiển thị các trường metadata được cho phép.

## 2026-12-07 — Lý do của lượt Research hết lease

- Lượt crawl hết lease hiển thị `blocked` kèm lý do trong danh sách Research. Thao tác đọc
  giữ nội dung báo cáo đã lưu và không phát sinh lượt crawl. [Issue #6](https://github.com/lexuanmanh3/aibotmanh/issues/6)

## 2026-12-07 — Kiểm định danh runtime local-test

- `local-test` yêu cầu ID phiên đúng 32 ký tự hex chữ thường. `workspace` vẫn chấp nhận ID
  trống. Thêm hồi quy cho ID thiếu, sai định dạng và hợp lệ trong hai chế độ. [Issue #5](https://github.com/lexuanmanh3/aibotmanh/issues/5)

## 2026-12-07 — Phát hành lại phê duyệt Local Codex chưa dùng

- Cho phép gửi yêu cầu duyệt mới khi yêu cầu phục hồi đã hết hạn và chưa được nhận. Nút duyệt
  cũ vẫn hết hạn và lịch sử những lượt đã chạy được giữ để đối soát.

## 2026-12-07 — Local Codex Runtime qua ChatGPT

- Cho phép Controller sinh và review bản sửa qua Codex CLI trong sandbox Mac, áp dụng trên
  worktree tạm và dùng validator độc lập hiện có để chạy kiểm thử trước Draft PR.
- Lưu chế độ runtime qua lần khởi động lại, tạm dừng và báo Telegram khi chạm giới hạn ChatGPT.
  Phân biệt receipt local và cloud khi khôi phục lượt đã thất bại, giữ kiểm duyệt và CI đúng SHA.
- Mỗi Issue có tối đa một lượt phục hồi local trên phiên bản `main` mới đã được duyệt sau khi
  xác minh lượt trước chưa xuất bản. Fixture Chrome cấp ID phiên 128 bit mới cho `local-test`.

## 2026-12-07 — Đối chiếu checklist và định danh backlog

- Phân biệt `OP01` vận hành với `O01` nghiên cứu OpenClaw và giữ mã `R03` riêng khỏi dòng
  tổng hợp. Ghi bằng chứng, phụ thuộc và phân công Codex cho các cổng chưa nghiệm thu.

## 2026-12-07 — API loopback cho Development Controller trên Mac

- Thêm LaunchAgent API dùng workspace SQLite đã chọn ở schema hiện hành. API xác thực owner
  qua Keychain và vẫn khởi động được khi thiếu credential coding.
- Controller có thể dùng khóa API riêng theo cổng và làm mới báo cáo System Auditor theo
  project. Kiểm live readiness, xác thực và ghi báo cáo trên workspace VIMICRO hiện có.

## 2026-12-07 — Autonomous Development theo checklist

- Đọc `MASTER_TASKS.md` và Issue GitHub, duyệt theo đợt có thời hạn, tự chọn tác vụ có phụ
  thuộc đã nghiệm thu và đối soát từng lần gửi. Báo cáo kết thúc đợt và dừng hàng đợi khi
  checklist lẫn CI chính thức đã đạt.
- Local Bridge và Coding Agent dùng ràng buộc claim Issue trong cùng giao dịch API. Publisher
  xác minh ref vừa tạo, gọi CI đúng SHA và giữ biên bản Draft PR khi CI chưa rõ kết quả.
- Kiểm LaunchAgent và đọc GitHub thật. Chạy pilot verify từ hàng đợi và hồi quy về scope,
  restart, thứ tự công việc, chống trùng và tự dừng. [Báo cáo kiểm thử](docs/TEST_REPORT.md)

## 2026-12-07 — Hoàn thiện lệnh Telegram và nhận Issue theo project

- Bổ sung `/help`, `/tasks`, câu lệnh tiếng Việt và báo cáo từ dữ liệu job đã lưu. Sau `/stop`,
  bot tiếp tục nghe lệnh trong khi hàng đợi đã dừng.
- Tự tìm Issue có nhãn và phạm vi hợp lệ, xin duyệt trước dispatch, giữ đúng một receipt
  mỗi Issue. Tùy chọn tạo một bản sửa khi ứng viên lỗi bộ regression gốc. Validator và
  publisher vẫn kiểm SHA, dấu vân tay và phạm vi độc lập.
- LaunchAgent dùng lại liên kết Telegram, kiểm đúng bot trước khi nạp và cho thử lại bằng
  cùng cấu hình nếu bootstrap gián đoạn. Đã kiểm plist và regression local. Chi tiết kết quả
  và giới hạn vận hành tại [báo cáo](docs/TEST_REPORT.md).

## 2026-12-07 — Sửa polling Telegram của Development Controller

- `run` tự bật Telegram khi đã liên kết owner, kể cả lúc hàng đợi đang `paused`.
- Thêm `telegram-doctor`, kiểm đúng bot và webhook, phân biệt HTTP 409 và lỗi gửi. Status
  lưu mốc polling, xử lý update và phản hồi mà Telegram đã xác nhận.

## 2026-12-06 — Development Controller

- Thêm tiến trình riêng có hàng đợi, heartbeat, giới hạn claim và phục hồi, CLI điều khiển,
  Telegram xác minh owner và phê duyệt một lần theo SHA, cùng LaunchAgent cài theo xác nhận.
- Giữ một đường dispatch qua Coding Agent. Mỗi Issue có khóa ổn định, chặn nhầm base và
  đối soát receipt khi chưa rõ kết quả. Đọc CI và review của owner theo SHA ứng viên.

## 2026-12-06 — Đọc Google Sheets để lập kế hoạch SEO

- Thêm nguồn Google Sheets chỉ đọc theo dự án. Owner nhập link tab và vùng ô, xem trước
  rồi chọn nguồn cho AI Chat.
- Thêm mẫu yêu cầu kế hoạch tuần và ghi vùng, số dòng, thời điểm đọc cạnh câu trả lời.
  Schema v15 giữ lịch sử Chat và các cài đặt hiện có.

## 2026-12-06 — Chọn và chạy thử model AI

- Thêm danh sách model theo provider, bố cục cấu hình và trạng thái theo dự án, thông báo lỗi
  ngay cạnh thao tác. Khắc phục frontend khi launcher còn chạy backend cũ.
- Thêm lượt chạy thử ghi vào ngân sách và Usage. Vilao trực tiếp trả phản hồi cho lượt thử
  `claude-opus-5` trên VIMICRO local.

## 2026-12-06 — PostgreSQL cho API và worker

- Thêm backend PostgreSQL, tìm Knowledge tiếng Việt và kiểm readiness theo database đang dùng.
- Thêm công cụ nhập SQLite vào PostgreSQL trống, kiểm từng dòng và giữ dữ liệu nguồn. Giữ cơ
  chế khóa giao dịch cho hàng đợi, ngân sách, phân quyền và trạng thái sau dispatch.

## 2026-12-06 — API key trong Cấu hình AI

- Thêm ô API key cho Vilao, OpenAI và Gemini trong dashboard. Khóa nhập qua dashboard
  được mã hóa theo dự án và phương thức. Launcher trên Mac và POSIX tạo khóa mã hóa
  cục bộ cho API và worker, còn cấu hình từ môi trường tiếp tục dùng được.

## 2026-12-06 — Hiển thị lựa chọn kết nối AI

- Đưa các lựa chọn provider và OAuth ra trang Cấu hình AI, hiển thị trường nhập theo phương thức
  và thêm nút mở cấu hình OpenClaw. Chrome xác minh lưu Vilao, ChatGPT OAuth và Vertex OAuth bằng
  cấu hình thử nghiệm.

## 2026-12-06 — O04 Quản lý agent OpenClaw

- Thêm CRUD agent theo project cho owner và kiểm tra tên/model trên Gateway. Thao tác ghi dùng
  kết nối quản trị riêng, mặc định tắt. Khi mất ACK, cho phép đối chiếu trạng thái đã lưu.
- Nâng SQLite lên v13 để lưu quyền sở hữu và kết quả thao tác. Giữ lịch sử lượt chạy khi đổi
  agent. Kiểm thử CRUD và Chat qua Gateway 2026.12.2 tạm với model fixture trên Mac.

## 2026-12-06 — Cấu hình Vilao cho Chat và bản nháp

- Thêm Vilao vào launcher và Cấu hình AI. Endpoint có sẵn, Model ID có thể chỉnh theo dự án
  và khóa Chat riêng có thể cấp qua launcher hoặc môi trường server. Dùng giao thức Chat Completions
  và sổ ngân sách hiện có.
- Kiểm lại trên Mac với 174 regression, 36 HTTP smoke và 39 kiểm tra Chrome. Model dùng fixture.

## 2026-12-06 — Hợp nhất Agent, AI Connections và OpenClaw

- Đưa Agent workflow, Cấu hình AI/OAuth và Local Bridge vào `main`. OpenClaw và provider trực tiếp
  dùng chung luồng Chat và tạo bản nháp, với kiểm tra budget và approval hiện có.
- Nâng schema hợp nhất lên v12, bổ sung lock OAuth cho Mac ARM64 và kiểm thử tương thích dữ liệu cũ.
  Mac qua 171 regression, 36 HTTP smoke, 38 kiểm tra Chrome và 45 kiểm tra Chrome qua Gateway.

## 2026-12-05 — Ổn định smoke test trên Mac

- Điều hướng Chrome sau khi kết nối DevTools. Gateway fixture có home riêng, còn Chrome dùng
  profile tạm trong môi trường tài khoản hệ điều hành. Chạy lại 122 regression, 27 HTTP smoke,
  28 kiểm tra Chrome và 35 kiểm tra Chrome với Gateway và model fixture.

## 2026-12-05 — Sửa kiểm thử OpenClaw trên Windows CI

- Ca Gateway fixture đã tắt chấp nhận lỗi kết nối hoặc timeout. Kiểm thêm HTTP 502, token không bị
  phản chiếu, không dispatch và giải phóng cả ba khoản dự trữ. Kiểm lại trên macOS với 122 regression
  và 27 HTTP smoke qua.

## 2026-12-05 — O03 OpenClaw Gateway

- Thêm adapter WebSocket dùng chung, API quản trị và cấu hình owner theo dự án. Hỗ trợ AI Chat,
  tác vụ bản nháp, lịch sử Gateway đã lọc, bản xem trước danh sách tool, hủy và đối soát usage.
- Schema v10 lưu quyền bật, chủ sở hữu agent và tham chiếu lượt/session. Tích hợp mặc định tắt,
  giữ phân quyền, cơ chế kiểm duyệt, hàng đợi, token budget, Memory và Knowledge hiện có.
- 122 regression, 27 HTTP smoke và 35 kiểm tra Chrome qua. Gateway OpenClaw 2026.12.2 chạy thật
  trên loopback với model fixture. Vilao, Docker/VPS, ACP và thực thi công cụ vẫn BLOCKED.

## 2026-12-05 — OpenClaw Milestone 1 + 2: nghiên cứu và PoC

- Thêm `docs/OPENCLAW_RESEARCH.md` (dữ kiện đã xác minh từ docs chính thức: Gateway WS protocol v4, auth, RPC session/chat, custom provider openai-completions, multi-agent, skills, Docker, ACP, rủi ro) và `docs/OPENCLAW_INTEGRATION.md` (kiến trúc tích hợp, mapping module, hợp đồng adapter, điều kiện production). Cập nhật `docs/SYSTEM_BLUEPRINT.md` và O-series trong `docs/MASTER_TASKS.md`.
- PoC thật: cài `openclaw@2026.12.2` cách ly (`--ignore-scripts`, OSV sạch), Gateway loopback+token, handshake protocol 4, agents/sessions/chat.send/abort/history/tools.effective chạy thật; fixture local có nhãn trả lời qua chat.history; không model → thông báo thật. Bằng chứng `docs/reports/openclaw-poc.json` không chứa secret.
- BLOCKED khai báo rõ: Vilao live, tool-execution roundtrip, Docker/VPS, ACP. Cảnh báo Node 24.19.0 dưới mức vá 24.22.1+.

## 2026-12-02 — Triển khai và kiểm thử tương thích macOS ARM64

- Bổ sung bộ wheel lock đã review PyPI SHA256/OSV cho macOS ARM64 (Python 3.14): `requirements-macos.lock.txt`, `requirements-dev-macos.lock.txt`, `requirements-macos.txt`, `requirements-dev-macos.txt` cùng báo cáo tại `docs/reports/dependencies-macos-runtime.json` và `docs/reports/dependencies-macos-dev.json`; giữ nguyên hoàn toàn bộ lock và workflow Windows hiện có.
- Sửa tương thích Windows/macOS: hỗ trợ nhận diện trình duyệt cài sẵn trên macOS/Linux trong `scripts/browser_smoke.cjs`, chọn `.venv/bin/python` và cho phép `TMPDIR` không nhạy cảm trên POSIX trong `scripts/coding_pipeline.py`, dùng font hệ thống phù hợp trong `scripts/start_local.py`, thêm launcher macOS `start-test.command` và thêm kiểm thử hồi quy đa nền tảng/lọc secret trong `tests/test_coding.py`.
- Cập nhật `README.md`, `docs/LOCAL_TEST.md`, `docs/ENVIRONMENT.md`, `docs/TEST_REPORT.md` và `PROGRESS.md`. Kiểm thử thực tế trên macOS ARM64 (Python 3.14.10): **114/114 regression**, **27/27 HTTP smoke**, **28/28 Google Chrome browser checks** (model/coding interception là fixture có nhãn), CLI worker/auditor/backup, Tkinter launcher và live public HTTPS crawl `https://vimicro.vn/` (HTTP 200); reviewer độc lập không phát hiện P0/P1/P2.
## 2026-12-03 — Runtime Agent tích hợp

- Gộp cấu hình AI theo dự án và 7 Agent nghiệp vụ vào hàng đợi hiện có. Schema v11 ghi kế hoạch, kết quả theo job, artifact và trạng thái duyệt. QA ràng buộc Content với phiên bản và Knowledge đã xác nhận. Đề xuất Learning lưu riêng, chờ xác nhận của owner.
- Thêm Local Bridge nhận Issue đã được chọn qua API đọc GitHub. Owner điều khiển pause/stop. Bridge chống nhập trùng và theo dõi trạng thái, phiên bản kết quả của nhiệm vụ đã nhập.
- Kiểm qua 159 regression, 36 HTTP và 38 Chrome headless với fixture, cùng rà soát độc lập. Điều kiện live và phần còn mở ghi tại [SYSTEM_INTEGRATION](docs/SYSTEM_INTEGRATION.md).

## 2026-12-02 — AI Connections theo dự án

- Bổ sung ChatGPT/Google OAuth local, mã hóa access/refresh token, migration schema v10, callback che query khỏi access log và refresh claim/coi kết quả mơ hồ là cần uỷ quyền lại. OpenAI/Gemini API key giữ lựa chọn hiện có.
- Thêm adapter Vertex, kiểm hợp đồng SSE ChatGPT, gắn router vào giới hạn ngân sách/dispatch hiện hành. Trạng thái live ghi tại [AI_CONNECTIONS](docs/AI_CONNECTIONS.md). ChatGPT inference còn BLOCKED do preview thiếu giới hạn token đầu ra bắt buộc.
- Kiểm trên môi trường tạm **129 regression, 31 HTTP và 32 Chrome checks**. Provider/OAuth fixture có nhãn. Rà soát độc lập bảo mật, phân quyền và tách dữ liệu dự án.

## 2026-11-30 — Coding agent owner và GitHub Draft PR workflow

- Thêm coding API/schema v9/registry external, policy/quota/idempotency/diagnostics, UI Lập trình và token GitHub có che trong launcher. Workflow chính thức Codex được pin, provider Vilao mặc định/OpenAI tùy chọn, skill riêng và controller hash/path/snapshot/validation/publisher tách runner. Không tự merge/deploy hoặc chạy candidate trên máy người dùng.
- Chặn env lồng nhau/hoa thường, persisted source tamper lúc kiểm thử, credential GitHub nhập nhầm vào key model; regression cho từng lỗi. Cập nhật AGENTS, tài liệu cấu hình/nguồn/nghiệm thu/roadmap và tiến độ. 113 regression, 27 HTTP, 28 Edge qua với fixture được nêu rõ; chưa có live coding/model/PR. Validator skill chưa chạy được do thiếu PyYAML.

## 2026-11-30 — Loại metadata usage không tin cậy

- Whitelist số nguyên token usage; chặn raw provider_debug/secret trong response Chat. 101 regression qua với fixture, không live-model claim.

## 2026-11-30 — Phân loại lỗi provider an toàn và hỗ trợ text parts

- Thêm `SAFE_PROVIDER_ERRORS` và `ProviderError.code` cho `ChatCompletionsProvider`, `ChatService` và `TaskService` để báo mã lỗi an toàn (`http_400`/`401`/`403`/`404`/`429`/`5xx`, `redirect_rejected`, `timeout`, `network_error`, `empty_response`, `invalid_response`, `unsafe_output`) mà không bao giờ phản chiếu raw body hay secret; bổ sung `Accept`/`User-Agent` và hỗ trợ `content` dạng danh sách text parts.
- Mở rộng `tests/test_providers.py` kiểm `http_429`, `redirect_rejected`, `empty_response`, `parts` và không lộ raw body; 100 regression và 25 HTTP smoke checks qua.

## 2026-11-30 — Cắt khoảng trắng thừa và báo lỗi cấu hình rõ hơn trên launcher

- Tự động `.strip()` khoảng trắng/xuống dòng thừa ở đầu–cuối `port`, `model`, `base_url`, `api_key` trong `scripts/start_local.py` và `aibotmanh/local_test.py`; ánh xạ `ConfigurationError` sang thông báo tiếng Việt cụ thể, không lộ secret.
- Bổ sung kiểm tra `.strip()` trong `tests/test_local_test.py`; 100 regression và 25 HTTP smoke checks qua.

## 2026-11-30 — AI Chat bền vững theo dự án và worker nền tự động

- Nâng schema additive lên v8 (`chat_messages`, `chat_usage`); thêm `aibotmanh/chat.py`, endpoint `/api/chat` (`GET`/`POST`/`DELETE`), kế toán ngân sách/usage gộp cho cả task và chat, và kiểm tra `chat_messages`/`stale_chat_reservations` trong System Auditor.
- Bật worker nền liên tục (`scripts/worker.py`) mặc định trong launcher local (`auto_worker=True`), tách luồng khởi chạy độc lập khỏi bootstrap nguồn web và chống dừng sớm khi SQLite tạm bận; mở khóa tab **AI Chat** và thêm nút **Tạo & chạy ngay** trên dashboard.
- Xử lý toàn bộ findings P2/P3 từ reviewer độc lập: đồng nhất auth/401 cho `#add-run-task`, chốt reservation khi phát sinh exception bất ngờ, chặn orphaned assistant message khi `DELETE /api/chat` diễn ra lúc đang sinh trả lời, và mở rộng kiểm thử phân quyền/isolation.
- Kiểm thử thực tế: **100 regression**, **25 HTTP smoke**, **26 Edge browser checks** (model fixture rõ ràng), `pip check`, `compileall`, `node --check` và `check_repository.py` qua.

## 2026-11-30 — Launcher bản test local, DB test riêng và hướng dẫn thao tác

- Thêm launcher cục bộ (`aibotmanh/local_test.py`, `scripts/start_local.py`, `start-test.cmd`) chạy backend thật trên `127.0.0.1` với database test riêng `data/local-test/workspace.db`, hỗ trợ bật sẵn nguồn công khai `vimicro.vn` (không ghi đè chính sách đã tùy chỉnh) và System Auditor định kỳ; không lưu token/key ra file hoặc argv và tự xóa clipboard khi đóng nếu còn giữ token phiên.
- Thêm endpoint owner-only `/api/runtime`, cấu hình `AIBOTMANH_RUN_MODE`/`AIBOTMANH_INSTANCE_ID`, cờ `recovery_available` trên `/api/tasks/{task_id}`, tab **Bắt đầu test**, banner local-test và nút phục hồi run bị treo trong dashboard; viết hướng dẫn thao tác tại `docs/LOCAL_TEST.md` và liên kết trong `README.md`, `docs/README.md`.
- Xử lý toàn bộ findings P2/P3 từ reviewer độc lập: kiểm connect probe trên `127.0.0.1` để chặn trùng cổng `0.0.0.0` trên Windows trước khi gửi token, chống bỏ sót dừng child khi gặp `OSError`, thêm guard đổi project/logout cho thao tác task, dọn sạch thông báo/ô nhập khi đăng xuất và sửa so sánh đường dẫn `.resolve()` trên Windows.
- Kiểm thử thực tế: **94 regression**, **23 HTTP smoke**, **24 Edge browser checks** (model fixture rõ ràng), `pip check`, `compileall`, `node --check` và `check_repository.py` qua.

## 2026-11-30 — Bảo vệ metadata cấu hình trước bản test local

- Chặn key/token trong model identifier hoặc decoded endpoint, control characters và owner token bị dùng nhầm làm provider key; trả lỗi cấu hình đã loại secret.
- Redact legacy usage metadata; hỗ trợ validation bằng environment mapping riêng. 84 regression/23 HTTP qua, reviewer độc lập xác nhận.

## 2026-11-30 — Public crawl theo project và pilot VIMICRO thật

- Schema v7, owner source policy, request budget/lease/fencing và Research UI/API. Crawler dùng Python stdlib, IP pinning/TLS hostname, robots bảo thủ/wildcard, không proxy/auth/JS và không auto-confirm Knowledge.
- Reviewer tìm và kiểm lại lỗi special IPv6, percent-secret/anchor, incomplete HTTP, malformed HTML, delay và rollback trạng thái blocked. Live VIMICRO homepage HTTP200 được ghi metadata/hash, không snapshot hoặc số liệu analytics giả.
- R03 partial, GSC/GA4/SERP/search chưa tích hợp; phần diagnostics vẫn là observer, không tự sửa hệ thống.

## 2026-11-30 — Agent kiểm tra runtime

- Observer đọc snapshot DB, kiểm queue/fence/budget/source integrity/secret patterns, lưu findings theo project.
- Owner-run/scoped-read/cooldown, dashboard và CLI định kỳ; không model/network/shell/tự sửa. Migration v6 và 71 regression/20 HTTP/20 Edge qua; reviewer độc lập kiểm lại.

## 2026-11-30 — Sửa lỗi từ agent rà soát độc lập

- Chặn secret trong review/legacy prompt/model output; signed64 IDs/dependencies/offsets và 422 không phản chiếu invalid input.
- Dependency cần approval hiện hành hợp lệ ở cả claim và dispatch, bao gồm revoke/expiry/hash/policy.
- 64 regression/18 HTTP checks qua; bằng chứng và giới hạn ở docs/SECURITY_REVIEW.md.

## 2026-11-30 — Khôi phục Git Auto Sync bằng tài khoản GCM có sẵn

- Push thành công toàn bộ lịch sử local đến `001c63a`; đối chiếu SHA remote bằng ls-remote, không force hoặc ghi đè thay đổi người dùng.
- Lưu cách chọn account `lexuanmanh3` khi Git Credential Manager có nhiều tài khoản vào AGENTS; cập nhật tiến độ/trạng thái delivery. Không đọc hoặc ghi token vào repository.
- Kiểm tra tài liệu/link/secret patterns và diff; GitHub Actions run `46338113365` trên `001c63a` qua đầy đủ steps. F05 vẫn chưa nghiệm thu phần container/base image.

## 2026-11-30 — Phân biệt bằng chứng hiện tại và lịch sử

- Gắn nhãn phần khởi tạo trong PROGRESS/TEST_REPORT là lịch sử; sửa mô tả JSON lỗi thời để không nhầm số kiểm thử ban đầu với 60 regression, 18 HTTP và 18 Edge hiện tại.
- Kiểm tra link/secret patterns và diff; runtime giữ nguyên. Push vẫn bị chặn bởi credential Git transport.

## 2026-11-30 — Sửa encoding và đồng nhất hướng dẫn triển khai

- Sửa các dòng mất dấu trong AGENTS/MASTER_PLAN, chỉ rõ checklist chính thức ưu tiên, cập nhật web assets/Knowledge hiện có và hướng dẫn UTF-8 trên PowerShell.
- Đồng nhất README với runtime R02. Kiểm tra tài liệu/link/secrets/diff; runtime giữ nguyên kết quả 60 regression/18 HTTP/18 browser đã được kiểm.

## 2026-11-30 — R02 versioned Knowledge và verified local retrieval

- Migration v5 thêm source snapshots/version hash, candidate/confirmed/rejected, expiry/owner attestation, rollback, purge và SQLite FTS5 project search.
- Enforce scope/role/tool và source integrity; reject credential patterns/embedded-secret URLs trước persistence/model context. Confirmed snippets dùng provenance/offset/hash; provided_not_fetched được giữ nguyên.
- Knowledge dashboard hoạt động thật; clear stale source search results/private views khi đổi project/revoke credential. 60 regression/18 HTTP/18 actual Edge checks; fixtures không là live AI/research business evidence.

## 2026-11-30 — R01 pinned OSS review và adapter contracts

- Lưu pin nguồn, manifest/license hashes và runtime declarations từ repository chính chủ; xác nhận GPTR license metadata discrepancy, n8n SUL/EE và Crawl4AI attribution gate. Không cài framework hoặc chép source vào runtime.
- Chốt contracts cho search/crawl/research/metrics/publishing/webhooks; giữ AIBotManh là nguồn task/project/approval authoritative. R01 hoàn thành review/contracts; không đánh dấu live adapter đã xong.

## 2026-11-30 — F07 dashboard thực và browser verification

- Thay dashboard CRUD cũ bằng các trang thực đọc backend: overview, office, tasks/artifacts/timeline, projects, Memory, approvals, usage/logs/settings; quyền controls theo owner/editor/reader và module chưa có backend disabled rõ.
- Static JS/CSS riêng với CSP, no-store/private APIs, fixed asset paths; ngăn stale detail/project response và giữ đúng busy/loading state. Không synthetic agent activity hoặc phần trăm giả.
- 52 regression/14 HTTP/14 actual Edge checks qua. Browser model là fixture, database/profile tạm, không sử dụng cookies hoặc dữ liệu nghiệp vụ. F07 basic đạt; full U01 và live integrations chưa đạt.

## 2026-11-30 — F06 capabilities, project manager và context

- Thêm registry có version/tool/schema/limits và actual worker lease state; role không tự cấp tool. Chặn Design chưa có adapter thay vì trả text rồi gọi là image.
- Thêm manager API tạo task từ explicit/name-resolved project; ambiguity yêu cầu làm rõ, scoped credential không thấy project khác.
- Keyword-ranked, byte-bounded project Memory context; giới hạn nguồn/manual-unverified được ghi rõ. 51 regression/14 HTTP checks qua với mock draft có nhãn, chưa live model/SEO/research.

## 2026-11-30 — F05 config/CI/container preparation (partial)

- Runtime/body size validation, startup auth check, readonly DB readiness; worker lease config. Thêm CI với official action pins/read-only permissions và bộ config Docker local non-root, không tự chọn/pull base image.
- Thêm reviewed Linux x86_64 CPython 3.14 wheel lock và evidence; 46 regression/14 HTTP checks qua.
- F05 còn BLOCKED ở container build/run/base-image approval và CI remote; không coi config file tồn tại là deployment thành công.

## 2026-11-30 — F04 enforced policy, budgets và version approvals

- Migration v4 thêm artifact versions, exact approval bindings, project tool policy và atomic request/output-token budgets; provider usage được đối soát hoặc đánh dấu unknown giữ reservation bound.
- Cả sync/queue đều qua policy; owner-only budget/tool updates, approval/revoke, project-scope GET APIs; no-store cho API chứa dữ liệu riêng.
- Review API yêu cầu exact artifact_version_id; dashboard hiện tại đã gửi ID này, tránh duyệt bản cũ. 43 regression/14 HTTP checks qua; chưa priced cost ledger hoặc publishing.

## 2026-11-30 — F03 durable queue, cancellation và worker

- Migration v3 thêm jobs, dependency graph và project pause. API enqueue/dedup/jobs/cancel/dependencies/pause/owner worker tick; CLI worker thực thi từ persisted jobs.
- Lease/heartbeat/attempt fence và bounded pre-dispatch backoff; crash sau dispatch bị blocked để đối soát thay vì blind retry. Missing credential là blocked, không success giả.
- 35 regression/14 real HTTP smoke checks qua, có subprocess restart, concurrency/dedup/cancellation/late result và dependency gates. Chưa hỗ trợ distributed deployment hoặc publishing.

## 2026-11-30 — F02 backend modules và scoped credentials

- Tách API, authentication/authorization, schemas và domain task khỏi app.py; thêm app factory, giữ API draft hiện có.
- SQLite migration v2 giữ dữ liệu v0/v1; thêm credential theo project reader/editor, hash-only storage, owner issuance/revoke, bảo vệ mọi retrieval/action và owner-only approval.
- 25 regression và 8 HTTP smoke qua; kiểm isolation/role/revoke/restart và bảo toàn migration. Không gọi đây là PostgreSQL RLS hoặc live AI qualification.

## 2026-11-30 — F01 audit theo bộ đặc tả chính thức

- Merge nguyên commit tài liệu upstream `fb425cd` với lịch sử local; giải conflict AGENTS bằng giữ chỉ dẫn chính thức và quy tắc an toàn/Auto Sync.
- Đưa SYSTEM_BLUEPRINT, SYSTEM_SIMULATION, UI_SPECIFICATION và MASTER_TASKS vào nguồn phát triển chính; khôi phục nội dung MASTER_PLAN chính thức và liên kết tài liệu triển khai.
- Audit từng nhiệm vụ/kịch bản tại `docs/IMPLEMENTATION_AUDIT.md`; đánh dấu F01 bằng bằng chứng thật: 20 regression, 8 HTTP smoke, pip check và repository checks qua.
- Git push đang BLOCKED vì credential Git transport chưa có; không force hoặc rewrite lịch sử để vượt chặn.

## 2026-11-30 — Git Auto Sync

- Thêm quy trình Git Auto Sync bắt buộc vào `AGENTS.md` cho mọi phiên: kiểm tra thay đổi, kiểm thử, cập nhật tiến độ/changelog, rà dữ liệu nhạy cảm, commit, push và xác minh SHA remote.
- Ghi rõ repository chính thức, đồng bộ theo nhánh hiện tại, không force push/ghi đè thay đổi người dùng/xóa lịch sử/commit rỗng; hướng dẫn xử lý conflict và báo nguyên nhân sync thất bại.
- Cập nhật `PROGRESS.md`, thay hướng dẫn cũ chỉ commit local khi được yêu cầu; không mở rộng quyền auto sync sang triển khai hoặc publish dịch vụ khác.
- Kiểm thử: 20/20 regression qua; dependency consistency, local Markdown links/secret patterns (48 file văn bản) và diff whitespace checks qua. Warning deprecation HTTPX/TestClient hiện có không làm test thất bại.
- Kết quả push được báo kèm commit ID sau khi đối chiếu SHA remote; không coi commit local là đã đồng bộ.
- Ghi nhận trở ngại Git CLI chưa có credential cho repository private; kết nối GitHub của ứng dụng đọc được remote nhưng không thay thế xác thực Git transport trên máy.

## 2026-11-30 — Khởi tạo nền tảng (`0b7a65d`)

- Audit V1, kiểm tra môi trường và nghiên cứu nguồn chính thức; thêm kiến trúc, tiêu chí nghiệm thu, roadmap P0–P3, hướng dẫn Codex và workflow VIMICRO.
- Sửa nền xác thực/validation/database lifecycle/project scope/review; thêm provider boundary, task recovery/fencing, migration và SQLite backup/restore.
- Thêm dependency wheel/hash locks, công cụ kiểm tra repository và bộ kiểm thử. Báo cáo khởi tạo: 20 regression và 8 HTTP smoke checks qua; không dùng kết quả mock để tuyên bố năng lực AI/Research/SEO thật.
