# Development Controller

Controller là tiến trình vận hành riêng của AIBotManh. Nó nhận lệnh và câu tiếng Việt đã định tuyến,
lưu hàng đợi và phê duyệt, kiểm tra commit và chuyển coding đến workflow GitHub.
Trạng thái mặc định là tạm dừng. Dashboard nghiệp vụ vẫn dùng DB của nó.

## Dùng bot đã liên kết

Chạy `.venv/bin/python scripts/dev_controller.py run` để dùng lại liên kết owner đang lưu.
Controller lấy token từ `AIBOTMANH_DEV_TELEGRAM_TOKEN`, mục Keychain đúng tên hoặc ô nhập ẩn
trong Terminal theo thứ tự đó. `run --keychain` chỉ đọc Keychain. `run --local-only` chỉ chạy
hàng đợi local. `setup-telegram` dành cho lần liên kết đầu tiên hoặc khi chủ động đổi bot.

| Lệnh | Kết quả |
|---|---|
| `/help` | Danh sách lệnh và ví dụ tiếng Việt. |
| `/status` | Chế độ, heartbeat và số việc theo trạng thái. |
| `/progress`, `/tasks` | Tiến độ đã ghi nhận, số việc còn lại và tối đa sáu mục trong hàng đợi. |
| `/report` | Tiến độ, lỗi job, lỗi Telegram gần nhất và kết quả nhận Issue. |
| `/security` | Kết quả kiểm tra repository và các việc lỗi hoặc bị chặn. Với `--audit-project 1` và token owner, thêm trạng thái báo cáo System Auditor đã lưu qua API local. |
| `/pause`, `/resume` | Tạm dừng hoặc tiếp tục nhận và gửi việc. |
| `/stop` | Hủy phê duyệt chưa dùng, dừng kiểm thử local đang chạy và chặn lượt gửi mới. Bot tiếp tục nghe `/resume`, controller vẫn đối soát lượt GitHub đã gửi. |

Bot nhận các cách diễn đạt tiếng Việt như “Hệ thống làm đến đâu rồi?”, “Còn bao nhiêu nhiệm vụ?”,
“Đang gặp lỗi gì?”, “Tiếp tục hoàn thiện hệ thống.” và “Gửi báo cáo bảo mật.”. Các câu được nhận
diện theo danh sách, có thể bỏ dấu. Lệnh đổi chế độ có hiệu lực trong 5 phút kể từ lúc gửi.

