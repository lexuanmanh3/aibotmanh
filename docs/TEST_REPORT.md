# Báo cáo kiểm thử AIBotManh

## 2026-12-13 — O05 DAG/checkpoint, Windows candidate

Checkout riêng từ `dbc3079`, Python 3.14.0/Windows AMD64. Dependency cài vào `.venv` bằng
`pip --isolated install --no-cache-dir --require-hashes --only-binary=:all: -r requirements-dev.lock.txt`.
Lượt cài ban đầu kẹt khi ghi cache; cài lại không dùng cache đạt. Không đổi dependency hay security mode.

| Kiểm tra | Exit | Kết quả |
|---|---:|---|
| `python scripts/run_checks.py` | 0 | 272 ca: 268 PASS, 0 FAIL/error, 4 SKIP |
| `python -m unittest discover -s tests -p test_orchestration.py` | 0 | 14 PASS; reviewer cũng chạy lại 14/14 |
| `python scripts/smoke_http.py` | 0 | 37 kiểm tra HTTP loopback PASS |
| `python -m pip check`, `python scripts/check_repository.py`, `git diff --check` | 0 | PASS |
| `node --check web/app.js`, `node --check scripts/browser_smoke.cjs` | 0 | PASS |
| `node scripts/browser_smoke.cjs` — Edge và Chrome local | 1 | `CDP timeout: Page.navigate`, 0 assertion |
| CI Linux của `d51e740` | 0 | 271 PASS, 1 SKIP PostgreSQL; 37 HTTP, 71 browser PASS |
| CI Windows của `d51e740` | 0 | 268 PASS, 4 SKIP; 37 HTTP, 71 browser PASS |

