# Tích hợp AIBotManh với OpenClaw

O03 kết nối AIBotManh với OpenClaw Gateway 2026.12.2 qua WebSocket giao thức 4. Gateway chạy trên
cùng máy. Mỗi dự án bật tích hợp có một agent Gateway riêng chỉ sinh văn bản. AIBotManh giữ lịch
sử Chat, Memory, Knowledge đã xác nhận, hàng đợi, phê duyệt và sổ ngân sách.

## Cấu hình

1. Chuẩn bị Gateway riêng theo bản pin đã review ở [nghiên cứu O01/O02](OPENCLAW_RESEARCH.md).
   Bind vào loopback, bật token auth và dùng môi trường/state riêng. Chỉ cấu hình một model được
   duyệt, với giới hạn đầu ra thực tế từ 1 đến 2000 token. Tắt fallback, công cụ, agent phụ, skill,
   plugin, MCP và các kênh gửi ra ngoài. Trên bản pin thử nghiệm, dùng
   `tools: { deny: ["*"], toolSearch: false }`. Cần tắt cả `toolSearch` để loại các tool khám phá
   mà `tools.effective` không liệt kê. Dùng workspace sạch, không dùng chung workspace hay agent
   giữa các dự án. Cấu hình Gateway do owner kiểm soát.
2. Đặt `OPENCLAW_GATEWAY_URL` và `OPENCLAW_GATEWAY_TOKEN` trong môi trường khởi chạy API và worker.
   URL mặc định là `ws://127.0.0.1:18789`. Adapter chỉ chấp nhận IP literal `127.0.0.1` hoặc
   `[::1]` với cổng tường minh, không theo proxy hay redirect. Token Gateway chuyên dụng dài tối
   thiểu 24 ký tự, khác owner token, khóa provider và credential GitHub. Token runtime chỉ được gửi
   đến URL khớp với môi trường. Tùy chọn `OPENCLAW_TIMEOUT_SECONDS` nhận 1–180 giây, mặc định 60.
3. Vào **Cài đặt → OpenClaw Gateway** ở dự án. Kiểm tra kết nối bằng token môi trường hoặc token
   nhập một lần. Ô mật khẩu được xóa khi gửi. API không lưu hoặc trả giá trị đã nhập.
4. Nhập ID agent, model dạng `provider/model`, giới hạn token và đánh dấu xác nhận cấu hình văn
   bản. Bật cho dự án rồi lưu. Quyền này chọn OpenClaw cho AI Chat và tác vụ tạo bản nháp
   Content, Research, SEO và QA, kể cả job còn chờ khi worker nhận việc. Trong kế hoạch Agent,
   bước Content gọi Gateway và QA tiếp tục kiểm bản nháp qua workflow hiện có. Tắt tích hợp để dùng
   [provider trực tiếp của dự án](AI_CONNECTIONS.md) cho lượt mới. Lượt OpenClaw lỗi không tự động
   gửi sang provider khác.

Owner quản lý cấu hình và API Gateway. Chat thường tiếp tục áp dụng quyền reader/editor theo dự
án. Tích hợp mặc định tắt. Một agent Gateway đã gán cho dự án giữ nguyên quyền sở hữu, kể cả sau
khi tắt tích hợp hoặc đổi cấu hình.

## API owner-only

Tất cả các đường dẫn sau dùng `project_id` và xác thực riêng theo dự án.

| Phương thức và đường dẫn | Hành vi |
|---|---|
| GET, PUT `/api/openclaw/settings` | Đọc hoặc lưu quyền bật tích hợp và cấu hình công khai theo dự án |
| POST `/api/openclaw/probe` | Kiểm tra bắt tay token, protocol và các RPC cần thiết |
| GET `/api/openclaw/agents` | Xác minh agent đã gán có trong Gateway, lược bỏ thông tin máy chủ và agent khác |
| GET `/api/openclaw/sessions` | Liệt kê lượt Chat hoặc task đã gắn với phiên Gateway trong dự án |
| POST `/api/openclaw/chat` | Gửi qua cùng luồng Chat; bắt buộc `Idempotency-Key` |
| GET `/api/openclaw/sessions/{run_id}/history` | Đọc phản hồi văn bản và usage đã khớp lượt |
| GET `/api/openclaw/sessions/{run_id}/tools` | Đếm công cụ trong bản xem trước của phiên |
| POST `/api/openclaw/sessions/{run_id}/reconcile` | Đối soát lượt và cập nhật số token nếu có bằng chứng |
| POST `/api/openclaw/sessions/{run_id}/cancel` | Xin Gateway hủy lượt Chat theo đúng ID |