Mỗi quyết định qua nút **Duyệt** hoặc **Từ chối** gắn với yêu cầu, commit, project và phạm vi
đã hiển thị. Nút hết hạn sau 15 phút. Telegram lặp lại update hoặc bấm lần nữa không lặp
lại quyết định. Controller lọc theo cả User ID, Chat ID và loại chat riêng.
[Telegram Bot API](https://core.telegram.org/bots/api)

### Nếu bot im lặng

Giữ controller ở `paused`. Với tiến trình foreground, bấm **Ctrl+C** tại cửa sổ đang chạy rồi
khởi động lại. Nếu đã có liên kết owner, dùng tiếp bot hiện tại.

```sh
.venv/bin/python scripts/dev_controller.py run
```

Mở một Terminal khác để chạy `.venv/bin/python scripts/dev_controller.py status`. Mục
`telegram` hiển thị nguồn token, nhịp getUpdates, offset, lệnh đã xử lý, lần trả lời đã được
Telegram xác nhận và mã lỗi gần nhất. `telegram-doctor` kiểm token với đúng bot đã lưu và
phát hiện webhook mà không lấy hoặc xác nhận các update. Mã `getUpdates/http_409` khi webhook
đã tắt thường do một poller khác đang lấy update. Kiểm tra các tiến trình đang chạy trước khi
khởi động thêm. Nếu `sendMessage` lỗi, xem mã lỗi rồi gửi lại `/status`.

### Báo cáo checkpoint của Issue #7

Từ tài khoản vận hành local, đưa mã nhiệm vụ và SHA đã review vào hàng đợi. Ví dụ sau cần SHA
thuộc `main` local và ID workflow `ci.yml` thành công cho đúng SHA trên GitHub chính thức.

```sh
.venv/bin/python scripts/dev_controller.py queue-report --task T02 --sha COMMIT_SHA --outcome completed --detail fixture_only --ci-run CI_RUN_ID
.venv/bin/python scripts/dev_controller.py report-status RECEIPT_ID
```

`queue-report --help` liệt kê kết quả hoàn thành, lỗi, blocker và cần owner xem xét. Báo cáo dùng
mẫu cố định, liên kết Issue #7 và không phê duyệt hay khởi chạy coding. Controller gửi bằng poller
đã ghép cả khi coding đang dừng. Biên nhận `confirmed` được ghi sau xác nhận đúng chat cùng mã
tin nhắn hợp lệ của Telegram. Mỗi nhiệm vụ, SHA và kết quả có đúng một bản ghi.

Giới hạn Telegram có phản hồi rõ được thử tối đa ba lượt theo `retry_after`. Nếu `unknown`, hãy
đối chiếu mã nhiệm vụ, SHA và trạng thái trong chat riêng. Giữ biên nhận để đối soát và tránh gửi
lặp. Không dùng `setup-telegram` để khôi phục trong lúc poller hiện tại đang chạy.

### Giám sát theo giờ

LaunchAgent có cả `--audit-project` và `--github-project` trỏ cùng dự án sẽ lưu một snapshot mỗi
giờ, kể cả khi dừng coding. Xem `ops_watch` trong `status` hoặc gửi `/report` để đọc thời điểm,
trạng thái và cảnh báo. Monitor kiểm `/ready` cho API/DB, lease và hàng đợi, báo cáo Auditor gần
đây, tình trạng poll Telegram, cấu hình Gateway/MCP và CI `push` của đúng SHA `main`.

`PASS` nghĩa là điều kiện quan sát ở thời điểm ghi đạt. `SKIP` gồm tích hợp tắt, CI đang chờ hoặc
báo cáo Auditor đã cũ. `BLOCKED` chỉ dữ liệu hoặc cấu hình chưa đủ. `FAIL` là lỗi đã quan sát.
MCP/OpenClaw chỉ được kiểm trạng thái cấu hình. Monitor không gọi model, đọc workbook hoặc chạy
hồi quy nặng. Mất GitHub sẽ giữ SHA gần nhất làm mốc cho cảnh báo nếu đã xác minh một lần. Mac
phải thức và còn phiên đăng nhập có LaunchAgent để tiếp tục giám sát.

### Runner Antigravity

CLI `agy` 1.5.25 trên Mac có headless JSON và ACP qua stdio. Cơ chế headless dùng phiên đăng nhập
có sẵn, một lần chạy xong thì thoát. Tự nhận Issue, claim/heartbeat theo SHA, checkpoint và giới
hạn retry thuộc runner của AIBotManh. Chưa có adapter Antigravity đã nghiệm thu các cổng này.
Mac đã lấy JSON quota bằng phiên hiện có. Phép kiểm này không gửi prompt hay chạy tác vụ model.
[Google Antigravity Headless](https://antigravity.google/docs/cli/headless/)

## Thử một lượt kiểm tra thật

```sh
.venv/bin/python scripts/dev_controller.py queue-verify
.venv/bin/python scripts/dev_controller.py approve JOB_ID FINGERPRINT
.venv/bin/python scripts/dev_controller.py resume
.venv/bin/python scripts/dev_controller.py run --once
.venv/bin/python scripts/dev_controller.py status
```

Có thể dùng nút Telegram thay cho lệnh `approve`. Lượt kiểm tra chạy với snapshot của đúng
commit `main` chính thức, cây làm việc sạch và các lệnh cố định của repo. Controller thực thi
quét mẫu credential, regression và HTTP smoke thật trong bản sao tạm. Production DB, dữ liệu
nghiệp vụ và cấu hình của người dùng nằm ngoài bản sao. Các kết quả ở đây là kiểm tra phần mềm
với dữ liệu kiểm thử riêng. Controller giữ kết quả và mã lỗi, tránh đưa log thô lên Telegram.

## Tự nhận và xử lý Issue GitHub

### Autonomous Development

Với LaunchAgent đã cài bằng `--coding-keychain --github-project 1`, gửi `/resume` trên Telegram.
Controller đọc `MASTER_TASKS.md` tại SHA `main` của GitHub và tìm Issue theo thứ tự checklist,
kiểm tra định kỳ tối đa một lượt mỗi 10 phút khi hàng đợi trống. Có thể yêu cầu quét ngay từ repo
bằng `.venv/bin/python scripts/dev_controller.py queue-campaign --project-id 1`.

Issue #7 là điều phối tổng. #5 và #6 đã có bản sửa trên `main`. Controller tự loại cả ba số
này, kể cả khi có nhãn hoặc đã nằm trong đợt cũ, và giữ nguyên lịch sử yêu cầu.

Để giao việc theo đợt, Issue do owner tạo mang nhãn `aibotmanh-controller-ready` và có JSON:

```json
{"project_id": 1, "task_id": "F05", "depends_on": [], "instruction": "Mô tả một thay đổi cụ thể và tiêu chí kiểm thử có thể xác minh.", "paths": ["docs/CI_SETUP.md"]}
```

`task_id` phải là một dòng chưa nghiệm thu và có mã duy nhất. `depends_on` liệt kê các mã
phải được đánh dấu nghiệm thu trước khi chạy. Hạng mục tổng hợp hoặc có mã trùng cần làm rõ
trong checklist. Issue đã được nhận, có assignee, nhận xét, nhãn của Local Bridge hoặc dấu
`[Codex]` hay `[GitHub Automation]` được bỏ qua. Các tác nhân bên ngoài cần đánh dấu quyền nhận
việc trong GitHub để controller quan sát được. Local Bridge và Coding Agent dùng cùng ràng buộc
claim theo Issue trong cơ sở dữ liệu API.

Một lần duyệt Telegram có hiệu lực trong 24 giờ, tối đa ba Issue có phiên bản và phạm vi cố định.
Mỗi lượt đối chiếu lại nội dung Issue, checklist, điều kiện phụ thuộc và `main` tại SHA gửi
workflow. Workflow tạo commit trên `bot/coding-<request_id>`, xác minh SHA của ref và mở Draft PR.
CI được dispatch trên chính ref đó với quyền đọc. Kết quả được đối soát theo mã request, nhánh
và SHA. Owner review Draft PR ở GitHub trước khi tích hợp. Phụ thuộc chỉ được coi là đạt khi
checklist `main` xác nhận. `/stop` thu hồi quyền gửi việc mới của đợt.

Hết đợt, Telegram báo kết quả và controller có thể đề xuất đợt mới nếu thấy phạm vi mới.
Khi tất cả ô trong checklist đã được đánh dấu và CI push trên `main` qua cho SHA hiện tại,
controller báo kết quả nghiệm thu và dừng hàng đợi. Bot vẫn nhận lệnh để xem báo cáo.
Các ô đang chờ credential, dữ liệu thực hoặc nghiệm thu nghiệp vụ tiếp tục được giữ mở.

### Quyền và môi trường cần có

- Token owner của API local lưu trong mục Keychain `.app`. Runtime phải chạy nền, bật Coding
  Agent cho project và có `CODING_GITHUB_TOKEN` của chính owner, chỉ cấp cho repo chính thức.
  Quyền token gồm Actions read/write, Contents read và Pull requests read. Quyền Issues
  read/write cần cho thao tác tạo nhãn hoặc Issue mới qua API GitHub.
- Job phát hành dùng `GITHUB_TOKEN` để tạo branch, Draft PR và gọi CI. Nhánh `main` vẫn đi qua
  review và quy tắc bảo vệ của repo. Chế độ sinh mã trên GitHub-hosted runner cần Model ID và
  secret của provider. Chế độ Local Codex dùng phiên đăng nhập ChatGPT đã có trên Mac.
- Duyệt phạm vi đợt qua Telegram, sau đó review diff/merge ở GitHub khi sẵn sàng. CI dispatch
  là bằng chứng bổ sung trên đúng ứng viên. GitHub vẫn có thể cần duyệt riêng cho các check
  PR bắt buộc của branch protection.
  [GitHub workflow dispatch](https://docs.github.com/en/rest/actions/workflows#create-a-workflow-dispatch-event)

### Local Codex Runtime trên macOS

Controller có thể dùng CLI native macOS arm64 đã kiểm tra ở phiên bản `0.174.0`. Lệnh `codex
login status` cần xác nhận ChatGPT. Phiên xác thực file hiện có được tham chiếu từ thư mục tạm
với quyền đọc trong sandbox. CLI chạy với `read-only`, không child process và không cấp các token
GitHub, Telegram hay API nội bộ. GitHub chỉ nhận đề xuất mã, yêu cầu và các dấu vân tay cần kiểm.
Ứng viên được kiểm cú pháp trên worktree rời, review trong lượt Codex riêng, có tối đa một lượt
sửa theo phát hiện của reviewer. Validator GitHub độc lập chạy ứng viên trước Draft PR và
publisher đối chiếu dấu vân tay. Bộ kiểm thử ứng viên chạy trên runner GitHub.

```zsh
.venv/bin/python scripts/dev_controller.py pause
.venv/bin/python scripts/dev_controller.py enable-local-codex
launchctl kickstart -k "gui/$(id -u)/com.aibotmanh.local-api"
launchctl kickstart -k "gui/$(id -u)/com.aibotmanh.development-controller"
.venv/bin/python scripts/dev_controller.py resume
```

Dùng `enable-local-codex --retry-issue NUMBER` một lần khi Issue đã thất bại rõ ràng ở lượt
cloud và giữ nguyên phiên bản. Nếu đợt còn hiệu lực và bao gồm Issue, controller giữ phê duyệt
đã có. Các trường hợp còn lại cần phê duyệt lượt mới qua Telegram. API kiểm publisher cũ đã
bỏ qua và nhánh cũ vắng mặt, rồi tạo receipt local riêng. Nếu lượt local thất bại trước xuất bản,
lệnh này cho phép đúng một lượt phục hồi trên SHA `main` mới, cùng phạm vi Issue và có phê
duyệt mới qua Telegram. Nếu yêu cầu duyệt hết hạn sau 15 phút và lượt phục hồi chưa được nhận,
có thể chạy lại lệnh để gửi yêu cầu duyệt mới. Lịch sử và nút duyệt cũ vẫn hết hạn. Khi ChatGPT báo giới
hạn sử dụng, controller báo qua Telegram và tạm dừng. Sau khi hạn mức được cấp lại, owner có
thể gửi `/resume` và quyền duyệt còn hạn được giữ. Controller chỉ dùng ChatGPT ở chế độ local.
[Codex non-interactive](https://developers.openai.com/codex/noninteractive) ·
[Codex authentication](https://developers.openai.com/codex/auth)

### Issue duyệt riêng

- Bật và xác thực [Coding Agent](CODING_AGENT.md) trên project đích. Controller gọi API
  `127.0.0.1` của AIBotManh với `AIBOTMANH_DEV_APP_TOKEN` là token owner; runtime giữ
  credential GitHub và cấu hình model. Có thể chỉ định cổng bằng `--api-port`.
- Bật nhận Issue bằng `run --github-project 1`. Controller chỉ đọc repo chính thức, lần lượt
  xét Issue mở do owner tạo, chưa có assignee hoặc comment và mang nhãn
  `aibotmanh-controller-ready`. Dùng object JSON thuần làm nội dung Issue.

  ```json
  {"project_id": 1, "instruction": "Sửa mô tả trạng thái trong dashboard và kiểm tra hồi quy.", "paths": ["web/app.js"]}
  ```

  `project_id` phải khớp với lựa chọn khi chạy. Nêu tiêu chí hoàn thành trong `instruction`,
  ghi đường dẫn cụ thể và dùng Issue công khai cho yêu cầu có thể công khai. Issue từng được nhận
  không tự xin duyệt lại. Khi cần gửi lại một Issue hết hạn hoặc đã từ chối, dùng `queue-coding`.
  `aibotmanh-ready` của Local Bridge dành cho đầu việc nghiệp vụ.
- Tạo nội dung yêu cầu không nhạy cảm trong workspace hoặc thư mục controller. Dùng ví dụ
  `queue-coding --project-id 1 --issue ISSUE_NUMBER --instruction-file PATH web/app.js`.
  Tùy chọn `--after JOB_ID` chờ một công việc đã xác minh hoặc review. Controller tự nhận
  lần lượt các yêu cầu đã duyệt khi đủ điều kiện.
- Controller gửi yêu cầu duyệt qua Telegram gắn với Issue, project, phiên bản Issue, SHA và phạm vi.
  Đây là bước xác nhận chạy coding và tạo Draft PR. Controller kiểm lại phạm vi
  trước khi dispatch. Cùng một Issue dùng receipt idempotency có phân biệt runtime. Workflow
  hiện hành tạo commit ứng viên và Draft PR trong GitHub-hosted VM. CI phải khớp head SHA
  của ứng viên. Nếu GitHub cần duyệt cho chạy CI, thao tác đó thực hiện ở GitHub.
- Khi có CI thành công, trạng thái `review_required` kèm link để owner đọc diff và review trên
  GitHub. Controller xác nhận **APPROVED** từ đúng owner trên đúng SHA và chuyển sang
  `reviewed`. Bằng chứng này không tự thay checklist. Kiểm thử có lỗi hoặc chưa rõ dispatch
  cần được đọc và xử lý trước khi tiếp tục. Sau lỗi chưa rõ POST, controller tìm receipt
  bằng mã Issue và đối soát. Khi job đã review hoặc kết thúc với lỗi rõ ràng, controller xét
  Issue hợp lệ tiếp theo. Các job khai báo phụ thuộc vẫn chờ điều kiện `--after`.

Mặc định chạy một lần sinh bản sửa. Owner có thể đặt Actions variable
`AIBOTMANH_CODING_REPAIR_ONCE=true` để cho phép thêm tối đa một lượt model trong cùng workflow.
Điều kiện là bộ regression gốc chạy đạt trên base và ứng viên lỗi ở bộ regression đó.
Ứng viên sửa dùng cùng base, chỉ sửa đường dẫn cũ và chạy lại toàn bộ validator độc lập. Cấu hình
lỗi, timeout, lỗi HTTP/browser và kết quả dispatch chưa rõ cần xử lý theo mã trạng thái.
[GitHub Issues REST API](https://docs.github.com/en/rest/issues/issues) ·
[Quy tắc kích hoạt CI của GitHub](https://docs.github.com/en/actions/how-tos/write-workflows/choose-when-workflows-run/trigger-a-workflow)

Chế độ sinh mã trên GitHub-hosted runner gọi official Codex Action đã pin của repo.
Workflow kết thúc ở Draft PR hoặc trạng thái cần người kiểm tra. Controller có thể
chạy độc lập với cửa sổ Antigravity.
[Codex non-interactive](https://developers.openai.com/codex/noninteractive) ·
[Review theo commit](https://docs.github.com/en/rest/pulls/reviews)

## Chạy nền bằng launchd

LaunchAgent dùng lại state đã ghép và cần đọc token của **chính bot hiện tại** từ Keychain.
Nếu trước đây token chỉ nhập ẩn trong Terminal, lưu lại token đó trong Keychain Access với tên
dịch vụ `com.aibotmanh.development-controller.telegram`, tài khoản là username macOS.
Thoát controller foreground bằng **Ctrl+C** trước khi nạp LaunchAgent.

```sh
.venv/bin/python scripts/dev_controller.py install-launchd --confirm
launchctl print "gui/$(id -u)/com.aibotmanh.development-controller"
.venv/bin/python scripts/dev_controller.py status
```

Với lần cài đầu có nhận Issue, API AIBotManh cần chạy riêng ở `127.0.0.1:8000`, bật Coding Agent
cho project 1 và có GitHub credential. Có thể chạy API bằng `.venv/bin/python -m uvicorn app:app --host 127.0.0.1 --port 8000`
trong môi trường AIBotManh đã cấu hình. Mục Keychain riêng
`com.aibotmanh.development-controller.app` giữ token owner của API local.

```sh
.venv/bin/python scripts/dev_controller.py install-launchd --confirm --coding-keychain --github-project 1 --audit-project 1
```

Nếu dùng workspace từ launcher Mac, có thể chạy API bằng LaunchAgent riêng trên cùng cổng.
Chỉ định database hiện có và đúng schema. `doctor` kiểm token owner, quyền coding và báo cáo
Auditor theo project.

```sh
.venv/bin/python scripts/dev_runtime.py install --confirm --database data/local-test/workspace.db
.venv/bin/python scripts/dev_runtime.py doctor --project-id 1 --run-audit
```

Nếu token `.app` còn thiếu hoặc sai định dạng, thêm `--provision-owner-key` khi cài API để tạo
token ngẫu nhiên trong mục Keychain riêng theo cổng, ví dụ
`com.aibotmanh.development-controller.runtime-app.8000`. Nạp lại controller để hai tiến trình
cùng dùng mục này. LaunchAgent API nạp token coding riêng từ
`com.aibotmanh.development-controller.github` khi khởi động. Sau khi cập nhật token này, nạp
lại API bằng `launchctl kickstart -k "gui/$(id -u)/com.aibotmanh.local-api"`.

API chạy với listener loopback và database đã chỉ định. Tiến trình này phục vụ controller và
Auditor, không khởi động worker nghiệp vụ của launcher. Khi có `--audit-project`, controller chỉ
làm mới báo cáo đã cũ hơn 5 phút trên API đã xác thực.

Gửi `/help` và `/status` sau khi nạp. Gửi `/resume` khi muốn bắt đầu nhận việc. Để nạp lại mã
mới trong LaunchAgent đang chạy, dùng `launchctl kickstart -k "gui/$(id -u)/com.aibotmanh.development-controller"`.
Nếu lệnh cài bị gián đoạn sau khi ghi plist, có thể thử lại cùng tham số. Nếu plist đang dùng
cấu hình khác, giữ file để kiểm tra trước khi thay. `/stop` dừng hàng đợi, còn `launchctl bootout
"gui/$(id -u)/com.aibotmanh.development-controller"` dừng cả tiến trình nền của phiên hiện tại.
LaunchAgent chỉ chạy trong phiên đăng nhập, khi Mac đang thức. Kiểm `status` để xác nhận heartbeat
và thời điểm Telegram phản hồi. [Hướng dẫn launchd của Apple](https://developer.apple.com/library/archive/documentation/MacOSX/Conceptual/BPSystemStartup/Chapters/CreatingLaunchdJobs.html)

Thư mục mặc định là `~/Library/Application Support/AIBotManh/DevelopmentController` với
quyền riêng. SQLite tại đây giữ hàng đợi, trạng thái Telegram, quyết định và sự kiện.
Mỗi lượt kiểm host có timeout 180 giây mỗi bước. Một lượt verify bị ngắt có thể được
khởi chạy lại hữu hạn khi vẫn còn phê duyệt, còn lượt coding chưa rõ chỉ đối soát. Controller
giới hạn 8 lần claim trong 24 giờ. Coding Agent giữ quota riêng. Runtime local sử dụng hạn mức
ChatGPT và runtime cloud sử dụng ngân sách provider. Tắt controller không ảnh hưởng Chat, queue
nghiệp vụ hay Local Bridge.
