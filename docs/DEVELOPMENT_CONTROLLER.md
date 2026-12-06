# Development Controller

Controller là tiến trình vận hành riêng của AIBotManh. Nó nhận lệnh điều khiển cố định,
lưu hàng đợi và phê duyệt, kiểm tra commit và chuyển coding đến workflow GitHub hiện có.
Trạng thái mặc định là tạm dừng. Dashboard nghiệp vụ vẫn dùng DB của nó.

## Thiết lập Telegram trên Mac

1. Tạo một bot riêng qua BotFather. Dùng bot trong chat riêng với owner. Nếu bot đã có webhook,
   dùng bot khác cho controller.
2. Từ thư mục AIBotManh chạy `.venv/bin/python scripts/dev_controller.py setup-telegram`.
   Nhập token ở ô ẩn trong Terminal. Dán lệnh `/pair …` mà Terminal hiển thị vào chat riêng
   với bot. Đối chiếu User ID và Chat ID trên Terminal rồi nhập `YES`. Setup gửi một tin thử.
3. Chạy `.venv/bin/python scripts/dev_controller.py run`. Với liên kết owner đã lưu, lệnh này
   tự bật Telegram. Controller lấy token từ `AIBOTMANH_DEV_TELEGRAM_TOKEN`, mục Keychain đúng
   tên hoặc ô nhập ẩn trong Terminal theo thứ tự đó. Dùng `run --keychain` để chỉ lấy từ
   Keychain, hoặc `run --local-only` để chạy riêng hàng đợi local.
4. Dùng `/status` để xem heartbeat, `/progress` hoặc `/report` để xem các job, và
   `/security` để xem kết quả kiểm gần nhất. Với `--audit-project 1` và token owner
   AIBotManh, `/security` đọc thêm trạng thái báo cáo System Auditor đã lưu qua API local.
5. Dùng `/pause` để chặn claim và dispatch mới, `/resume` để tiếp tục, `/stop` để
   hủy lượt đang chờ và dừng tiến trình. Sau `/stop`, chạy lệnh `resume` tại Terminal,
   rồi khởi động lại tiến trình. Lượt đã gửi GitHub được đối soát khi khởi động lại.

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

## Gửi tác vụ coding đến GitHub

- Bật và xác thực [Coding Agent](CODING_AGENT.md) trên project đích. Controller gọi API
  `127.0.0.1` của AIBotManh với `AIBOTMANH_DEV_APP_TOKEN` là token owner; runtime giữ
  credential GitHub và cấu hình model. Có thể chỉ định cổng bằng `--api-port`.
- Điều phối trước khi gắn nhãn `aibotmanh-controller-ready` cho một Issue mở, do owner tạo,
  chưa được người khác nhận, có ngân sách và phạm vi coding đã xác nhận. Nhãn này dành cho
  controller. Giữ `aibotmanh-ready` của Local Bridge cho đầu việc nghiệp vụ.
- Tạo nội dung yêu cầu không nhạy cảm trong workspace hoặc thư mục controller. Dùng ví dụ
  `queue-coding --project-id 1 --issue ISSUE_NUMBER --instruction-file PATH web/app.js`.
  Tùy chọn `--after JOB_ID` chờ một công việc đã xác minh hoặc review. Controller tự nhận
  lần lượt các yêu cầu đã duyệt khi đủ điều kiện.
- Controller kiểm lại Issue, owner, phiên bản Issue, SHA đích và Coding Agent đang hoạt động
  trước khi dispatch. Cùng một Issue dùng cùng khóa idempotency trong runtime. Workflow
  hiện hành tạo commit ứng viên và Draft PR trong GitHub-hosted VM. CI phải khớp head SHA
  của ứng viên. Nếu GitHub cần duyệt cho chạy CI, thao tác đó thực hiện ở GitHub.
- Khi có CI thành công, trạng thái `review_required` chờ owner đọc diff và review trên
  GitHub. Controller xác nhận **APPROVED** từ đúng owner trên đúng SHA và chuyển sang
  `reviewed`. Bằng chứng này không tự thay checklist. Kiểm thử có lỗi hoặc chưa rõ dispatch
  cần được đọc và xử lý trước khi tiếp tục. Sau lỗi chưa rõ POST, controller tìm receipt
  bằng mã Issue và đối soát, không gửi lại POST.

Codex chạy trong GitHub-hosted runner qua official Codex Action đã pin của repo.
Antigravity CLI có chế độ headless chính thức `agy -p --mode default --sandbox --output-format json`.
Nghiệm thu Antigravity cần binary đã duyệt và runner cô lập có cấu hình xác thực riêng.
Máy hiện tại chưa có `agy`, nên luồng review/sửa tự động bằng Antigravity chưa hoạt động.
Workflow hiện tại vẫn kết thúc ở Draft PR hoặc trạng thái cần người kiểm tra.
[Codex non-interactive](https://developers.openai.com/codex/noninteractive) ·
[Antigravity headless](https://antigravity.google/docs/cli/headless/) ·
[Review theo commit](https://docs.github.com/en/rest/pulls/reviews)

## Chạy nền bằng launchd

Trong **Keychain Access**, lưu mục mật khẩu riêng có tên dịch vụ
`com.aibotmanh.development-controller.telegram`, tài khoản là username macOS và mật khẩu
là Bot Token. Nếu cần coding qua runtime local, mục riêng
`com.aibotmanh.development-controller.app` chứa token owner.

Chạy lại `setup-telegram --keychain` khi cần đổi bot. Kiểm tra chạy foreground trước khi cài.
Khi đã xác nhận cài chạy nền, dùng lệnh dưới đây. Thêm `--coding-keychain` nếu đã chuẩn bị
token owner trong Keychain.

```sh
.venv/bin/python scripts/dev_controller.py install-launchd --confirm
```

Lệnh tạo và nạp LaunchAgent cho phiên đăng nhập macOS. Máy ngủ, tắt hoặc chưa đăng nhập thì
controller local chưa thể chạy. Có thể khởi động lại LaunchAgent đã cài bằng
`launchctl kickstart gui/$(id -u)/com.aibotmanh.development-controller`.

Thư mục mặc định là `~/Library/Application Support/AIBotManh/DevelopmentController` với
quyền riêng. SQLite tại đây giữ hàng đợi, trạng thái Telegram, quyết định và sự kiện.
Mỗi lượt kiểm host có timeout 180 giây mỗi bước. Một lượt verify bị ngắt có thể được
khởi chạy lại hữu hạn khi vẫn còn phê duyệt, còn lượt coding chưa rõ chỉ đối soát. Controller
giới hạn 8 lần claim trong 24 giờ. Coding Agent giữ quota riêng, chi phí provider vẫn tính ở
tài khoản model. Tắt controller không ảnh hưởng Chat, queue nghiệp vụ hay Local Bridge.