Các phiên tạo tự động khi Chat hoặc task cần dispatch. Task dùng endpoint hủy hiện có
`POST /api/tasks/{task_id}/cancel`. Tạo/sửa/xóa agent Gateway thuộc O04. API Tools chỉ đọc.
Chat thường qua `POST /api/chat`. Khi dự án dùng OpenClaw, client gửi kèm `Idempotency-Key`. Client
có thể khóa runtime mà mình định gọi bằng `X-Chat-Runtime: openclaw` hoặc `X-Chat-Runtime: direct`
để nhận 409 nếu quyền cấu hình đã đổi. Cùng khóa OpenClaw sau dispatch không tạo lượt thứ hai.

## Dispatch, hủy và ngân sách

- Mỗi lượt dùng một phiên riêng, do backend chọn key. Gateway phải xác nhận đúng model đã duyệt,
  và bản xem trước của phiên phải có danh sách công cụ rỗng. Bản xem trước chỉ là kiểm tra bổ sung.
  Cấu hình Gateway đã được owner xác nhận mới là nơi chặn công cụ, fallback, plugin và agent phụ.
  Adapter chỉ yêu cầu scope `operator.read` và `operator.write`. Không có endpoint RPC tùy ý hoặc
  đường cấp quyền thực thi.
- Dùng chung reservation hiện có và ghi ID đối chiếu trước `chat.send`. Kiểm lại pause, cấu hình,
  quyền tạo draft, session và lease trước khi gửi. Gửi trong phiên riêng với `deliver: false`.
  AIBotManh lưu phản hồi hoặc artifact đúng project sau khi kiểm tra kết quả đến muộn và credential.
  SQLite chỉ giữ transaction trong lúc đọc/ghi cục bộ.
- Mất kết nối sau dispatch chỉ kết nối lại để đọc bằng `agent.wait` và `chat.history`. Adapter
  kiểm physical session ID, run ID và các dòng transcript khớp trước khi đối soát. Khi chưa đủ bằng
  chứng, usage giữ trạng thái unknown với mức token đã dự trữ. Model trên Gateway phải áp dụng
  giới hạn đầu ra owner đã ghi. Sổ AIBotManh tính request và output token, còn chi phí tiền tệ
  vẫn unknown. Đối soát thủ công không tự tạo bản nháp hoặc thêm lại tin chat đến muộn.
- Lượt đang chạy nhận yêu cầu hủy qua SQLite và gọi `chat.abort` trên chính WebSocket đã gửi lượt.
  Nếu WebSocket gốc đã mất hoặc lượt kết thúc trước khi Gateway xác nhận, API báo chưa xác nhận hủy.
  Hủy không hoàn tác phần đã
  tính phí. Xóa Chat giữ usage, chặn lưu phản hồi đến muộn và ẩn phản hồi Chat đã xóa khỏi API lịch
  sử tích hợp. Gateway quản lý retention transcript của chính nó, kể cả ngữ cảnh đã gửi.

## Kiểm thử và phạm vi còn lại

Chạy `python scripts/openclaw_smoke.py /path/to/reviewed/openclaw.mjs` với OpenClaw pin 2026.12.2,
Node và Chrome/Edge đã cài. Script dùng cổng loopback, cấu hình tạm, dữ liệu tạm và token tạo riêng.
Model HTTP trả đáp án fixture có nhãn và từ chối request có khai báo công cụ.
`tests/test_openclaw.py` dùng Gateway fixture riêng để chủ động gây sai token, lỗi kết nối,
timeout, mất ACK và kết quả đến muộn. Xem [báo cáo kiểm thử](TEST_REPORT.md).

Python dùng [websockets 17.4](https://pypi.org/project/websockets/17.4/) theo BSD-3-Clause.
Wheel universal được pin SHA256 trong các lock. PyPI/OSV không trả advisory áp dụng khi review
artifact; xem [bằng chứng dependency](reports/openclaw-websockets.json).

Vilao live, Docker/VPS, ACP và tool-execution roundtrip vẫn **BLOCKED**. O04–O07 giữ theo
[checklist](MASTER_TASKS.md). Trước khi triển khai thật cần kiểm lại Node theo [nghiên cứu
OpenClaw](OPENCLAW_RESEARCH.md), kiểm thử runtime/provider và diễn tập backup/restore
Gateway trong môi trường được duyệt.
