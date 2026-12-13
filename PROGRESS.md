# Tiến độ AIBotManh

## 2026-12-13 — O05, candidate trên nhánh riêng

Khôi phục kiểm tra DAG từ diff O05 chưa push trên baseline `b164acd`, tích hợp vào `dbc3079`.
Đã thêm thực thi bước độc lập có giới hạn, claim nguyên tử, chặn phụ thuộc không thành công,
checkpoint schema v17 và resume QA từ bản nháp Content đã lưu. Agent Registry/API/UI hiển thị
trạng thái từng bước. Budget, QA độc lập và duyệt đúng phiên bản tiếp tục dùng các gate hiện có.

14 kiểm thử O05 tập trung và 37 HTTP smoke đạt; reviewer độc lập đã kiểm lại. Ca restart thật
đã phát hiện và sửa việc thread chạy trước commit claim. Browser smoke local trên Edge và Chrome
dừng trước assertion với `CDP timeout: Page.navigate`; giữ sandbox. CI push `49070786301` và
CI PR `49070861596` của `d51e740` đều PASS Linux/Windows, mỗi nền tảng 71 browser/37 HTTP.
Hồi quy local/Windows đạt 268 PASS, 4 SKIP; Linux đạt 271 PASS, 1 SKIP PostgreSQL.
O05 runtime SQLite/fixture đủ bằng chứng trên candidate, checklist nhánh này **24/41 (58,5%)**.
`main` còn **23/41 (56,1%)** tới khi owner review/tích hợp [Draft PR #12](https://github.com/lexuanmanh3/aibotmanh/pull/12).
Kết quả và giới hạn ở [TEST_REPORT](docs/TEST_REPORT.md).
[Thiết kế và giới hạn](docs/O05_ORCHESTRATION.md).

## 2026-12-13 — Phân quyền editor

Đã chạy 70 kiểm tra trình duyệt/API với Chromium sandbox qua user namespace và 4 kiểm thử test_authorization.py. Tất cả đều đạt.

## 2026-12-12 — Playwright với API và luồng nghiệp vụ

Playwright đã chạy với user namespace, Chromium 156 và SQLite tạm. Đạt 64 kiểm tra trong bộ trình duyệt/API và 36 kiểm tra HTTP riêng. Chi tiết tại docs/TEST_REPORT.md.

## 2026-12-12 — Chromium sandbox trên Codex Cloud

Đã chạy `python scripts/playwright_sandbox_smoke.py` với quyền tạo user namespace trên Codex Cloud. Chromium 156 báo Namespace, PID, Network và Seccomp-BPF bật. Form đăng nhập từ tệp cục bộ chặn token trống. Chưa kiểm tra API trong bài này.

## L02 — Nguồn đầy đủ của năm Skill SEO (2026-12-09)

- Lưu toàn bộ năm thư mục đã chọn và giấy phép MIT tại
  [third_party/marketingskills](third_party/marketingskills/README.md). Đối chiếu 28 file
  từ Git commit đã ghim. Giữ cả tài liệu tham chiếu và ca đánh giá gốc.
- Dashboard dùng `seo-audit` nội bộ. Bốn Skill còn lại chờ tích hợp với dữ liệu hoặc công cụ
  tương ứng. [Kiểm chứng](docs/TEST_REPORT.md)

## R04 và L02 — Skill SEO kỹ thuật (2026-12-09)

- Mục Skills chạy `seo-audit` qua hàng đợi của dự án theo SHA-256 manifest. Worker đọc
  metadata crawl đã lưu, ghi báo cáo có URL, thời điểm, hash, mức ưu tiên và đề xuất.
  Tạo và xếp lại lượt Skill cần quyền owner.
- Kiểm thật một trang công khai VIMICRO trong database tạm. HTTP 200 và một báo cáo được lưu
  để duyệt. Bốn Skill khác xuất hiện dưới dạng ứng viên kèm điều kiện còn thiếu.
  [Luồng sử dụng](docs/SYSTEM_INTEGRATION.md#skills-seo) · [Kiểm thử](docs/TEST_REPORT.md)

## Issue #7 — Hợp đồng Tool Registry cho Knowledge (2026-12-08)

- Danh mục owner hiển thị JSON Schema đầu vào/biên nhận, phiên bản và SHA-256 của phép kiểm
  `knowledge.read`. API xác thực biên nhận theo cùng schema. Phạm vi vẫn dùng quyền dự án và
  agent khai báo hiện có. Quyền riêng có thể cấu hình cho từng agent và vòng đời Skill còn mở.
  [API](docs/DATA_API.md) · [Kiểm thử](docs/TEST_REPORT.md)

## Issue #7 — Cách ly nguồn báo cáo Auditor (2026-12-08)

- Lượt monitor thật xác nhận API/DB, lease và queue. Phát hiện launcher cũ ghi báo cáo Auditor
  vào cùng DB và gây cảnh báo model cho LaunchAgent đang dùng Vilao. Controller hiện lọc báo cáo
  theo phiên API. Lịch sử tổng hợp còn đủ. Monitor chờ Telegram bắt đầu polling trước khi ghi
  snapshot đầu. [Vận hành](docs/SYSTEM_AUDITOR.md) · [Kiểm thử](docs/TEST_REPORT.md)
- Antigravity CLI 1.5.25 trả quota JSON, và `agy acp` bắt tay ACP v1 qua stdio trong thư mục tạm.
  Chưa mở session hay gửi prompt. Cổng runner tự nhận Issue đã phê duyệt còn mở ở O06/C01c.

## Issue #7 — Giám sát theo giờ và kiểm runner (2026-12-08)

- LaunchAgent dùng vòng lặp hiện có để lấy snapshot API/SQLite readiness, báo cáo Auditor,
  lease worker, hàng đợi, MCP/OpenClaw, Telegram và CI push main. Bản ghi giữ SHA và trạng thái
  `PASS/FAIL/SKIP/BLOCKED`. Lỗi có thể tạo biên nhận OP01 qua cùng bot. Quota coding và phê duyệt
  giữ riêng với giám sát. [Vận hành](docs/DEVELOPMENT_CONTROLLER.md) · [Kiểm thử](docs/TEST_REPORT.md)
- `agy` 1.5.25 hiện có, hỗ trợ CLI headless và lệnh đọc quota trả JSON từ tài khoản hiện có.
  Chưa nghiệm thu adapter nhận Issue với cách ly và claim theo SHA. OpenClaw chưa bật vì cây dependency
  đang xét có 5 cảnh báo npm severity cao. Google Sheets live chờ quyền Người xem.

## Issue #7 — Biên nhận tiến độ và chặn giao trùng (2026-12-08)

- Controller đưa thông báo hoàn thành, lỗi, blocker hoặc cần xem xét vào hàng đợi riêng. Bot đã
  ghép gửi cùng vòng polling. Biên nhận khóa theo nhiệm vụ, SHA và kết quả. CI thành công phải
  là push `main` đúng SHA. Kết quả gửi mơ hồ giữ để đối soát, chỉ thử lại giới hạn Telegram đã xác nhận.
- #5/#6 có bản sửa trên `main`. #7 là Issue điều phối. Ba số này bị loại khỏi intake, kể cả đợt
  đã lưu. #4 tiếp tục dành cho Codex. [Vận hành](docs/DEVELOPMENT_CONTROLLER.md) · [Kiểm thử](docs/TEST_REPORT.md)

## Issue #7 — Khôi phục AI và chuẩn bị MCP Google Sheets (2026-12-08)

- LaunchAgent dùng lại kho khóa riêng bên cạnh SQLite. VIMICRO đã xác minh catalog và một
  lượt inference Vilao trong giới hạn dự án, System Auditor trả `ok` với cấu hình AI đã lưu.
- MCP nội bộ ghim một nguồn Google Sheets theo project và dùng adapter chỉ đọc hiện có. Lượt
  Uvicorn qua socket thật dùng dữ liệu Sheets fixture. Nghiệm thu workbook thật đang chờ tài
  khoản dịch vụ có quyền Người xem. OpenClaw có đường nạp token riêng từ Keychain cho loopback.
  Gateway vẫn chưa bật. [Báo cáo](docs/TEST_REPORT.md) · [Issue #7](https://github.com/lexuanmanh3/aibotmanh/issues/7)

## T02 — MCP Streamable HTTP cho server local (2026-12-08)

- Tích hợp client MCP theo project, quyền owner và phiên bản `2025-11-25`. Dashboard đọc danh
  mục thật qua HTTP và thử tool được owner ghim tên, schema, tham số. Quyền mặc định tắt. Đã
  kiểm bằng server loopback fixture và API thật. Nghiệm thu connector cụ thể chờ địa chỉ runtime,
  tool đã review và credential nếu server yêu cầu. [Cấu hình và API](docs/DATA_API.md#mcp-streamable-http-theo-dự-án)

## T01 — Tool Registry nội bộ và kiểm tra Knowledge (2026-12-07)

- Danh mục trong Cài đặt đọc quyền dự án và agent registry hiện có. Owner có thể bật/tắt
  quyền và thử `knowledge.read` trên dữ liệu đã xác nhận. API kiểm agent, project, quyền và pause.
- Schema v16 ghi biên nhận metadata theo dự án. Rà soát độc lập kiểm nâng SQLite v15 trên bản
  sao, chạy lại migration, integrity, foreign keys, backup/restore và mô phỏng adapter PostgreSQL.
  Cổng tiếp theo là quản lý Skill candidate theo `SKILL.md`, gắn dependency Tool và kiểm duyệt phiên bản.
  [API và biên nhận](docs/DATA_API.md#tool-registry-nội-bộ--schema-v16)

## O03 — Đọc danh mục OpenClaw theo agent (2026-12-07)

- Thêm API và giao diện owner đọc Tools lõi và metadata Skills theo agent đã gán. Kiểm quyền
  dự án, scope `operator.read`, ID Gateway trả và revision trước khi hiển thị. Registry từ Gateway
  dùng để quan sát. Bản test hiện tại dùng WebSocket fixture và browser thật. Bản OpenClaw đã
  review chưa có sẵn trong môi trường kiểm thử này nên lượt khám phá stock Gateway còn chờ.
- Đối chiếu thứ tự OpenClaw → Tools → Skills → MCP → Agent/Workflow. O05 giữ phạm vi Issue #4.
  [Checklist và điều kiện](docs/MASTER_TASKS.md)

## R03 — Báo cáo lượt Research hết lease (2026-12-07)

- Sửa trực tiếp Issue #6. API bổ sung lý do `lease_expired_no_automatic_retry` trong phản hồi
  danh sách, giữ báo cáo đã lưu và không phát sinh lượt crawl. Đã kiểm trạng thái còn lease,
  trạng thái kết thúc và cách ly dự án. Search, GSC, GA4 và SERP vẫn là các cổng riêng của R03.
  [Báo cáo kiểm thử](docs/TEST_REPORT.md)

## F05 — Kiểm định danh runtime local-test (2026-12-07)

- Sửa trực tiếp Issue #5. Runtime từ chối cấu hình `local-test` thiếu ID hoặc có ID sai định
  dạng. Launcher và fixture Chrome đã cấp ID hợp lệ. Hồi quy, HTTP và Chrome đạt trên Mac.
  F05 còn các cổng Docker và diễn tập backup/restore trên môi trường được duyệt.
  [Báo cáo kiểm thử](docs/TEST_REPORT.md)

## Phát hành lại yêu cầu duyệt Local Codex đã hết hạn (2026-12-07)

- Đối chiếu Telegram và state thật. Yêu cầu phục hồi Issue #5 hết hạn trước khi được nhận.
  Đợt Issue #6 độc lập cũng hết hạn. Controller có thể phát hành lại yêu cầu chưa dùng
  của Issue #5 với ID và hạn mới, giữ nguyên biên bản và quyền duyệt theo SHA.

## Local Codex Runtime (2026-12-07)

- Development Controller lưu chế độ ChatGPT local và giữ cơ chế duyệt Telegram, kiểm SHA,
  phạm vi Issue và chống nhận trùng. Bản sửa đi qua review riêng và validator GitHub trước
  khi publisher có thể tạo Draft PR. Hết hạn mức ChatGPT sẽ tạm dừng từ hàng đợi.
- Codex CLI thật trả JSON từ tài khoản ChatGPT trong sandbox macOS. Đã xác minh sandbox chặn
  shell và tiến trình con. Hồi quy, HTTP và Chrome đạt. Xem kết quả theo từng giai đoạn.
  [Báo cáo kiểm thử](docs/TEST_REPORT.md)
- Fixture Chrome tạo mã phiên riêng cho lần khởi động `local-test` của F05. Controller có thể
  xin duyệt một lượt phục hồi trên SHA mới và giữ lịch sử lượt cũ để đối soát.

## Đối chiếu backlog Autonomous Development (2026-12-07)

- Đối chiếu 41 tiêu chí với báo cáo và module hiện tại. Có 23 ô đã đánh dấu và 18 ô mở.
  Chuẩn hóa `OP01` cho mục vận hành và đánh dấu rõ dòng tổng hợp để `R03` được nhận diện
  riêng. Đã ghi thứ tự phụ thuộc và giữ Issue O05 cho Codex. [Checklist](docs/MASTER_TASKS.md)
- Đọc Auditor VIMICRO qua API thật. Báo cáo `attention` có một cảnh báo `model_not_configured`,
  phạm vi quét hoàn tất. Đây là cấu hình model của runtime local, tách với worker GitHub.
- Coding Agent đang bật, đã nạp token và không có lượt coding. GitHub vẫn trả 403 khi tạo
  nhãn nhận việc. Pilot F05 có hai đường dẫn hợp lệ và lỗi định danh đã tái hiện.

## Khôi phục API macOS và System Auditor (2026-12-07)

- Khởi động LaunchAgent API trên `127.0.0.1:8000` với database VIMICRO hiện có. `/ready`
  đạt, xác thực owner hoạt động và Auditor đã lưu một báo cáo thật có trạng thái `attention`.
  Nạp lại controller để dùng khóa API ngẫu nhiên riêng theo cổng trong Keychain. Controller
  đọc và làm mới báo cáo theo project. Bot tiếp tục dùng liên kết hiện có.
- Kiểm repo chính thức. Hai Issue mở đã dành cho Codex, nhãn nhận việc chưa có. Đã xác định
  một hạng mục kiểm cấu hình F05 độc lập để thử coding. GitHub kết nối hiện chỉ đọc,
  runtime chờ token owner GitHub được giới hạn theo repo. [Hướng dẫn](docs/DEVELOPMENT_CONTROLLER.md)

## Autonomous Development theo đợt (2026-12-07)

- Controller đọc checklist trên `main` và chỉ đề xuất Issue chưa nhận có mã nhiệm vụ rõ ràng.
  Mỗi lần duyệt trên Telegram cố định tối đa ba Issue trong 24 giờ. Phụ thuộc, phiên bản Issue,
  phạm vi và SHA được kiểm lại trước khi gửi. Local Bridge và Coding Agent chặn claim trùng
  trong cùng cơ sở dữ liệu. Controller tự dừng khi checklist và CI đúng SHA `main` đều đạt.
- Publisher đối chiếu SHA sau tạo branch và dispatch CI cho ứng viên. Các kết quả CI được ghép
  theo nhánh và SHA. Owner vẫn review Draft PR trước tích hợp.
- LaunchAgent thật đang chạy, Telegram đã nhận lệnh tiếng Việt qua token Keychain. Pilot đọc
  checklist GitHub thật thấy 18 ô mở, không thấy Issue đủ điều kiện, và chạy thành công lượt
  verify đã duyệt trên bản sao `3596ac8`. Lượt model và Draft PR do controller tạo vẫn chờ API
  local, credential coding và một Issue chưa được dành cho Codex. 211/212 regression,
  36 HTTP và 51 Chrome đạt. [Báo cáo kiểm thử](docs/TEST_REPORT.md)

## Lệnh Telegram, nhận Issue và vận hành trên Mac (2026-12-07)

- `/help` và `/tasks` đã có phản hồi. Chín lệnh và năm câu mẫu tiếng Việt đọc dữ liệu
  hoặc điều khiển hàng đợi theo liên kết owner. `/stop` hủy duyệt còn chờ và bot vẫn nghe
  `/resume`. Báo cáo hiển thị số việc, kết quả kiểm tra và mã lỗi đã ghi nhận.
- Có thể bật nhận Issue owner theo project. Workflow giữ duyệt SHA/phạm vi, quota, kiểm tra
  ứng viên độc lập và Draft PR. Tùy chọn sửa một lượt khi bản gốc qua regression và ứng viên
  lỗi regression. Sau review hoặc kết quả lỗi rõ ràng, controller xét việc kế tiếp.
- Mac qua 209/210 regression, bỏ qua một PostgreSQL fixture, 36 HTTP và 51 Chrome. Đã
  kiểm plist bằng `plutil` và đọc endpoint Issue thật, kết quả không có Issue mang nhãn.
  LaunchAgent chưa nạp. Liên kết Telegram cũ còn lưu, lần xác minh bot mới và workflow
  coding có model thật còn chờ nghiệm thu. [Hướng dẫn](docs/DEVELOPMENT_CONTROLLER.md)

## Khắc phục Telegram im lặng khi chạy controller (2026-12-07)

- Runtime cũ đang `paused` và có heartbeat, owner đã liên kết nhưng tiến trình `run` chưa
  bật Telegram. Bản sửa tự nạp Telegram với liên kết cũ và giữ lệnh điều khiển khi paused.
- Thêm chẩn đoán đúng nguồn token, webhook, xung đột poller, offset, lệnh được xác thực và
  lỗi phản hồi. Trạng thái và log chỉ ghi mã chẩn đoán an toàn. [Hướng dẫn](docs/DEVELOPMENT_CONTROLLER.md)

## Development Controller (2026-12-06)

- Controller chạy riêng với Telegram Control Center, setup ghép cặp, hàng đợi và phê duyệt lưu
  bền vững. Có CLI và LaunchAgent theo xác nhận. Coding dùng chung workflow GitHub hiện có.
- Đã audit GitHub thật. Issue #3 là preflight chỉ đọc, #4 chưa mang nhãn nhận việc của
  controller. CI baseline `8d8d9db` thành công. Pilot kiểm tra thật trên bản sao sạch của
  commit đó đã qua repository scan, regression và HTTP smoke.
- Telegram live và launchd chờ owner ghép bot/cấp quyền chạy. Coding live qua controller và
  Antigravity CLI còn chờ cấu hình runner và phạm vi Issue đã duyệt. Các mục nghiệp vụ vẫn
  theo tiêu chí nghiệm thu hiện có. [Hướng dẫn](docs/DEVELOPMENT_CONTROLLER.md)

## Đọc Google Sheets cho kế hoạch SEO tuần (2026-12-06)

- Owner thêm các nguồn bằng link tab và vùng ô, kiểm tra dữ liệu qua Xem trước và chọn nguồn
  cho AI Chat. Câu trả lời lưu vùng, số dòng và thời điểm đọc. Lượt có Sheets chỉ hiển thị
  cho owner. App tiếp tục dùng kết nối AI và ngân sách của dự án.
- Qua 188 regression, 36 HTTP smoke và 51 kiểm tra Chrome. Nâng cấp SQLite và PostgreSQL
  v14 → v15, chạy lại migration và khôi phục dump PostgreSQL bằng dữ liệu fixture.
- Xác định được tab VIMICRO **Internal Link SEO Review** qua Google Drive connector. Runtime
  AIBotManh còn chờ tài khoản dịch vụ được quyền Người xem trước khi chạy với dữ liệu SEO thật.
  [Hướng dẫn](docs/GOOGLE_SHEETS.md) · [Kiểm thử](docs/TEST_REPORT.md)

## Chọn và chạy thử model từ dashboard (2026-12-06)

- Tách phần cấu hình và trạng thái đang dùng. Owner tải catalog Vilao, OpenAI hoặc Gemini,
  chọn model và xác nhận bằng **Lưu cho dự án**. Nút **Chạy thử model** dùng một câu cố định,
  kiểm ngân sách và ghi Usage riêng.
- VIMICRO local đã tải catalog Vilao và nhận được phản hồi thử khi yêu cầu `claude-opus-5`.
  Kiểm tra dùng đúng khóa đã lưu cho dự án và ghi một lượt vào ngân sách.
  [Báo cáo kiểm thử](docs/TEST_REPORT.md)

## PostgreSQL cho VPS (2026-12-06)

- API, worker và System Auditor hỗ trợ PostgreSQL qua `AIBOTMANH_DATABASE_URL`. Launcher Mac
  dùng SQLite. Công cụ nhập giữ ID, thứ tự lượt chạy và bản mã credential, đồng thời xây lại
  chỉ mục Knowledge. Khi nhập lỗi, database đích rollback.
- Kiểm trên PostgreSQL 18.7 thật với dữ liệu fixture. Qua 181 regression, 36 HTTP smoke mỗi
  backend và 45 kiểm tra Chrome trên SQLite. Kiểm nhiều worker không nhận trùng, ngân sách chung
  Chat/worker, nhập SQLite v13 và khôi phục từ dump. VPS và dữ liệu nghiệp vụ còn chờ database
  đích. [Hướng dẫn](docs/POSTGRESQL.md)

## Nhập API key trong dashboard (2026-12-06)

- Owner nhập API key và Model ID cho Vilao, OpenAI hoặc Gemini ngay trong **Cấu hình AI**.
  SQLite v14 lưu bản mã theo dự án và phương thức. Launcher Mac cấp khóa mã hóa riêng cho
  API và worker, dùng lại khi mở lại cùng workspace.
- Mac qua 180 regression, 36 HTTP smoke và 45 kiểm tra Chrome, gồm lưu khóa thử nghiệm
  trong dashboard và đọc cấu hình sau khi khởi động lại. Vilao live chưa được gọi.
  [Hướng dẫn](docs/AI_CONNECTIONS.md)

## Hiển thị phương thức kết nối AI (2026-12-06)

- Trang **Cấu hình AI** hiển thị ngay các phương thức. Ô nhập và hướng dẫn thay đổi theo lựa
  chọn, có lối tắt sang cấu hình Gateway. Xác minh server local hiện tại phục vụ tài nguyên mới.
- Mac qua 178 regression, 36 HTTP smoke và 44 kiểm tra Chrome. Kiểm thử UI bằng cấu hình và
  model fixture. [Hướng dẫn kết nối](docs/AI_CONNECTIONS.md)

## O04 Quản lý agent OpenClaw (2026-12-06)

- Owner có thể tạo, đọc trạng thái Gateway, sửa và xóa agent của từng dự án trong **Cài đặt**.
  Quyền ghi Gateway mặc định tắt. Lưu quyền sở hữu và revision trong SQLite v13, chặn xóa agent
  có lượt chạy và đối chiếu theo ID khi Gateway mất xác nhận. Việc chọn agent cho Chat và bản
  nháp vẫn cần owner lưu cấu hình.
- Mac qua 178 regression, 36 HTTP smoke, 40 kiểm tra Chrome và 52 kiểm tra Chrome với Gateway
  OpenClaw 2026.12.2 thật chạy tạm. Model dùng fixture. Vilao live, Docker/VPS, ACP và thực thi
  công cụ vẫn **BLOCKED**. [Báo cáo kiểm thử](docs/TEST_REPORT.md)

## Cấu hình Vilao cho AI Chat (2026-12-06)

- Launcher có chế độ `vilao` với endpoint cố định và gợi ý Model ID `claude-opus-5`. Owner có
  thể lưu phương thức và Model ID theo dự án trong Cấu hình AI. Server và worker dùng khóa
  `AIBOTMANH_VILAO_API_KEY` riêng cho Chat và tác vụ bản nháp.
- Kiểm launcher Tk, quyền theo dự án, endpoint cố định, metadata, Chat và usage bằng fixture.
  Mac qua 174 regression, 36 HTTP smoke, 39 kiểm tra Chrome và 46 kiểm tra Chrome qua OpenClaw.
  Vilao thật vẫn chờ API key và
  lần kiểm tra được owner cấp quyền. [Hướng dẫn](docs/AI_CONNECTIONS.md)

## Hợp nhất phát triển trên main (2026-12-06)

- Hợp nhất Agent capabilities, Cấu hình AI/OAuth và workflow/Local Bridge với OpenClaw trên
  `main`. Owner chọn `main` cho các phiên phát triển trực tiếp. Luồng Content dùng OpenClaw khi
  dự án đã bật, hoặc provider trực tiếp theo cấu hình dự án. Hàng đợi, ngân sách, hủy và phê duyệt
  giữ cùng cơ chế, kể cả lượt đang đối soát sau khi workflow bị tạm dừng.
- Schema v12 hợp nhất các bảng và giữ dữ liệu của OpenClaw v10, AI/OAuth v10 và workflow v11.
  Lock macOS dùng cùng bộ wheel OAuth đã đối chiếu PyPI, SHA-256, giấy phép và OSV.
- Mac ARM64 qua **171 regression, 36 HTTP smoke, 38 kiểm tra Chrome và 45 kiểm tra Chrome qua
  Gateway thật**. Test dùng fixture cho model, OAuth và GitHub Issues. Xem
  [báo cáo kiểm thử](docs/TEST_REPORT.md). Kết nối provider, OAuth và GitHub Issues live còn cần credential
  riêng và lần nghiệm thu được duyệt.

## Kiểm thử lại trên Mac (2026-12-05)

- Chrome smoke mở dashboard bằng `Page.navigate` sau khi kết nối DevTools. Bài kiểm OpenClaw giữ
  home tạm cho Gateway và cho Chrome dùng môi trường tài khoản hệ điều hành với profile tạm.
- Trên macOS ARM64, 122 regression, 27 HTTP smoke, 28 kiểm tra Chrome thường và 35 kiểm tra
  Chrome với OpenClaw 2026.12.2 qua. OpenClaw chạy thật trên loopback với model fixture.
  [Báo cáo kiểm thử](docs/TEST_REPORT.md)

## Hồi quy OpenClaw trên Windows CI (2026-12-05)

- Run [47476472327](https://github.com/lexuanmanh3/aibotmanh/actions/runs/47476472327) lỗi một ca
  khi kết nối lại fixture đã tắt. Windows trả timeout trong khi test chỉ chấp nhận lỗi kết nối.
- Test chấp nhận hai lỗi transport hợp lệ, kiểm HTTP 502, không phản chiếu token, không dispatch
  và cả ba khoản dự trữ đều được giải phóng. Trên macOS đã chạy lại 122 regression, 27 HTTP smoke,
  pip check, repository và diff checks thành công.

## O03 — OpenClaw cho AI Chat và agent tạo bản nháp (2026-12-05)

- Thêm adapter WebSocket protocol 4, schema v10 và API owner-only. Owner bật OpenClaw theo dự án,
  kiểm tra Gateway trong Cài đặt và chọn một agent chỉ sinh văn bản. AI Chat và worker dùng chung
  adapter, quyền dự án, Memory, Knowledge, các bước duyệt và ngân sách sẵn có.
- Lưu tham chiếu phiên và lượt trước khi gửi. Kết nối lại chỉ để đọc đối soát. Hủy gửi qua WebSocket
  khởi tạo lượt và ghi riêng xác nhận của Gateway. Usage chưa xác định giữ mức dự trữ, kết quả
  đến muộn sau hủy không được lưu. Gateway token dùng môi trường hoặc ô kiểm tra một lần.
- **122 regression, 27 HTTP smoke và 35 kiểm tra Chrome** qua. Có Gateway OpenClaw 2026.12.2 thật
  trên loopback với model fixture, bao gồm phản hồi Chat, tác vụ qua worker, hủy và đối soát token.
  Fixture giao thức kiểm sai token, mất kết nối/mất ACK, timeout, không gửi trùng, quyền theo dự án
  và hủy đến muộn. Migration v9→v10, kiểm integrity/FK và backup/restore DB tạm đều qua.
- Vilao live, Docker/VPS, ACP và thực thi công cụ vẫn **BLOCKED**. Hướng dẫn [OpenClaw](docs/OPENCLAW_INTEGRATION.md)
  và [báo cáo kiểm thử](docs/TEST_REPORT.md) ghi cách tái hiện.

## OpenClaw integration — Milestone 1 (research) và Milestone 2 (PoC) (2026-12-05)

- Nghiên cứu nguồn chính thức (docs.openclaw.ai, npm registry, OSV): Gateway WS protocol v4
  (handshake, auth token, roles/scopes, `hello-ok.features.methods`), RPC `sessions.*`/`chat.*`
  (list/create/send/abort/history/subscribe), custom provider `models.providers` với
  `api: "openai-completions"` cho Vilao/[OI], multi-agent (`agents.entries`, workspace riêng,
  `operator.admin` cho quản trị), skills gating, Docker compose, ACP cho [CC]/Codex.
  Tài liệu: `docs/OPENCLAW_RESEARCH.md`, quyết định kiến trúc: `docs/OPENCLAW_INTEGRATION.md`,
  task checklist: O-series trong `docs/MASTER_TASKS.md`, blueprint đã cập nhật.
- PoC thực tế trong thư mục tạm (HOME/npm cache cách ly, không Docker): cài `openclaw@2026.12.2`
  bằng `--ignore-scripts` (OSV: không advisory); Gateway loopback 18789 + token auth; WS không token
  bị từ chối (`NOT_PAIRED`); connect protocol 4 thành công; `agents.create` (cần `operator.admin`,
  `{name}`), `sessions.create`, `chat.send` (runId, idempotencyKey), `chat.abort`, `chat.history`,
  `tools.effective` chạy thật. Không cấu hình model → transcript ghi "No model is configured"
  (không giả thành công). Provider fixture local có nhãn (KHÔNG phải Vilao) trả lời được qua
  `chat.history`; `contextWindow` nhỏ gây "Context overflow". Bằng chứng:
  `docs/reports/openclaw-poc.json` (không chứa token).
- **BLOCKED**: Vilao live (thiếu base URL/key), tool-execution roundtrip chưa xác minh, Docker/VPS
  (không có daemon), ACP [CC]/Codex (chưa đọc permission modes). Phát hiện bảo mật: Node 24.19.0
  dưới mức vá khuyến nghị 24.22.1+ (eMudhra 10/2026) — phải nâng trước production.
- Milestone 3 (adapter/API/UI) chưa bắt đầu; chưa có code AIBotManh nào gọi OpenClaw.

## Triển khai và kiểm thử tương thích macOS ARM64 (2026-12-02)

- Kiểm tra toàn diện môi trường macOS 26.5.2 ARM64 (Apple M1, 8 GiB RAM): Python mặc định `/usr/bin/python3` (3.9.6) không đáp ứng Python >= 3.10 và wheel lock 3.14; đã triển khai CPython `3.14.10` (xác minh SHA256 chính thức) trong user-space, tạo `.venv` và sinh/kiểm tra bộ lock wheel macOS ARM64 (`requirements-macos.lock.txt`, `requirements-dev-macos.lock.txt`, `requirements-macos.txt`, `requirements-dev-macos.txt`) qua `scripts/review_dependencies.py` (14 runtime / 17 dev wheel khớp PyPI SHA256, 0 OSV/PyPI advisory).
- Sửa các điểm chưa tương thích macOS mà vẫn bảo toàn 100% hành vi Windows: nhận diện Google Chrome/Edge/Chromium/Brave theo nền tảng trong `scripts/browser_smoke.cjs`, chọn `.venv/bin/python` & allowlist `TMPDIR` không lộ secret trong `scripts/coding_pipeline.py`, font tiêu đề tương thích macOS trong `scripts/start_local.py`, bổ sung launcher `start-test.command` (mode `0755`, không tự cài gói hay ghi secret) và thêm regression test trong `tests/test_coding.py`.
- Kiểm thử thực tế trên macOS: **114/114 regression**, **27/27 HTTP smoke**, **28/28 Google Chrome browser checks** (model & coding 422/retry là fixture có nhãn), `pip check`, `compileall`, `node --check`, `sh -n start-test.command`, `check_repository.py` (0 vấn đề) và `git diff --check` đều qua. Đã chạy thực tế CLI `worker.py --once`, `system_auditor.py --project-id 1 --once`, `backup_database.py`, khởi tạo/đóng Tkinter `LauncherWindow` và live public HTTPS crawl `https://vimicro.vn/` (HTTP 200, 372329 bytes).
- Reviewer độc lập chỉ đọc xác nhận **không còn P0/P1/P2** và đã xử lý toàn bộ 4 ghi chú P3 (`cd --`, mở rộng assertion test đa nền tảng, bổ sung lệnh test macOS trong `README.md`, cập nhật đầy đủ `PROGRESS.md`/`CHANGELOG.md`/`docs/TEST_REPORT.md`). Live AI model, live coding C01c, GSC/GA4/SERP, publishing ngoài và Docker container vẫn **BLOCKED** do chưa cấu hình credential/dịch vụ tương ứng.
## Tích hợp runtime Agent — 2026-12-03

- Tích hợp PR #1 `e75ba27` và PR #2 `ccf6d4a` tại `feat/system-integration`, từ remote `main` ở `734edf3`. Git nhập được hai PR trực tiếp. Commit macOS riêng ở local `main` và bản nháp Local Bridge trong worktree khác được giữ riêng.
- Schema v11 lưu kế hoạch, kết quả từng Agent và biên nhận GitHub Issue. Worker chạy Research/SEO từ báo cáo đã lưu, Content qua cấu hình AI theo dự án, QA xác minh phiên bản và nguồn. Design lưu brief và lý do chặn tạo ảnh. Learning lưu đề xuất, ca đánh giá và xác nhận của owner. Bản nháp cần owner duyệt đúng phiên bản trong workspace.
- Local Bridge nhận Issue theo owner, tác giả được cấu hình, nhãn và dự án, tạo một task chờ xử lý cho mỗi Issue. Đã kiểm chống trùng đồng thời, pause/stop trong lúc đọc và liên kết tới trạng thái/artifact thật của task. Live GitHub Issues chưa nghiệm thu.
- **159/159 regression, 36/36 Uvicorn HTTP và 38/38 Chrome headless** qua trên macOS ARM64/Python 3.14. Kiểm dependency, JS syntax, repository scan và diff qua. Reviewer độc lập chạy lại 22 capability, 14 OAuth và 8 integration tests, kiểm các bản sửa QA, Learning, phân quyền và tính nhất quán khi worker hủy hoặc Bridge nhận đồng thời.
- **Còn mở:** live provider/OAuth, GitHub Issues live, web search/analytics, tạo ảnh, publish, scheduler và áp dụng Learning vào Memory. Chi tiết thao tác và phạm vi tại [SYSTEM_INTEGRATION](docs/SYSTEM_INTEGRATION.md).

## AI Connections — 2026-12-02

- Hoàn thiện uỷ quyền OAuth local theo dự án từ bản bàn giao `edec2b9`, gồm PKCE S256, callback một lần gắn browser/owner/revision, xác minh định danh ChatGPT, Google OAuth và adapter Vertex. Kho token/PKCE dùng AES-256-GCM với khóa ngoài SQLite. Migration additive schema v10 nâng cấp được cả v9 và v10 bản đầu.
- Router áp dụng cho Chat và 4 agent text draft Content/Research/SEO/QA, gồm task chạy worker. Reviewer độc lập tái hiện và kiểm lại lỗi rò rỉ metadata/credential, đổi cấu hình trước dispatch, log callback và lỗi HTTP upstream. Kiểm metadata xác thực cả tên lẫn response schema.
- Kiểm thực tế trên macOS ARM64/Python 3.14: **129 regression, 31 HTTP loopback và 32 Chrome headless checks**. OAuth exchange/refresh/revoke và inference trong test dùng fixture. Kiểm migration lặp lại, backup/restore, integrity/FK và scope.
- **Live BLOCKED:** Vertex cần OAuth client, consent, API/billing, `IAM` và một inference được owner cho phép. ChatGPT cần uỷ quyền thật, còn routing inference BLOCKED theo giới hạn preview về `max_output_tokens`. Thiết lập, bảo mật và giới hạn tại [AI_CONNECTIONS](docs/AI_CONNECTIONS.md).

## C01 — Coding agent GitHub và lựa chọn Vilao

- Đã triển khai schema v9, API owner-only/project scope, tab Lập trình, launcher có trường GitHub token riêng; coding default-off, quota 24h/idempotency/pause và đối soát GitHub. Generator Codex, validator và publisher chạy VM tách riêng, chỉ tạo branch mới + Draft PR.
- Reviewer độc lập phát hiện và kiểm lại ba P2: env file lồng nhau/hoa thường, test sửa source trong lúc validation, và GitHub PAT nhập nhầm làm khóa model. Đã sửa cả ba với regression. 17 targeted tests reviewer chạy qua; kiểm skill thủ công/contract không thay validator hoặc model adherence test.
- **113 regression / 27 HTTP / 28 Edge qua**; model/coding interception fixtures được ghi rõ. Skill-creator validator chưa chạy do thiếu PyYAML; không cài thêm package. Hướng dẫn/tiêu chí tại [CODING_AGENT](docs/CODING_AGENT.md), pin/license/advisory tại [CODING_UPSTREAM_REVIEW](docs/CODING_UPSTREAM_REVIEW.md).
- **Live coding BLOCKED**: chưa có Model ID và API secret được cấu hình/kiểm chứng, local CODING_GITHUB_TOKEN chưa cấu hình; chưa dispatch workflow coding, chưa suy luận/tool loop, chưa PR thật. Không báo skill đúng 100%, usage 0 hoặc C01/L02/U01 hoàn thành. Coding quota chưa là hard cap tiền/token; Windows validator chưa có network/process containment tuyệt đối.

## Coding preparation — chặn raw provider usage metadata

- Reviewer tái hiện provider_debug chứa credential bị trả qua AI Chat cho editor. Chỉ nhận prompt/completion/total token integers hợp lệ, loại boolean/overflow/nonfinite và mọi trường lạ trước phản hồi; không phản chiếu metadata provider.
- 101 regression qua, có case editor/secret/invalid usage; không gọi model thật. Tiếp theo coding worker trên GitHub-hosted runner, tách key/proxy, validation và publication.

- Bổ sung mã phân loại lỗi provider an toàn ([providers.py](aibotmanh/providers.py), [chat.py](aibotmanh/chat.py), [tasks.py](aibotmanh/tasks.py)) — chỉ hiển thị lý do tĩnh (HTTP 400/401/403/404/429/5xx, redirect, timeout, network, empty_response) mà không bao giờ phản chiếu body gốc hay secret; hỗ trợ thêm phản hồi dạng list text parts và `User-Agent`/`Accept` header. 100 regression / 25 HTTP / `pip check` / `check_repository.py` qua.
- Sửa nhập liệu launcher ([local_test.py](aibotmanh/local_test.py), [start_local.py](scripts/start_local.py)): tự cắt khoảng trắng/ký tự xuống dòng thừa ở đầu–cuối khi dán `Model ID`, `Endpoint compatible`, `API key`, `Cổng` và hiển thị gợi ý lỗi cấu hình tiếng Việt an toàn không lộ secret; 100 regression / 25 HTTP / `pip check` / `check_repository.py` qua.

## AI Chat theo dự án và worker nền liên tục trong launcher

- Migration additive **schema v8** thêm bảng `chat_messages` và `chat_usage` trong [storage.py](aibotmanh/storage.py). [chat.py](aibotmanh/chat.py) và `/api/chat` (`GET`/`POST`/`DELETE`) cho phép hỏi–đáp trực tiếp theo project, đọc Knowledge đã xác nhận + Memory + lịch sử hội thoại gần nhất trong `user` role (không đưa dữ liệu không tin cậy vào `system`), kiểm soát quyền `owner`/`editor`/`reader`, pause, tool `draft.generate`, secret guard đầu vào/lịch sử/đầu ra và tính chung ngân sách project (`budget_summary` & `/api/usage`). Xóa lịch sử chat không làm mất kế toán ngân sách; System Auditor kiểm thêm `chat_messages` và `stale_chat_reservations`.
- Launcher [local_test.py](aibotmanh/local_test.py) và [start_local.py](scripts/start_local.py) bật mặc định **worker nền liên tục** (`scripts/worker.py`, có chống ngắt khi SQLite tạm bận) và dừng sạch khi đóng launcher. Dashboard mở khóa tab **AI Chat** và thêm nút **Tạo & chạy ngay** đưa task thẳng vào hàng đợi để worker tự xử lý.
- Reviewer độc lập kiểm tra toàn bộ lát cắt: đã xử lý đủ 2 lỗi P2 (đưa `#add-run-task` qua `api()` với kiểm tra phiên/thông báo lỗi rõ khi partial failure, chốt `chat_usage` ở mọi exception và bổ sung `stale_chat_reservations` cho System Auditor) cùng các điểm P3 (chặn race xóa chat khi đang sinh trả lời, tách `try` khởi chạy worker khỏi thiết lập `vimicro.vn`, giữ vị trí cuộn/input và bổ sung test).
- Kiểm thử thực tế: **100 regression** (thêm 5 test AI Chat + 1 test worker nền tự xử lý end-to-end), **25 HTTP smoke**, **26 Edge browser checks** (model fixture rõ ràng), `pip check`, `compileall`, `node --check`, `check_repository.py` và `git diff --check` qua. U01 đầy đủ, live AI/analytics/publishing và Docker container vẫn chưa đánh dấu hoàn thành.

## Bản test local hoàn chỉnh — launcher, DB test riêng và hướng dẫn thao tác

- Hoàn thiện trình khởi chạy bản test local: [local_test.py](aibotmanh/local_test.py), [start_local.py](scripts/start_local.py), [start-test.cmd](start-test.cmd) và hướng dẫn thao tác tiếng Việt tại [LOCAL_TEST](docs/LOCAL_TEST.md). Chạy riêng trên `127.0.0.1` với DB test tại `data/local-test/workspace.db`, không ghi token/API key ra file hoặc argv, xóa clipboard khi thoát nếu còn giữ token phiên, và không có model AI giả.
- Bổ sung `/api/runtime` (owner-only), `run_mode`/`instance_id` trong [config.py](aibotmanh/config.py), trường `recovery_available` cho chi tiết task, tab **Bắt đầu test** và nút phục hồi run bị treo trên dashboard.
- Reviewer độc lập phát hiện 3 lỗi P2 và 4 điểm P3: đã chặn trùng cổng `0.0.0.0` trên Windows bằng loopback connect probe trước khi spawn (tránh lộ `APP_TOKEN` sang dịch vụ khác), bọc `OSError` trong `LocalTestServer.stop()` và fallback trong luồng launcher GUI, thêm guard đổi project/đăng xuất sau thao tác task và xóa sạch banner/input khi đăng xuất.
- Kiểm thử thực tế: **94 regression** (gồm 10 test trong `tests/test_local_test.py`), **23 HTTP smoke**, **24 Edge browser checks** (model fixture rõ ràng), `pip check`, `compileall`, `node --check`, `check_repository.py` và `git diff --check` đều qua. Chưa nghiệm thu live AI, GSC/GA4/SERP, publishing hoặc Docker container.

## Chuẩn bị bản test local — bảo vệ cấu hình model

- Reviewer độc lập tái hiện model identifier chứa owner token bị trả qua API settings và có thể vào usage ledger. Đã chặn secret/control/oversized metadata và decoded endpoint trước reservation; không cho dùng owner token làm provider key.
- Legacy usage metadata được redacted khi chứa secret, không đổi token/cost accounting. Có thể kiểm cấu hình bằng mapping riêng mà không ghi vào environment toàn process.
- 84 regression và 23 HTTP qua; reviewer kiểm lại hai test mới. Tiếp theo launcher local, DB test riêng và hướng dẫn thao tác; người dùng đã chọn chỉ test trên máy hiện tại.

## R03 partial — public crawl VIMICRO chạy thật

- Sau security commit `a067a07` và runtime auditor `1bc7d3c`, schema v7 thêm owner-confirmed public source policy, persisted runs/leases/request budget, API và trang Research / SEO.
- HTTPS allowlist, DNS/IP pinning và reserved/site-local guards, robots/wildcards/redirect/delay, bounded body/timeout, secret guards và policy/lease completion fence đã được reviewer độc lập kiểm. Auditor cũng kiểm lease/quota và nội dung report của module mới.
- Live probe trên domain người dùng cung cấp `https://vimicro.vn/` thành công HTTP200/370040 bytes; chỉ metadata/hash/timestamp trong Git, không snapshot hoặc analytics giả. [PUBLIC_RESEARCH](docs/PUBLIC_RESEARCH.md) và [report](docs/reports/vimicro-public-crawl.json) ghi phạm vi.
- R03 vẫn partial: chưa discovery/search/GSC/GA4/SERP hoặc autonomous evidence synthesis. Kết quả regression/HTTP/Edge mới nhất ở TEST_REPORT/reports JSON; sửa harness HTTP để kiểm riêng pause409 và ngoài allowlist422 sau unpause.

## Agent kiểm tra runtime — nền O01 theo yêu cầu bổ sung

- Schema v6, `system_checks.py`, API owner-run/scoped-read/cooldown và trang Kiểm tra hệ thống. Đọc snapshot thật; report không raw content, không tự sửa hoặc model/mạng/shell. CLI chạy một lần hoặc định kỳ, không cài service.
- 71 regression/20 HTTP/20 Edge qua; reviewer kiểm lại 7 test auditor, không còn P1/P2 trong slice. Coverage thiếu là unknown/incomplete; O01 vẫn partial. [SYSTEM_AUDITOR](docs/SYSTEM_AUDITOR.md) ghi cách dùng và giới hạn.

## Rà soát độc lập và bản sửa bảo mật

- Tạo agent Codex `system_auditor` theo yêu cầu người dùng; audit read-only và tái hiện bằng credential/DB fixture. [SECURITY_REVIEW](docs/SECURITY_REVIEW.md) ghi bằng chứng và giới hạn.
- Sửa feedback/legacy prompt/output chứa credential, ID overflow, JSON nonfinite và dependency dùng approval bị thu hồi/hết hạn; kiểm lại trước dispatch. Không tự sửa dữ liệu nghiệp vụ.
- 64 regression và 18 HTTP checks qua. Người dùng cung cấp domain `https://vimicro.vn/`; GSC/GA4 chưa xác minh cấu hình. Tiếp theo triển khai bộ kiểm tra runtime và phần public crawl giới hạn của R03.

## Git Auto Sync đã được khôi phục

- Đã push toàn bộ 13 commit còn tồn từ `fb425cd` đến `001c63ab0ee9e653bf9d34d113766fa370df1ec6` lên `main` của repository chính thức; `git ls-remote` xác nhận remote trùng HEAD và working tree sạch sau push.
- Nguyên nhân lần chạy không tương tác trước: GCM có nhiều account và chưa chọn được account phù hợp. Chỉ định `credential.username=lexuanmanh3` đã sử dụng credential có sẵn thành công; không đọc/in token, không thay đổi remote, không force hoặc rewrite lịch sử. Hướng dẫn được lưu trong AGENTS cho phiên sau.
- Workflow GitHub Actions run `46338113365` trên commit `001c63a` đã qua job Windows/Python 3.14: hashed dependency install, pip check, regression/HTTP/Edge và repository/diff checks. F05 vẫn partial vì chưa actual container/base-image qualification. Các ghi chú push BLOCKED bên dưới là lịch sử trước khi khôi phục.
- Kiểm tra tài liệu/link/secret patterns và diff cho cập nhật này; runtime giữ nguyên bằng chứng 60 regression/18 HTTP/18 Edge. Không tạo commit rỗng hoặc chỉ để ghi hash của chính commit.

## Rà soát tài liệu sau R02

- Gắn nhãn rõ phần khởi tạo là lịch sử và sửa TEST_REPORT để số kiểm thử cũ không bị hiểu là kết quả hiện tại; JSON chứa lần chạy R02 mới nhất.
- R02 commit `df3e4bf`. Sửa mất dấu tiếng Việt do PowerShell pipeline ở phần bổ sung AGENTS/MASTER_PLAN; cập nhật bản đồ web assets, trạng thái Knowledge trong README và quy tắc ghi UTF-8 để tránh lặp lỗi.
- Kiểm tra docs/link/secret patterns và diff; không thay đổi runtime hoặc dùng timestamp làm lý do tạo commit. Danh sách file/commit theo từng lát cắt ở [delivery evidence](docs/reports/delivery.json); file hiện mô tả F01–R02.
- F01–F04, F06–F07, R01–R02 đã có implementation/evidence tương ứng; F05 partial (container/remote CI chưa chạy). R03 và các task sau chưa được đánh dấu hoàn thành, đang chờ domain/nguồn/credentials/budget cần thiết; push vẫn thiếu Git credential.

## R02 — Knowledge ingestion/retrieval/versioning chạy thực

- R01 commit `46781ea`. Schema v5 thêm Knowledge/source versions/SHA256/FTS/events. Candidate không vào context trước owner review exact version; confirmed còn hạn mới retrieve, source URL vẫn provided_not_fetched, không giả crawl thành công.
- Có revise→candidate, reject, rollback có attestation và purge snapshots/FTS; project/role/tool authorization trên list/search/versions/mutation. Guard recognizable/configured secrets, không đưa source instructions vào system/tool authority. Snapshot tampering bị chặn; không tuyên bố LLM miễn nhiễm injection.
- Knowledge UI nhập→review→search/version/rollback/delete có action thật. Context lấy confirmed excerpt cùng offset/hash/provenance, manual Memory vẫn unverified; giới hạn source text16k UTF8 bytes, chưa embeddings/recall benchmark.
- 60 regression/18 Uvicorn HTTP/18 Edge browser checks qua, model fixture được ghi rõ. R03 cần domain VIMICRO chính thức và nguồn/credentials/budget; chưa tự coi domain ví dụ trong simulation là tài sản đã được xác nhận. Git push vẫn thiếu credential.

## R01 — review upstream và adapter contracts

- F07 commit `b819294`. Đọc manifest/LICENSE từ exact commits chính chủ của OpenClaw, GPT Researcher, Crawl4AI và n8n; lưu metadata/hash tại docs/reports/upstream-review.json, không clone/cài/chạy framework.
- [ADAPTER_CONTRACTS](docs/ADAPTER_CONTRACTS.md) chốt project/capability/budget/fence/evidence/usage/error/side-effect contracts, không orchestration state thứ hai. GPTR LICENSE/metadata còn khác trên cùng pin, để gate trước adoption.
- Nhiệm vụ tài liệu: link/secret pattern/diff kiểm tra phù hợp; regression/browser 52/14/14 là bằng chứng code F07 hiện tại, không phải framework đã tích hợp. R03/R06/live integrations vẫn blocked/unimplemented đúng trạng thái.

## F07 — dashboard có backend/state và browser test thực

- F06 commit `9ecd939`. Dashboard tiếng Việt dùng API thật cho overview, worker leases/idle, task queue/cancel, timeline, so sánh draft versions/exact approval/revoke, Memory, budget/usage và settings/pause. Module chưa có backend hiển thị disabled/unavailable, không giả số liệu hoặc tiến độ.
- Backend thêm overview/events/task detail/me/settings với project authorization, không xuất secret/fence token; static asset routes cố định và CSP không cho inline script/HTML injection. Project switch xóa view cũ ngay và loại bỏ response lỗi thời; giữ busy state khi request đang chạy.
- 52 regression, 14 HTTP smoke và 14 browser checks qua trên Edge headless cài sẵn. Browser chạy Uvicorn và model fixture có nhãn, không AI thật; kiểm queue/revision/versions/approve/outage/blocked/cancel/project isolation/XSS/mobile/reader role. Đã sửa race mở task detail và project switch phát hiện trong browser test.
- F07 basic hoàn thành; U01/Research/Knowledge/Skills/Learning/Experiments/Scheduler/publishing chưa được đánh dấu xong. F05 vẫn blocked ở actual container/CI. Push chưa thành công vì Git credential.

## F06 — registry, manager và context thực

- F05 preparation commit `e431c0d` giữ container/CI gates chưa qua. F06 có registry version/capabilities/tools/schema/token cap; card state lấy jobs/lease thật, idle nếu không active run. Design không có adapter thì 503/blocked, không giả ảnh thành công.
- POST `/api/manager/tasks` resolve project name/explicit scope/only authorized project; nhiều project và không rõ thì trả needs_clarification, không tạo task hoặc lộ project khác. Registry GET có project authorization.
- Context xếp hạng Memory theo keyword relevance trong 200 mục gần nhất, chọn tối đa 20/16000 UTF8 bytes; giữ nhãn manual_or_legacy_unverified, không biến ghi chú thành fact. Chưa semantic embeddings/provenance verification đầy đủ (R02).
- 51 regression/14 HTTP checks qua; mock draft tests được gắn nhãn rõ, thiếu model key thật vẫn chưa live-qualified. Push tiếp tục blocked credential.

## F05 — phần config/CI/Docker setup, nghiệm thu còn BLOCKED

- F04 commit `6d89fe4`. Bổ sung runtime config validation, fail-closed startup owner token, giới hạn HTTP body kể cả stream, DB readiness readonly; worker đọc cấu hình lease.
- CI Windows/Python 3.14 pin official action SHAs, permissions read-only, không persist token/deploy. Dockerfile/Compose non-root, readonly root, private named volume, localhost port, yêu cầu base image đã duyệt bằng digest; không tự pull image chưa review.
- Linux wheel lock dùng đúng version runtime, hash/advisory đã kiểm. Resolution sai platform trước đó bị gate từ chối vì downgrade/advisory; không cài gói không đạt. Chưa có Docker daemon, chưa build/run, chưa chọn image digest, chưa CI remote — F05 chưa đánh dấu xong.
- 46 regression/14 Uvicorn HTTP checks qua. [CI_SETUP](docs/CI_SETUP.md) ghi điều kiện tái lập và phần cần nghiệm thu sau. Push vẫn thiếu credential.

## F04 — policy, budget và approval có binding

- F03 commit `ea711a0`. Schema v4 thêm permissions, project budget và reservation/usage, immutable artifact versions và approvals. Budget reserve cùng transaction claim, áp dụng cả synchronous API và worker.
- Owner quản lý request/output-token limits và tool permissions; mặc định 100 request/200000 output token trên vòng đời project, không tự reset. Usage provider không có thì unknown và giữ upper bound; currency cost chưa priced là null, không 0 giả.
- Review bắt buộc artifact_version_id hiện hành, gắn hash/action/destination/expiry; bản sửa giữ version cũ và không thể duyệt nhầm version. API dùng no-store, không xuất key/hash credential; tất cả route private có auth tests.
- 43 regression/14 HTTP smoke qua: atomic concurrent budget, worker bypass denial, known/unknown usage, stale/action/destination/expiry/revoke/project gates. Publishing chưa triển khai; approval không phải receipt đã đăng bài. Push Git vẫn BLOCKED credential.

## F03 — durable queue hoạt động thực tế

- F02 commit `04da378`. Schema v3 lưu jobs, dependency DAG và pause per project. Thêm enqueue với Idempotency-Key, atomic worker claim, lease/heartbeat, retry/backoff có cap trước dispatch, cancel và token fence.
- Worker độc lập `scripts/worker.py` chạy job từ DB; API owner có run-once; không dùng tiến độ giả. Missing model config/provider outcome không chắc chắn chuyển blocked, không tự lặp request có thể đã tính phí. Cancel không tuyên bố đảo ngược chi phí đã xảy ra.
- 35 regression và 14 Uvicorn HTTP checks qua: có subprocess restart recovery, concurrent claim, duplicate delivery, lease/cancel, dependency scope/cycle/approval gate và project pause. SQLite local một host, chưa phải distributed queue/PostgreSQL.
- Push vẫn bị lỗi credential; các commit hoàn thành được lưu local theo đúng checklist.

## F02 — backend module hóa và project authorization

- F01 commit `3c44279` giữ cả lịch sử local và upstream `fb425cd`. F02 tách ASGI entry/API, input schemas, authorization và domain task; `create_app(path)` cho cấu hình/test DB độc lập, import không ghi disk.
- Schema v2 thêm project credentials reader/editor, SHA256 token hash, owner-only issuance/revoke. Mọi project read/write có kiểm scope; owner-only approval; reader không ghi; editor không cấp quyền/approve. Owner vẫn có mọi project.
- 25 regression tests và 8 HTTP smoke qua, có migration v0/v1 giữ feedback/run state, scope/roles/hash/revoke/restart. Credential thật không nằm repository. Không triển khai PostgreSQL/RLS hoặc live provider trong F02.
- Push từng nhiệm vụ vẫn BLOCKED do Git transport credential; tiếp tục commit local, không tuyên bố remote đã sync.

## Checklist chính thức — F01, 2026-11-30

- Đọc đầy đủ sáu tài liệu chính thức ở upstream `fb425cd`; nhập Git objects qua connector với kiểm SHA và merge bảo toàn lịch sử local/upstream. Giữ các quy tắc an toàn/Auto Sync khi giải conflict AGENTS.
- [IMPLEMENTATION_AUDIT](docs/IMPLEMENTATION_AUDIT.md) đối chiếu toàn bộ 19 nhiệm vụ và S01–S07, chỉ ra gap thực tế; `docs/MASTER_TASKS.md` là checklist chính thay cho thứ tự roadmap cũ.
- F01 hoàn thành: 20/20 regression, 8/8 Uvicorn HTTP smoke, pip dependency consistency và repository checks qua. Chưa live AI, không dùng metric/mô phỏng như kết quả nghiệp vụ.
- Bắt đầu F02 theo phụ thuộc: module backend và quyền truy cập theo dự án. Push vẫn bị chặn do Git CLI thiếu credential; commit mới không đồng nghĩa đã sync.

Cập nhật khởi tạo 2026-11-30 (Asia/Bangkok). Baseline `06080a0`; commit chứa bản cập nhật này được xác định bằng `git log`, không tự ghi một commit hash chưa tồn tại vào báo cáo.

## Lịch sử giai đoạn khởi tạo — trước checklist F01–R02

Các mục từ đây ghi trạng thái tại commit khởi tạo `0b7a65d`, không phải trạng thái runtime hiện tại. Kết quả mới nhất ở đầu file và checklist chính thức trong `docs/MASTER_TASKS.md`; các module đã phát triển sau đó không còn mang trạng thái ban đầu bên dưới.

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
| Commit khởi tạo | `0b7a65d` chứa code, tài liệu và reports của đợt khởi tạo; được tạo local trước yêu cầu Git Auto Sync. Quy trình đồng bộ hiện hành xem AGENTS.md |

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

## Cập nhật 2026-11-30 — Git Auto Sync

- Bổ sung quy tắc bắt buộc trong [AGENTS.md](AGENTS.md): kiểm status/diff, test và sửa lỗi, cập nhật tiến độ/changelog, rà secrets, stage đúng phạm vi, commit, push nhánh hiện tại và đối chiếu SHA remote.
- Áp dụng cho mọi phiên sau; thay thế hướng dẫn cũ chỉ commit local khi được nhắc. Không force push, không ghi đè thay đổi người dùng, không xóa branch/lịch sử hoặc commit rỗng.
- Tạo [CHANGELOG.md](CHANGELOG.md) để lưu lịch sử thay đổi. Repository đích là `lexuanmanh3/aibotmanh`, nhánh làm việc hiện tại `main`; trước nhiệm vụ không có thay đổi chưa commit và có commit khởi tạo local chưa sync.
- Kiểm thử nhiệm vụ: 20/20 regression qua; `pip check` qua; kiểm tra 48 file văn bản không phát hiện vấn đề theo secret patterns/link checks hiện có; `git diff --check` qua. Warning deprecation HTTPX/TestClient đã được ghi nhận từ giai đoạn khởi tạo.
- Trở ngại đồng bộ đã quan sát: Git CLI không lấy được credential cho repository private; fetch không tương tác trả `unable to get password from user`. GitHub connector đọc được nhánh `main` ở `06080a0`, nhưng không cung cấp Git transport credential để đẩy nguyên các commit local. Giữ nguyên lịch sử, không tái tạo commit khác trên remote để giả đồng bộ.
- Kết quả push được xác nhận bằng SHA remote sau khi commit; xem báo cáo kết thúc nhiệm vụ/GitHub, không ghi trước trạng thái remote thành công trong tài liệu. Cần đăng nhập Git Credential Manager trên máy để gỡ trở ngại xác thực hiện tại.