Bốn ca SKIP thuộc ba kiểm tra môi trường POSIX/controller và một PostgreSQL thiếu DB fixture.
Không diễn giải SKIP thành nghiệm thu trên những môi trường này. Browser không có cờ tắt sandbox.
CI của baseline `dbc3079` PASS tại run `49019894356`. Candidate có
[CI push `49070786301`](https://github.com/lexuanmanh3/aibotmanh/actions/runs/49070786301) và
[CI PR `49070861596`](https://github.com/lexuanmanh3/aibotmanh/actions/runs/49070861596) cùng PASS
Linux/Windows. Log của từng job xác nhận 272 regression, 37 HTTP và 71 browser; sandbox giữ bật.

O05 bao phủ graph sai project/role/cycle, đảo thứ tự, race claim, concurrency 1/2 và cap dự án 4,
5 Content tranh slot, ngân sách nguyên tử, idempotency cũ, chặn chuỗi con khi cha lỗi, pause/cancel,
secret-safe errors, process chết đột ngột rồi resume từ checkpoint, Content đã lưu không replay,
dispatch mơ hồ bị blocked, giới hạn attempt, migration v16→v17 chạy lại và backup/restore integrity/FK.
Ca process thật ban đầu phát hiện claim chưa commit trước khi thread chạy; đã sửa và chạy lại đạt.

Reviewer chỉ đọc còn chạy 12 integration, 18 OpenClaw và 11 queue ở các checkpoint tương ứng.
Fixture OpenClaw riêng xác minh crash sau Content checkpoint rồi tiếp tục QA với đúng 1 dispatch.
Model, crawl và connector dùng fixture; không có API trả phí hay production data. O05 runtime
SQLite/fixture đủ bằng chứng trên candidate; owner review/tích hợp PR, PostgreSQL thật và O06/O07
còn riêng. Checklist candidate 24/41; main 23/41 tới khi tích hợp. Xem [hợp đồng thực thi](O05_ORCHESTRATION.md).

## 2026-12-13 — Phân quyền editor

Playwright và CDP đạt 70 kiểm tra trên SQLite tạm. Sáu kiểm tra mới bao gồm phạm vi dự án, tạo task pending qua UI, từ chối tự duyệt (403), từ chối ghi chéo dự án (404), xác minh trạng thái qua API owner và chặn ghi sau thu hồi (401). Chromium 156 bật Namespace và Seccomp-BPF. Bốn kiểm thử trong test_authorization.py cũng đạt.

## 2026-12-12 — Playwright với API và luồng nghiệp vụ

Chạy `python scripts/playwright_sandbox_smoke.py` trên Linux với quyền tạo user namespace, Python Playwright 1.62.0, Node 24, Chromium tại `/usr/lib/chromium/chromium` và backend trong `.venv`. Trình chạy tạo SQLite và profile tạm, truyền token thử qua pipe và chỉ chuyển cổng CDP cho bộ Node sau khi xác minh sandbox, API và đăng nhập. Không ghi đè báo cáo JSON của chế độ Node riêng.

- Chromium 156.0.8078.79 xác nhận Namespace, PID, Network và Seccomp-BPF. Playwright kiểm tra health, xác thực, validation, dự án, danh sách task và form đăng nhập.
- Đạt 64 kiểm tra Node/CDP và API gồm Chat, Research, hàng đợi, worker, sửa và duyệt phiên bản, lỗi provider, hủy task, Manager, QA, SEO, Knowledge, đổi dự án, công cụ và quyền reader (200/404/403/401).
- Chạy riêng `.venv/bin/python scripts/smoke_http.py` đạt 36 kiểm tra HTTP.
- Model, OAuth, Sheets, MCP và gửi yêu cầu coding dùng fixture. Chưa kiểm thử Gateway OpenClaw thật, dịch vụ ngoài, PostgreSQL hoặc triển khai production.

## L02 — Đối chiếu nguồn năm Skill SEO (2026-12-09)

- Đối chiếu 28 file UTF-8 gồm tài liệu Markdown, 5 bộ eval JSON và LICENSE với Git blob
  của commit `b985a4d730746020a35e0cc5b40b41ce09b296d4`. Tổng dung lượng 261.985 byte.
  Cả 28 file dùng Git mode 100644. JSON đều phân tích được.
- Kiểm tra repository quét toàn bộ bản sao. Đường dẫn web minh họa `/features/analytics`
  trong Skill Site Architecture được nhận diện riêng khi kiểm liên kết nội bộ.
  [Chỉ mục nguồn](../third_party/marketingskills/README.md)

## R04 và L02 — Kiểm tra Skill SEO (2026-12-09)

- Regression chạy 258 ca với 257 pass. Một ca tích hợp PostgreSQL được bỏ qua vì thiếu
  database fixture riêng. HTTP smoke qua 36 kiểm tra và Chrome qua 60 kiểm tra.
  `pip check`, kiểm cú pháp JavaScript và kiểm diff qua.
- Ca mới kiểm nguồn cùng dự án, metadata cũ chưa quan sát, title trùng trong mẫu, file
  text bị loại, giới hạn quyền owner, pause, phiên bản cũ và replay idempotency.
  Review độc lập xác minh lại hai sửa đổi liên quan đến replay và quyền chạy lại.
- Probe thật qua API và worker dùng database tạm. Crawler lấy `https://vimicro.vn/`
  với HTTP 200. Worker kiểm một trang và lưu báo cáo chờ duyệt. Mẫu này không ghi nhận
  lỗi trong các trường đã kiểm. Phần đo Traffic, Analytics và lập chỉ mục vẫn chưa nghiệm thu.

## Issue #7 — Schema Tool Registry (2026-12-08)

- 255/256 hồi quy, một ca bỏ qua do thiếu PostgreSQL thử nghiệm. 36 HTTP và 59 Chrome đạt.
- Fixture đối chiếu hash của hợp đồng, schema đầu vào/đầu ra với model Pydantic dùng trong route
  và biên nhận thật trên SQLite tạm. Chrome mở phần schema trong dashboard. Reviewer độc lập
  kiểm 23 ca fixture về Tool, Knowledge, policy và phân quyền.
- Preflight intake gọi danh sách Issue thật của repo vào state tạm. #5/#6 có nhãn nhưng bị loại
  theo phạm vi #7, danh sách đợt đủ điều kiện rỗng. Hàng đợi Controller thật giữ nguyên.

## Issue #7 — Cách ly phiên Auditor và preflight Antigravity (2026-12-08)

- 254/255 hồi quy, một ca bỏ qua do thiếu PostgreSQL thử nghiệm. 36 HTTP và 58 Chrome đạt.
- Fixture phải giữ lịch sử tổng hợp và chỉ trả báo cáo của phiên yêu cầu khi dùng `current_runtime`.
  Kiểm hai API cùng mở một SQLite, writer độc lập, khởi động lại và giữ cooldown.
- Reviewer độc lập chạy 46 ca tập trung và xác minh hai API workspace tách báo cáo.
- macOS `agy` 1.5.25 đã trả quota JSON và ACP v1 `initialize` qua stdio trong thư mục tạm, không
  tạo session hoặc gửi prompt. Đây là preflight giao thức. [ACP initialization](https://agentclientprotocol.com/protocol/v1/initialization)

## Issue #7 — Giám sát theo giờ (2026-12-08)

- 252/253 hồi quy, một ca bỏ qua vì thiếu PostgreSQL thử nghiệm. 36 HTTP và 58 Chrome đạt.
  Reviewer độc lập chạy 35 fixture và kiểm tám claim đồng thời trên SQLite chỉ có một lượt được nhận.
- Fixture xác minh phụ thuộc bị ngắt, HTTP cắt giữa chừng, CI sai SHA/workflow, trạng thái
  `PASS/FAIL/SKIP/BLOCKED`, khóa một lượt theo giờ qua restart và chống gửi trùng.
- Monitor chỉ quan sát `/ready` và trạng thái đã lưu hoặc trả về qua API; hồ sơ không chứng minh
  MCP/OpenClaw hiển thị `PASS` thực thi được model hoặc công cụ. Nghiệm thu live và CI ở Issue #7.

## Issue #7 — Intake và biên nhận Telegram (2026-12-08)

- 249/250 hồi quy, một ca bỏ qua vì thiếu PostgreSQL thử nghiệm. 36 HTTP và 58 Chrome qua.
- Reviewer độc lập chạy 33 fixture Controller/Telegram. Kiểm CI sai SHA/nhánh, chống gửi trùng,
  owner thay đổi, retry theo `retry_after` tối đa ba lượt, kết quả mơ hồ sau restart, và bỏ qua
  Issue đã có bản sửa dù nằm trong đợt đã duyệt. Biên nhận của lượt thật được đối chiếu ở Issue #7.

## Issue #7 — LaunchAgent Vilao và MCP Google Sheets (2026-12-08)

- `scripts/run_checks.py` exit 0, 243/244 đạt, một ca bỏ qua vì thiếu PostgreSQL thử nghiệm.
  `scripts/smoke_http.py` và `scripts/browser_smoke.cjs` exit 0 với 36 và 58 kiểm tra.
- Uvicorn loopback thật đi qua API owner, bắt tay, catalog và MCP call tới nguồn Sheets được
  ghim. Google Sheets trong phép kiểm này dùng fixture. Reviewer riêng kiểm 29 ca tập trung,
  gồm từ chối đổi project/nguồn, quyền bị thu hồi lúc đọc và giới hạn 14 KB.
- LaunchAgent thật mở lại khóa Vilao đã lưu, `metadata_verified`, `inference_verified` và System
  Auditor `ok`. OpenClaw chưa bật. Google Sheets chưa có tài khoản dịch vụ runtime.

## T02 — MCP local theo dự án (2026-12-08)

- Fixture HTTP loopback kiểm `initialize`, JSON/SSE, phiên, đọc danh mục và gọi tool chỉ đọc đã
  ghim. Ca từ chối bao gồm reader, project khác, quyền mặc định tắt, redirect, hết hạn chờ, schema
  đổi, thu hồi quyền trong lúc đọc danh mục và dữ liệu chứa token/mã phiên.
- Mac/Python 3.14 đạt **238/239 hồi quy**, một ca bỏ qua vì thiếu PostgreSQL fixture. **36 HTTP
  smoke** và **58 Chrome** đạt. Chrome đi từ cấp quyền dự án tới đọc danh mục và nhận kết quả MCP
  qua server fixture, kiểm text không render HTML và chuyển dự án loại kết quả cũ.
- Reviewer kiểm độc lập 15 ca tập trung và các trường hợp wire SSE. Kiểm cú pháp JavaScript,
  `pip check`, quét repository và whitespace đạt. Chưa chứng minh kết nối MCP với tài khoản thật.

## T01 — Tool Registry và phép kiểm Knowledge (2026-12-07)

- Hồi quy API chạy adapter Knowledge thật trên tài liệu SQLite fixture đã xác nhận. Kiểm kết quả
  tối đa năm, bỏ nguồn candidate, sai dự án, reader, agent sai quyền, dự án tạm dừng, quyền bị
  tắt và credential trong input. Lịch sử chỉ chứa biên nhận metadata.
- Chrome thật chạy qua dashboard, nhận kết quả adapter nội bộ, đổi dự án và kiểm người đọc không
  thấy mục quản trị. Mac chạy **234 hồi quy**, **233 đạt**, **1 bỏ qua** vì thiếu PostgreSQL fixture.
  **36 HTTP smoke**, **55 Chrome**, kiểm dependency, repository và whitespace đạt.
- Nâng bản sao SQLite v15, chạy lại migration và kiểm integrity/foreign keys. Reviewer độc lập
  kiểm cả backup/restore biên nhận mới và fixture adapter PostgreSQL v14/v15. Workspace thật và
  PostgreSQL live chưa được nâng trong phiên này.

## O03 — Danh mục Tools và Skills theo dự án (2026-12-07)

- **18 kiểm thử OpenClaw** dùng WebSocket loopback fixture, gồm scope đọc, chặn reader và
  project không sở hữu, RPC thiếu, phản hồi sai agent, lọc secret và cấu hình đổi lúc đọc.
- Mac/Python 3.14 chạy **231 hồi quy**, **230 đạt**, **1 bỏ qua** vì thiếu PostgreSQL fixture.
  **36 HTTP smoke**, **52 Chrome**, kiểm cú pháp, `pip check`, quét repository và whitespace đạt.
  Chrome xác minh trạng thái thiếu cấu hình. Bước trình duyệt cho danh mục stock Gateway đã được
  thêm vào suite riêng, chưa chạy vì bản OpenClaw đã review chưa có sẵn trong môi trường này.

## R03 — Lý do hết lease khi đọc danh sách Research (2026-12-07)

- Hồi quy API tái hiện lý do bị thiếu và xác minh bản sửa giữ nội dung báo cáo, trạng thái
  lượt còn lease và lượt đã kết thúc. Fixture kiểm cách ly dự án, bảng lưu không đổi và
  không sử dụng transport khi GET. Reviewer kiểm thêm adapter PostgreSQL bằng fixture.
- Mac/Python 3.14 chạy **227 hồi quy**, **226 đạt**, **1 bỏ qua** vì thiếu PostgreSQL fixture.
  **36 HTTP smoke**, **51 Chrome**, `pip check`, quét repository và whitespace đạt.

## F05 — Định danh phiên local-test (2026-12-07)

- Hồi quy mới tái hiện hai trường hợp thiếu hoặc để trống ID trong `local-test`. Sau khi sửa,
  ID hợp lệ được giữ trong cả hai chế độ, cấu hình `workspace` mặc định vẫn bỏ trống được.
- Mac/Python 3.14 chạy **226 hồi quy**, **225 đạt**, **1 bỏ qua** vì thiếu PostgreSQL fixture.
  **36 HTTP smoke**, **51 Chrome**, kiểm phụ thuộc, repository và whitespace đạt. Chrome chạy
  `local-test` với ID fixture ngẫu nhiên. Review độc lập còn đối chiếu 50 tổ hợp mode và ID.

## Phát hành lại phê duyệt Telegram (2026-12-07)

- Lượt phục hồi thật của Issue #5 hết hạn với số lần nhận bằng 0. Đợt Issue #6 có yêu cầu
  và hạn dùng riêng. Hồi quy kiểm yêu cầu #5 mới có ID khác, nút cũ bị từ chối, owner duyệt
  được qua Telegram giả lập và receipt GitHub của lượt phục hồi vẫn được đối soát đúng.
- **222/223 hồi quy đạt**, một ca bỏ qua vì thiếu PostgreSQL fixture. **36 HTTP smoke**,
  **51 Chrome**, `pip check`, quét repository và kiểm whitespace đạt.

## Local Codex Runtime (2026-12-07)

- Codex CLI native `0.174.0` xác nhận đăng nhập bằng ChatGPT và trả JSON đúng schema với
  dữ liệu thử trong sandbox macOS `read-only`. Sandbox chặn trực tiếp `/bin/sh` và `/bin/cat`.
- **223 regression**, **222 đạt**, **1 bỏ qua** do thiếu PostgreSQL fixture. **36 HTTP smoke**
  và **51 Chrome** đạt. `pip check`, parse YAML, quét repository và `git diff --check` đạt.
  Hồi quy dùng sự kiện quota giả lập để kiểm tạm dừng và tiếp tục trong thời hạn duyệt.
  Fixture Chrome tạo ID hợp lệ mới khi khởi động instance `local-test`. Hồi quy receipt kiểm
  quyền phục hồi đúng một lượt với base mới, phê duyệt mới và lịch sử gốc được giữ lại.
- Lượt local đầu tiên của Issue #5 đã được duyệt qua Telegram và dispatch đúng SHA `9d5f6c5`.
  GitHub bỏ qua sinh mã cloud, validator báo lỗi và publisher bị bỏ qua. Validator hiện in tên
  từng bước để khoanh vùng lỗi, với output ứng viên và kiểm thử tiếp tục bị giới hạn.
- Lượt cloud cũ của Issue #5 thất bại ở bước sinh mã, job publisher bị bỏ qua và nhánh cũ
  trả `404`. Lượt Issue qua LaunchAgent cần được đối soát riêng theo receipt, Draft PR và SHA CI.

## Đối chiếu backlog và quét campaign (2026-12-07)

- Parser checklist giữ 41 tiêu chí, 23 đã đánh dấu. `R03` và `OP01` xuất hiện đúng một lần
  trong danh sách mã mở. Kiểm tra link, mẫu credential của repository và whitespace đạt.
- GitHub trả hai Issue mở dành cho Codex, không có PR mở hoặc workflow coding đã chạy.
  Token owner đọc được workflow nhưng GitHub trả `403` khi tạo nhãn hoặc đọc biến Actions.
  `queue-campaign --project-id 1` chạy thật và kết luận chưa có Issue hợp lệ để xin duyệt.
- API xác thực owner và đọc báo cáo Auditor của VIMICRO có phạm vi quét hoàn tất. Phát hiện
  duy nhất là `model_not_configured` ở runtime local. Coding Agent bật, giới hạn 3 lượt mỗi
  ngày và ghi nhận đã có credential. Quyền ghi GitHub và cấu hình model trong Actions vẫn
  cần bằng chứng trước khi nghiệm thu coding live.

## Khôi phục API và System Auditor macOS (2026-12-07)

- Nạp LaunchAgent API thật, bind `127.0.0.1:8000` trên database `data/local-test/workspace.db`
  đang dùng. `/ready` trả `ready`. `/api/me` trả `401` khi thiếu token và xác nhận owner với
  khóa Keychain mới. POST System Auditor lưu báo cáo cho VIMICRO với trạng thái `attention`.
  Controller được nạp lại và Telegram trả biên nhận đã gửi báo cáo cho chat owner đã ghép.
- **216 regression**, **215 đạt**, **1 bỏ qua** do thiếu PostgreSQL fixture. **36 HTTP smoke**
  và **51 Chrome** đạt. `pip check`, `plutil`, quét repository và whitespace đạt. Reviewer độc lập
  kiểm preflight DB, phạm vi khóa, kết nối và làm mới báo cáo.
- GitHub hiện có hai Issue mở dành cho Codex và chưa có nhãn controller. F05 có hạng mục
  kiểm định danh phiên `local-test` phù hợp để chạy pilot. Kết nối GitHub chỉ đọc và API chưa
  nạp credential coding ở lần kiểm tra ban đầu. [Hướng dẫn](DEVELOPMENT_CONTROLLER.md)

## Autonomous Development theo checklist (2026-12-07)

- Mac/Python 3.14.10 chạy **212 regression**, **211 đạt** và **1 bỏ qua** do thiếu PostgreSQL
  fixture. **36 HTTP smoke**, **51 Chrome**, pip check, quét repository, kiểm YAML và
  `git diff --check` đạt. Reviewer độc lập chạy 46 kiểm thử tập trung và kiểm claim SQLite
  khi hai đầu gọi đồng thời.
- Đọc checklist tại SHA `3596ac8` từ GitHub thật. Có 18 ô mở và hai Issue mở đều đánh dấu
  `[Codex]`. Controller chuẩn bị đợt không tìm thấy Issue phù hợp. Pilot queue verify được
  duyệt riêng, chạy từ trạng thái SQLite và kiểm repository, regression, HTTP trên bản sao
  Git sạch của cùng SHA. Kết quả lưu `verified` và `repository_scan_regression_http_pass`.
- Đã quan sát LaunchAgent thật giữ khóa controller và polling từ Keychain. Telegram ghi nhận
  phản hồi `/progress`. Ở lần đối chiếu, API local cổng 8000 chưa nghe, chưa có credential
  coding trong môi trường kiểm thử và chưa có lượt workflow coding trên GitHub. Lượt sinh mã,
  phát hành Draft PR và dispatch CI ứng viên chưa được nghiệm thu live.

## Lệnh Telegram, nhận Issue và launchd (2026-12-07)

- Python 3.14.10 trên Mac chạy **210 regression**, gồm **209 đạt** và **1 bỏ qua** do thiếu
  PostgreSQL fixture. **36 HTTP smoke** và **51 kiểm tra Chrome** đạt trên loopback. Lần đầu
  sandbox chặn mở cổng loopback. Chạy lại với quyền được cấp cho các lệnh kiểm thử. `pip check`,
  rà repository và `git diff --check` đạt.
- Fixture bao phủ chín lệnh, năm câu tiếng Việt, lệnh chuyển tiếp, người gửi sai, `/stop` rồi
  `/resume`, state cũ còn ghép cặp sau khi nâng cấp và báo cáo từ các mã auditor đã biết.
  Kiểm nhận Issue sai tác giả, sai project, file controller và nhận trùng. Kiểm bản sửa chỉ
  được tạo khi base qua regression và ứng viên lỗi regression. Reviewer độc lập tái hiện
  bộ regression ghim chạy đúng bằng tiến trình Python thật.
- Hai workflow YAML đã phân tích cú pháp. `plutil -lint` đạt với plist tạo trong thư mục tạm.
  Domain GUI hiện chưa nạp LaunchAgent. Bot đã ghép, mục Keychain theo tên controller chưa
  có. Chủ bot xác nhận `/status` hoạt động trước thay đổi. Lượt polling bản mới, bootstrap
  thực và lượt coding dùng model thật chưa chạy. API GitHub chỉ đọc trả về **0 Issue** có
  nhãn nhận việc khi kiểm tra.

## Polling Telegram của Development Controller (2026-12-07)

- Quan sát tiến trình thực chạy `run` theo thiết lập cũ. Tiến trình có heartbeat khi paused,
  liên kết User ID và Chat ID còn lưu, còn polling chưa bật. Không có mục bot trong Keychain
  theo tên cấu hình và môi trường kiểm tra chưa có token.
- Mac: **202 regression**, gồm 201 đạt và 1 bỏ qua do thiếu PostgreSQL fixture. **36 HTTP smoke**
  đạt. Fixture Telegram bao phủ chạy mặc định sau liên kết, phản hồi khi paused, token sai bot,
  webhook, xung đột poller 409, offset sau thời gian dài, lỗi gửi 429 và xác nhận đúng chat.
- Telegram thật còn chờ nạp token của bot hiện tại để chạy getUpdates và quan sát phản hồi
  `/status`. Liên kết cũ được giữ.

## Development Controller (2026-12-06)

- Controller chạy một pilot end-to-end trên bản sao Git sạch của `main` `8d8d9db`, đối chiếu
  SHA qua GitHub thật. Repository scan, regression và Uvicorn HTTP smoke kết thúc thành công.
  Quyết định pilot nhập qua điều khiển local.
- Mac chạy **196 regression** gồm **195 đạt, 1 bỏ qua** do chưa cấp PostgreSQL fixture cho
  đợt kiểm này, và **36 HTTP smoke** đạt. Kiểm Telegram bằng fixture cho phép/deny đúng cả ID
  user và chat, hết hạn, replay, và khôi phục từ state. Kiểm Coding Agent fixture chống
  dispatch lệch base, nhận trùng Issue, dùng receipt thay vì gọi lại POST và CI đúng head SHA.
- Đã đọc hai Issue mở và xác minh CI `47671238941` của baseline. Telegram bot thật,
  Antigravity, workflow coding live và kích hoạt launchd còn chờ điều kiện vận hành.

## Google Sheets cho AI Chat (2026-12-06)

- Mac qua **188 regression**, **36 HTTP smoke** và **51 kiểm tra Chrome**. Chrome chạy qua
  Uvicorn thật với Google Sheets và model fixture. Kiểm lưu nguồn, xem trước, chọn nguồn,
  lập kế hoạch và liên kết lại đúng vùng đã đọc.
- SQLite và PostgreSQL 18.7 chạy lại migration v14 → v15, giữ lịch sử Chat hoặc job hiện có.
  PostgreSQL khôi phục dump vào database tạm, đọc lại schema v15, một nguồn và hai job fixture.
- Luồng đọc Google Sheets dùng fixture, model dùng fixture. Kiểm nguồn theo đúng dự án và
  phạm vi ô, ký JWT với khóa RSA tạm và scope chỉ đọc, gỡ nguồn khi đang đọc, nguồn trống
  hoặc chứa token, quyền owner và cách ly lượt có Sheets với các lượt Chat thường.
- Google Drive connector đã đọc metadata và hàng tiêu đề của tab SEO do owner gửi. Google
  Sheets API của AIBotManh chưa gọi dữ liệu thật vì cần tài khoản dịch vụ được cấp quyền.

## Chọn và chạy thử model AI (2026-12-06)

- **Vilao trực tiếp**, workspace local VIMICRO. Catalog HTTP 200 có `claude-opus-5`. Một yêu cầu
  thử với Model ID này trả HTTP 200 và văn bản có nội dung. Đã đối chiếu lượt thử ở Usage có
  trạng thái settled. Yêu cầu chỉ gửi câu thử cố định.
- **183 regression** gồm SQLite và PostgreSQL fixture, **36 HTTP smoke** và **48 kiểm tra Chrome**
  trên Mac. Chrome xác minh chọn model, lưu cấu hình, xem phản hồi từ model fixture và hiện
  hướng dẫn khi backend cũ còn chạy. Kiểm quyền owner, đồng bộ cấu hình, chống gửi lặp và
  hiển thị lỗi hết số dư. [Regression](reports/tests.json) · [HTTP](reports/http-smoke.json)
  · [Chrome](reports/browser-smoke.json)

## PostgreSQL 18.7 (2026-12-06)

- **181 regression** trên Mac với SQLite và PostgreSQL fixture. PostgreSQL chạy bằng role ứng
  dụng trên Unix socket cục bộ. Kiểm nhập SQLite v13 giữ nguyên file nguồn, đối chiếu dữ liệu,
  rollback khi schema nguồn không hợp lệ, giữ API key dạng bản mã, tìm Knowledge có dấu và
  không dấu, và cách ly credential theo dự án. Bốn worker cùng claim chỉ nhận một job. Job hết
  lease sau dispatch bị chặn để đối soát. Chat và worker chia sẻ đúng giới hạn ngân sách.
  [Regression](reports/tests.json)
- **36 HTTP smoke trên PostgreSQL**, **36 trên SQLite** và **45 Chrome trên SQLite**. Khôi phục
  dump PostgreSQL sang database fixture khác và đối chiếu số dự án, job và bản mã khóa. Model
  dùng fixture. Chưa nghiệm thu triển khai trên VPS, RLS hoặc kết nối Zalo thật.
  [HTTP PostgreSQL](reports/postgres-http-smoke.json) · [HTTP SQLite](reports/http-smoke.json) · [Chrome](reports/browser-smoke.json)

## API key trong Cấu hình AI (2026-12-06)

- Mac qua **180 regression**, **36 HTTP smoke** và **45 kiểm tra Chrome**. Kiểm xử lý khóa
  bằng dữ liệu thử nghiệm, quyền owner, cách ly dự án, chặn dispatch theo cấu hình cũ, từ chối
  token AIBotManh và xóa khóa khi ngắt dự án. Kiểm migration v13 → v14, integrity, foreign
  keys và bản sao SQLite. [Regression](reports/tests.json) · [HTTP](reports/http-smoke.json)
- Chrome lưu khóa thử nghiệm trong ô mật khẩu và xác minh ô được xóa sau khi lưu.
  Launcher mở lại cùng workspace và đọc được cấu hình từ kho mã hóa. Provider live chưa
  được gọi. [Chrome](reports/browser-smoke.json)

## Giao diện chọn kết nối AI (2026-12-06)

- Mac qua 178 regression, 36 HTTP smoke và 44 kiểm tra Chrome. Kiểm danh sách phương thức hiển thị,
  hướng dẫn key theo provider, quyền đọc, lưu ChatGPT OAuth với Model ID trống và lối tắt OpenClaw.
  Chrome chạy với cơ sở dữ liệu tạm và model fixture. [Chrome](reports/browser-smoke.json)
- Đối chiếu nội dung HTML, JS và CSS trên server `127.0.0.1:8000` đang chạy với file trong repo.
  Bộ test Gateway stock chưa chạy lại trong đợt UI này vì bản cài tạm không còn.

## O04 Quản lý agent OpenClaw (2026-12-06)

- **178/178 regression** và **36/36 HTTP smoke** trên Mac. Kiểm quyền owner, cách ly project,
  scope Gateway bị từ chối, sai token, mất ACK, timeout, chặn gán trong lúc tạo và chặn xóa khi
  có lịch sử. Kiểm nâng schema v12 lên v13, chạy lại khởi tạo, mở bản sao SQLite và kiểm integrity
  cùng foreign keys.
  [Regression](reports/tests.json) · [HTTP](reports/http-smoke.json)
- **40/40 Chrome thường** và **52/52 Chrome qua OpenClaw 2026.12.2**. Browser tạo, đọc lại tên/model,
  sửa và xóa agent thử nghiệm trên Gateway chạy tạm. Owner gán agent đã tạo cho AI Chat và
  đọc được phản hồi model fixture. Kiểm thử dùng API Uvicorn và DB tạm. Kết nối Vilao live,
  Docker/VPS, ACP và thực thi công cụ chưa được nghiệm thu.
  [Chrome](reports/browser-smoke.json) · [Chrome và Gateway](reports/openclaw-o03-browser.json)

## Vilao cho AI Chat (2026-12-06)

- Mac qua 174 regression, 36 HTTP smoke và 39 kiểm tra Chrome. Fixture xác minh owner lưu cấu hình,
  model vẫn bị chặn khi thiếu khóa, catalog cần khớp Model ID và Chat dùng endpoint cố định, đúng
  khoản ngân sách. Kiểm Tk xác nhận endpoint ở chế độ chỉ đọc, gợi ý Model ID và xóa khóa khi đổi chế độ.
- Chrome qua Gateway OpenClaw 2026.12.2 vẫn qua 46/46, dùng model fixture.
- Vilao live chưa được gọi bằng API key trong đợt kiểm này.

## Hợp nhất main trên macOS (2026-12-06)

- **171/171 regression**, gồm schema v10/v11 → v12, backup/restore, retention phiên OpenClaw v10,
  chọn model theo dự án, Content qua OpenClaw và đối soát lượt Content sau khi tạm dừng workflow.
  [Regression](reports/tests.json)
- **36/36 HTTP smoke**, **38/38 kiểm tra Chrome thường**, **45/45 kiểm tra Chrome qua Gateway
  OpenClaw 2026.12.2**. Test dùng DB tạm, Uvicorn thật và model fixture. OAuth và GitHub Issues dùng
  fixture, chưa nghiệm thu credential thật.
  [HTTP](reports/http-smoke.json) · [Chrome](reports/browser-smoke.json) · [Chrome và OpenClaw](reports/openclaw-o03-browser.json)
- Đối chiếu bốn wheel OAuth trên Mac với PyPI và OSV trước khi cài. Pip, cú pháp Python/Node/Shell,
  repository và whitespace checks đều qua.

## O03 OpenClaw (2026-12-05)

- Kiểm lại trên macOS 26.5.2 ARM64 và Python 3.14.10. Chrome từng dừng ở trang trắng trước khi mở
  dashboard. Sau khi điều hướng bằng `Page.navigate` và tách môi trường tài khoản của Chrome khỏi
  home tạm của Gateway, Chrome thường qua 28/28 và Chrome qua Gateway thật với model fixture qua
  35/35. Regression qua 122/122 và HTTP smoke qua 27/27. Kiểm cú pháp Python, Node và launcher
  macOS, pip check, repository và diff checks đều qua.
  [Chrome thường](reports/browser-smoke.json) · [Chrome qua OpenClaw](reports/openclaw-o03-browser.json)

- Windows [run 47476472327](https://github.com/lexuanmanh3/aibotmanh/actions/runs/47476472327) chạy 122
  regression và lỗi một ca do fixture đã tắt trả timeout thay vì lỗi kết nối. Đã chỉnh kiểm thử
  để chấp nhận hai kết quả transport hợp lệ và kiểm đủ ba khoản dự trữ được giải phóng. Bộ
  regression và HTTP smoke sau chỉnh sửa qua trên macOS với 122/122 và 27/27.

- **122/122 regression** trên Python 3.14.10, macOS ARM64. Tám ca O03 kiểm protocol fixture qua
  WebSocket thật, gồm xác thực, scope, budget, migrate v9→v10 và backup/restore, disconnect sau gửi,
  timeout, ACK bị mất, hủy trên đúng socket và chặn kết quả đến muộn. [Kết quả regression](reports/tests.json)
- **27/27 HTTP smoke** với Uvicorn. [Kết quả HTTP](reports/http-smoke.json)
- **35/35 kiểm tra Chrome** với Uvicorn và OpenClaw Gateway 2026.12.2 đã pin. Các bước OpenClaw kiểm
  token sai, handshake đúng, Chat, job qua worker, đối soát đúng lượt (7 output token từ fixture),
  từ chối lịch sử sai dự án và Gateway xác nhận hủy. Model OpenClaw là HTTP fixture có nhãn và
  từ chối request có khai báo công cụ. Model trực tiếp và coding UI trong regression browser cũng
  dùng fixture. [Kết quả Chrome](reports/openclaw-o03-browser.json)
- Reviewer độc lập kiểm tra quyền, cấu hình, trạng thái sau lỗi và hủy, đồng thời xác minh HTTP 307
  bị chặn trước khi gửi token và hủy vẫn ghi nhận khi ACK mất nhưng sự kiện khớp lượt đã đến.
  Chạy `pip check`, Python compile, JavaScript syntax, repository/link/secret patterns và diff check.
- Vilao live, Docker/VPS, ACP và thực thi công cụ vẫn BLOCKED.

Triển khai và kiểm thử trên macOS ARM64 (Apple M1, macOS 26.5.2, Python 3.14.10), 2026-12-02: **114/114 regression, 27/27 HTTP và 28/28 installed Google Chrome checks qua**, cùng `pip check`, `compileall`, `node --check` (`web/app.js`, `scripts/browser_smoke.cjs`), `sh -n start-test.command`, `check_repository.py` (0 vấn đề) và `git diff --check`. Bổ sung bộ lock wheel macOS ARM64 đã kiểm PyPI SHA256 và OSV (`requirements-macos.lock.txt`, `requirements-dev-macos.lock.txt`), launcher [start-test.command](../start-test.command), nhận diện trình duyệt đa nền tảng cho `scripts/browser_smoke.cjs`, đường dẫn `.venv`/biến `TMPDIR` đa nền tảng cho `scripts/coding_pipeline.py` (giữ nguyên hành vi Windows) và kiểm thử hồi quy mới trong `tests/test_coding.py`. Đã kiểm tra thực tế trên macOS các CLI `scripts/worker.py --once`, `scripts/system_auditor.py --project-id 1 --once`, `scripts/backup_database.py`, khởi tạo/đóng Tkinter `LauncherWindow` và live public HTTPS crawl `https://vimicro.vn/` (HTTP 200, 372329 bytes, robots.txt kiểm chứng; GSC/GA4/SERP vẫn `blocked`). Reviewer độc lập chỉ đọc xác nhận **không có P0/P1/P2** và đã xử lý toàn bộ 4 ghi chú P3. Live AI model, live coding workflow/Draft PR, GSC/GA4/SERP, publishing ngoài và Docker container vẫn **BLOCKED** khi chưa cấu hình credential/dịch vụ tương ứng.
Tích hợp runtime, 2026-12-03: **159/159 regression, 36/36 HTTP Uvicorn, 38/38 Chrome headless** qua trên macOS ARM64/Python 3.14.10. DB, profile và credential test tách riêng. Browser dùng model loopback fixture; regression dùng fixture crawl, OAuth và GitHub Issues. Có kiểm migration chạy lặp, backup/restore, integrity/FK, project/role scope, model router, QA theo SHA-256 và nguồn đã xác nhận, kiểm soát pause/hủy, chống trùng và xử lý cấu hình thiếu. Reviewer độc lập chạy lại 22 capability, 14 OAuth, 8 integration tests và kiểm race cancellation/Issue intake. `pip check`, JS syntax, repository scan và `git diff --check` qua. Live chưa nghiệm thu. [Luồng Agent và Bridge](SYSTEM_INTEGRATION.md).

AI Connections, 2026-12-02: **129 regression, 31 Uvicorn/HTTP và 32 Chrome headless checks qua** trên macOS ARM64/Python 3.14. Handoff `edec2b9` được kiểm lại về OAuth PKCE, nonce/JWKS/consent, encrypted-at-rest, backup/restore v9 và v10, refresh đồng thời/mơ hồ, callback–disconnect race, project/role scope, budget route và usage. HTTP smoke dùng access log mặc định để kiểm query callback đã được loại. Browser tạo PKCE link fixture và kiểm UI/quyền bằng Uvicorn thật, không mở link provider ngoài. Các trao đổi OAuth/routing Vertex và SSE ChatGPT là fixture trong regression. Reviewer độc lập xác nhận luồng và các bản sửa. Live vẫn BLOCKED theo [AI_CONNECTIONS](AI_CONNECTIONS.md).

Coding C01, 2026-11-30: **113/113 regression, 27/27 HTTP và 28/28 installed Edge checks qua**. API owner/project/default-off/pause/quota/idempotency/ambiguous dispatch, migration v8→v9 giữ Chat/FK/integrity, exact edit/hash/scope/Windows aliases, Git snapshot loại credential/config/instruction, nested/casefold env, source tamper và create-only Draft PR được kiểm bằng temporary DB/Git/REST/controller fixture. Browser chạy Uvicorn/Edge thật; model và coding submit422/retry là interception fixture, không phải model hay GitHub thật. Initial full run fail do test_manager còn mặc định mọi agent idle; đã cập nhật kiểm developer external, local agent idle/lease đúng và chạy lại pass.

Reviewer độc lập đã chạy **17/17 coding/provider targeted tests**, kiểm ba P2 mới và không phát hiện P1/P2 còn mở trong phạm vi review. Skill frontmatter được kiểm thủ công, policy forward-evaluation dùng controller thật và fixture; skill-creator quick_validate **không chạy được vì thiếu PyYAML**, không được tính pass. Chi tiết [CODING_AGENT](CODING_AGENT.md), [upstream review](CODING_UPSTREAM_REVIEW.md). Live Responses/tool loop/workflow coding/Draft PR còn **BLOCKED** do chưa có key/model/credential cấu hình; không coi CI thường là bằng chứng live coding. Unknown external usage và rủi ro untrusted Windows validation còn ghi rõ.

Coding preparation: 101 regression qua sau fix raw provider usage metadata; test editor không nhận provider_debug/credential, invalid/bool/overflow fields bị loại. Chưa là nghiệm thu coding execution.

AI Chat & continuous background worker: **100 regression, 25 HTTP và 26 installed Edge checks qua**, `pip check`, `compileall`, `node --check web/app.js` và `check_repository.py` qua. Gồm 5 test mới trong `tests/test_chat.py` (lưu lịch sử qua restart, cô lập project, phân quyền `owner`/`editor`/`reader`, pause/policy, giữ nguyên budget khi xóa chat, đồng thời `request_limit=1`, `ProviderError` giữ upper bound, chặn secret ở input/lịch sử/output, chặn race xóa chat trong lúc đang trả lời, `stale_chat_reservations` và migration v7→v8) và 1 test worker nền tự xử lý trong `tests/test_local_test.py`. Edge browser smoke kiểm thêm gửi tin nhắn AI Chat (model fixture), chống XSS trong chat, dọn sạch chat khi đổi project và vô hiệu nút chat/auto-run với `reader`. Đã xử lý đủ 2 P2 và các điểm P3 từ reviewer độc lập. Không chứng minh chất lượng model AI thật, analytics hoặc publishing.

Local-test launcher & workspace guide: **94 regression, 23 HTTP và 24 installed Edge checks qua**, `pip check`, `compileall`, `node --check web/app.js` và `check_repository.py` qua. Gồm 10 test mới trong `tests/test_local_test.py` kiểm cách ly môi trường/DB test riêng, chặn trùng cổng cả `127.0.0.1` và `0.0.0.0`, chống lỗi `OSError` khi dừng tiến trình con, xác minh `/api/runtime` owner-only, bảo toàn chính sách `vimicro.vn`, chạy System Auditor định kỳ và cờ `recovery_available`; Edge browser smoke bổ sung kiểm tra tab **Bắt đầu test** và ẩn banner local-test ở chế độ workspace mặc định. Đã xử lý toàn bộ 3 P2 và các điểm P3 từ reviewer độc lập. Không chứng minh suy luận AI thật, analytics hoặc publishing.

Local-test security preparation: **84 regression/23 HTTP qua**; kiểm model/endpoint metadata không lộ key, owner token không dùng làm provider key, legacy usage redaction và validation mapping riêng. Chưa dùng kết quả này để xác nhận launcher/UI mới.

R03 public crawl slice: **82 regression, 23 HTTP, 23 installed Edge checks qua**, pip check qua. Có network-policy/special IPv6/DNS pin/TLS-host, robots/wildcard/percent anchor, malformed HTML, incomplete response, encoded secret, budget/pause/role/scope, policy/lease fence và UI source policy tests. Fixture transport không phải live crawl; [VIMICRO probe](reports/vimicro-public-crawl.json) riêng ghi HTTP200/370040 bytes thật, không live AI hoặc analytics. HTTP smoke lúc đầu bị harness giữ project paused; sau sửa kiểm rõ pause409 rồi unpause→ngoài allowlist422. Reviewer độc lập kiểm lại 11 Research tests qua, không thấy P1/P2 còn mở trong phạm vi slice.

System Auditor: **71 regression, 20 HTTP và 20 Edge checks qua**, gồm readonly parity/isolation/roles/429/restart/truncation/BLOB corruption/CLI/migration v6 và UI report thực. [SYSTEM_AUDITOR](SYSTEM_AUDITOR.md) ghi nghiệm thu/giới hạn; O01 chưa hoàn thành toàn bộ.

Security review: **64 regression và 18 HTTP qua** sau các bản sửa SEC-01–04. Agent độc lập dùng fixture tái hiện secret leak, overflow và stale dependency; xem [SECURITY_REVIEW](SECURITY_REVIEW.md). Báo cáo browser trước đó là lần kiểm R02; chưa dùng nó thay bằng chứng browser cho module mới.

GitHub CI: [run 46338113365](https://github.com/lexuanmanh3/aibotmanh/actions/runs/46338113365) trên commit `001c63a` đã qua job Windows/Python 3.14 với hashed dependency install/pip check, regression/HTTP/Edge và repository/whitespace checks. Git push đã xác minh remote SHA trùng local; container/base-image qualification vẫn chưa chạy.

R02: **60 regression, 18 real HTTP và 18 installed Edge checks qua**. Reports JSON ghi lần chạy cuối. Kiểm Knowledge candidate/confirmation/source_status, stale/version/rollback/reject/expiry/purge, cross-project read/write/search, secret rejection, hash tamper, bounded excerpt/restart, untrusted source chỉ ở user context. Browser thêm candidate exclusion→owner confirmation→source retrieval, revoked-token logout. Không chứng minh semantic recall, scientific truth, live crawl hoặc AI quality.

F07: **52 regression, 14 HTTP và 14 actual browser checks qua**. [Browser report](reports/browser-smoke.json) ghi scope: installed Edge headless + real Uvicorn, model TEST FIXTURE ONLY. Kiểm login/token storage, actual idle/queued/review/approved/blocked/cancelled, immutable versions/revision/binding, project switch, text rendering chống markup, mobile overflow và reader controls. Hai race detail/project switch được sửa sau failed browser runs; report chỉ ghi lần pass cuối. Sandbox browser ban đầu không load localhost; lần kiểm có kết quả chạy qua escalation được phép, không cài browser.

F06: 51 regression/14 HTTP checks qua, gồm ambiguity không tạo task, authorized project resolution, registry actual lease state, relevant older Memory/context bytes và unavailable Design. Draft tests explicitly mock; không AI quality/live integration claim.

F05 config slice: 46 regression/14 HTTP checks qua, gồm invalid config, startup token và streamed body limit/readiness readonly. Chưa container execution hoặc GitHub CI; F05 vẫn partial. Linux wheel provenance/advisory report được lưu riêng, không dùng nó thay container security/run test.

F04: 43 regression/14 HTTP smoke qua. Kiểm atomic budget khi chạy đồng thời, worker tool/budget denial, unknown usage conservative, immutable artifact versions và approval version/action/destination/expiry/revoke/scope. Reports JSON là lần chạy mới nhất; không priced-cost/live-publish claim.

F03: 35 regression/14 actual HTTP smoke qua tại thời điểm hoàn thành F03. Có worker subprocess restart, lease cap, ambiguous dispatch blocking, duplicate delivery/concurrent claim, cancellation/fence, DAG gate và pause. Model responses trong test vẫn được gắn fixture; không live AI. JSON hiện chứa lần chạy R02 mới nhất.

F02: 25 regression/8 HTTP smoke qua tại thời điểm hoàn thành F02; authorization reader/editor, hash/revoke/restart, migration v0/v1→v2 được kiểm trên database tạm. Các bảng khởi tạo bên dưới là lịch sử kiểm ban đầu, không phải số kiểm thử mới nhất.

F01 tái kiểm 2026-11-30 theo bộ đặc tả upstream `fb425cd`: 20/20 regression và 8/8 HTTP thực qua, pip check qua, 53 file văn bản qua link/secret patterns. Kết quả mới được ghi trong reports JSON bên dưới. Chưa live AI hoặc tích hợp ngoài.

Ngày 2026-11-30 (Asia/Bangkok). Máy thực thi: Windows AMD64, Python 3.14.0 trong `.venv`; [chi tiết môi trường](ENVIRONMENT.md). Baseline `06080a0`. Test records/providers là fixture được chỉ rõ, không phải dữ liệu VIMICRO thật.

## Lịch sử kiểm thử khởi tạo — 20 regression và 8 HTTP

Bảng này giữ bằng chứng của giai đoạn khởi tạo. Kết quả hiện tại là 60 regression, 18 HTTP và 18 Edge ở đầu báo cáo; JSON được cập nhật theo lần chạy cuối và không lưu riêng mọi snapshot lịch sử.

| Kiểm tra | Kết quả | Bằng chứng/phạm vi |
|---|---|---|
| Chạy ban đầu | Không chạy được vì thiếu fastapi | `python app.py` → ModuleNotFoundError; sau đó chuẩn bị dependency |
| Tái hiện lỗi V1 | Đã quan sát whitespace/token ngắn được chấp nhận, import ghi DB, Unicode auth TypeError | [baseline.json](reports/baseline.json), script audit_baseline dùng code từ lịch sử và DB tạm |
| Dependency trước cài | 14 runtime / 17 gồm test, metadata/hash PyPI phù hợp, không advisory OSV/PyPI được trả về tại lúc kiểm tra | [runtime](reports/dependencies-runtime.json), [dev](reports/dependencies-dev.json); không phải full source audit |
| Python regression | **20/20 qua, 0 fail, 0 error, 0 skip** | [tests.json](reports/tests.json), `scripts/run_checks.py` |
| Uvicorn/HTTP thực | **8/8 qua** | [http-smoke.json](reports/http-smoke.json), `scripts/smoke_http.py`; process đã dừng, DB test đã xóa |
| pip dependency consistency | Qua | `python -m pip check`: No broken requirements found |
| Python compile | Qua | compileall app.py/aibotmanh/scripts/tests |
| Dashboard JavaScript | Qua kiểm tra cú pháp | Node.js `vm.Script` trên script trong HTML; không có phép gán innerHTML; chưa kiểm full browser interaction |
| Repository links/secret patterns | Qua | `check_repository.py`: 47 text candidate files, 0 vấn đề; chỉ pattern giới hạn và link local, không phải full-history secret audit |
| Diff whitespace | Qua | `git diff --check`; Git cảnh báo LF/CRLF là line-ending policy hiện có, không phải lỗi test |

Regression kiểm auth toàn bộ private routes, token fail closed/Unicode, dữ liệu whitespace/extra fields/ID, duplicate project, project action/context isolation, pagination, config lỗi không claim, review giữ request gốc, Memory không tự học từ approval, provider failure sanitized/no auto retry, concurrent requests chỉ một model call, recovery fence loại late result, import không tạo DB, migration schema V1/idempotency/FK/integrity, schema tương lai bị từ chối, backup/restore và no-overwrite.

Provider test có HTTP server loopback thật để kiểm wire payload/token parameter cho hai chế độ provider, Authorization, redirect rejection và response null. Text trả về được gắn `TEST FIXTURE ONLY`; không có model AI thật đằng sau server này. Regression khác dùng mock provider để gây lỗi/race có kiểm soát.

Smoke HTTP thực kiểm liveness, dashboard, auth 401, bootstrap project VIMICRO, tạo task pending, missing model config 503, trạng thái task vẫn pending và whitespace 422. Không đưa token ngẫu nhiên của smoke test vào báo cáo hoặc Git.

## Warning và giới hạn

Starlette 1.10.0 cảnh báo `TestClient` sử dụng HTTPX đang deprecated và gợi ý HTTPX2. Bộ test hiện chạy qua; chưa cài package thay thế chưa review. Theo dõi P2-06 hoặc xử lý sớm nếu upstream compatibility thay đổi. ResourceWarning do HTTPError redirect ở lần test đầu đã được sửa bằng đóng response; lần chạy 20 test không còn warning đó.

Chưa thực hiện live model inference vì không có key/model thật; chưa test chất lượng content/research, nguồn crawl, GSC/GA4/SEO, PostgreSQL/pgvector, toàn bộ UX nâng cao U01, publisher, skills sandbox, tự học, load test hoặc backup/PITR production. Dashboard cơ bản và Knowledge đã được kiểm trong Edge như ghi ở đầu báo cáo. Migration/restore chỉ xác minh trên DB fixture có dữ liệu cần bảo toàn, chưa chứng minh mọi DB ngoài repository đều nâng cấp được.

## Tái chạy

```powershell
.\.venv\Scripts\python.exe scripts/run_checks.py
.\.venv\Scripts\python.exe scripts/smoke_http.py
.\.venv\Scripts\python.exe -m pip check
.\.venv\Scripts\python.exe -m compileall -q app.py aibotmanh scripts tests
.\.venv\Scripts\python.exe scripts/check_repository.py
git diff --check
```

Reports JSON được sinh từ kết quả thật, không tự ghi số pass khi script fail. Chạy tests cần dependency dev đã review; không cần API key và không chạm database cá nhân. `audit_baseline.py` chỉ cần khi đối chiếu lịch sử, không nằm đường test thường xuyên.
