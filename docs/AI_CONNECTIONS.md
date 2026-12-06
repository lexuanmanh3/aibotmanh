# Kết nối AI theo dự án

Database lưu dữ liệu Cấu hình AI, workflow và OpenClaw. Owner chọn provider trực tiếp,
uỷ quyền, kiểm tra metadata và ngắt kết nối. Credential reader/editor đọc trạng thái trong đúng dự
án, editor có thể sử dụng AI qua quyền chạy task/Chat và ngân sách hiện hành. Khi owner bật
[OpenClaw](OPENCLAW_INTEGRATION.md) cho dự án, Chat và các bước sinh văn bản dùng Gateway.

Trong **Cấu hình AI**, chọn trực tiếp một phương thức trong danh sách rồi lưu cho dự án.
Ô Model ID và hướng dẫn hiển thị theo phương thức đã chọn. Nút **Thiết lập OpenClaw**
đưa owner đến cấu hình Gateway của cùng dự án.

## Cấu hình local

1. Cài wheel đã khóa hash bằng hướng dẫn [cài đặt theo nền tảng](../README.md#chạy-trên-máy-hiện-tại).
   Lock Windows, Mac ARM64 và Linux đã bao gồm lock OAuth.
2. Đặt `AIBOTMANH_OAUTH_VAULT_KEY` bằng khóa ngẫu nhiên riêng 32 byte dạng base64url, lấy từ secret store của máy. Lệnh Python `secrets.token_urlsafe(32)` sinh đúng định dạng. Giữ khóa ổn định qua restart, lưu riêng với SQLite/backup và giữ cùng giá trị trong server lẫn worker. Nếu mất khóa, ngắt và uỷ quyền mới. Không dùng `APP_TOKEN`, Google client secret hay API key thay khóa này.
3. Đặt `AIBOTMANH_OAUTH_ORIGIN` đúng URL local, ví dụ `http://127.0.0.1:8000`. Mở dashboard bằng chính host/cổng này. Callback đầy đủ là `/api/ai-connections/oauth/callback` trên origin đó. OAuth hiện dành cho HTTP loopback literal trên máy owner. Không cấu hình public ingress hoặc reverse proxy để nhận callback.
4. Trong **Cấu hình AI**, chọn phương thức, lưu cấu hình dự án, bấm **Chuẩn bị uỷ quyền OAuth** và mở liên kết trong tab mới. Giữ tab dashboard cũ mở. Sau khi callback kết thúc, quay lại tab đó để đọc trạng thái đã lưu. Trạng thái uỷ quyền và quyền chạy model được xác nhận riêng.

### Google OAuth và Vertex AI

- Tạo OAuth client loại **Desktop app** trong Google Cloud, cấu hình consent screen và người dùng test nếu ứng dụng còn ở chế độ Testing. Đặt `AIBOTMANH_GOOGLE_CLIENT_ID` và `AIBOTMANH_GOOGLE_CLIENT_SECRET` nếu Google cấp/yêu cầu. Luồng dùng PKCE S256, scope `cloud-platform` và yêu cầu offline access để worker làm mới token.
- Bật Vertex AI API và billing cho Google Cloud project đích. Tài khoản uỷ quyền cần IAM phù hợp để chạy model. Trong dashboard nhập Cloud Project ID hoặc Project Number, vị trí và model Gemini có hỗ trợ Vertex. `global` dùng endpoint Google toàn cục. Một region, ví dụ `us-central1`, dùng hostname theo region.
- Adapter `generateContent` gửi ở endpoint Google xác định từ ba trường được kiểm tra, giữ system instructions riêng và truyền `maxOutputTokens`. Usage lấy token đầu vào và cộng token suy nghĩ vào token đầu ra khi provider báo. Kết nối đã uỷ quyền chưa chứng minh IAM/model/billing. Bước kiểm chứng live cần owner cho phép một lượt inference tại đúng Cloud project và model.
- Ngắt dự án xóa credential nội bộ của dự án. Để thu hồi tại Google, dùng tài khoản Google. Thu hồi grant Google có thể ảnh hưởng các kết nối dùng chung OAuth client và tài khoản.

Nguồn chính thức: [Google OAuth Desktop apps](https://developers.google.com/identity/protocols/oauth2/native-app), [Vertex authentication](https://cloud.google.com/vertex-ai/docs/authentication), [Gemini generateContent](https://docs.cloud.google.com/vertex-ai/generative-ai/docs/model-reference/inference), [giới hạn token suy nghĩ](https://docs.cloud.google.com/gemini-enterprise-agent-platform/models/thinking).

### Sign in with ChatGPT

- Owner có thể bật `AIBOTMANH_CHATGPT_OAUTH_ENABLED=1` khi môi trường đáp ứng luồng local phù hợp. Lần đầu dùng dynamic registration chính thức, giữ host ID ổn định và dùng đúng issued client ID khi trao đổi code. Việc cấp quyền kiểm chữ ký JWKS, issuer, audience, thời hạn, nonce, subject và consent sử dụng gói ChatGPT. Một dự án giữ một đăng ký đang hoạt động. Tái uỷ quyền dùng issued client ID và yêu cầu cùng subject. Ngắt kết nối xóa bản ghi nội bộ và thử thu hồi phiên OpenAI qua endpoint discovery chính thức. Lần đăng ký mới sau khi ngắt sẽ yêu cầu uỷ quyền lại.
- Kiểm tra metadata có thể đọc catalog model của tài khoản. Adapter Responses đã kiểm hợp đồng SSE với fixture, dùng `store:false`, `stream:true` và yêu cầu sự kiện hoàn tất. **Suy luận qua gói ChatGPT hiện BLOCKED**. Preview không nhận `max_output_tokens`, nên chưa đáp ứng giới hạn bắt buộc của ngân sách mỗi lượt. Chat/task báo trạng thái này trước khi giữ ngân sách và gửi inference. OpenAI API key là phương thức riêng do owner chọn nếu cần cấu hình khác.

Nguồn chính thức: [Sign in with ChatGPT](https://developers.openai.com/siwc/token-sharing-open-source/sign-in), [quản lý phiên/token](https://developers.openai.com/siwc/token-sharing-open-source/profiles-and-sessions), [models và inference](https://developers.openai.com/siwc/token-sharing-open-source/models-and-inference), [preview limits](https://developers.openai.com/siwc/token-sharing-open-source/preview-limitations).

### Vilao, OpenAI và Gemini API key

1. Trên Mac, mở lại `start-test.command` khi cập nhật từ phiên bản cũ. Bấm **Khởi động bản test**.
2. Trong **Cấu hình AI**, chọn dự án và phương thức **Vilao API key**, **OpenAI API key** hoặc
   **Gemini AI Studio API key**. Nhập API key nếu chưa có khóa đã lưu. Bấm **Tải danh sách model**,
   chọn model từ kết quả hoặc nhập Model ID được cấp. Bấm **Lưu cho dự án**.
3. Bấm **Chạy thử model** ở khung kết nối. Lượt thử gửi một câu cố định, dùng tối đa 128 output
   token và hiển thị phản hồi trong phiên dashboard. Lượt được ghi riêng ở mục Usage và tính
   vào ngân sách dự án. Nút thử dùng cấu hình trực tiếp đã lưu, còn OpenClaw có kiểm tra riêng.
4. Vilao dùng endpoint cố định `https://api.vilao.ai/v1`, với catalog từ `GET /v1/models`.
   Khóa Chat và secret `VILAO_API_KEY` của Coding dùng riêng.
   [Tài liệu API Vilao](https://vilao.ai/docs/api-reference)

Để trống ô API key khi sửa Model ID để giữ khóa đã lưu. Mỗi dự án lưu riêng một khóa cho mỗi
phương thức API key. Khi đổi phương thức, adapter dùng khóa của đúng phương thức. Nút **Ngắt kết
nối dự án** yêu cầu xác nhận rồi xóa các khóa nhập qua dashboard trong dự án ấy.

Nếu chưa lưu khóa qua dashboard, adapter có thể dùng `AIBOTMANH_OPENAI_API_KEY`,
`AIBOTMANH_GEMINI_API_KEY` hoặc `AIBOTMANH_VILAO_API_KEY` trong môi trường server và worker.
Khóa đã lưu được ưu tiên. Nếu kho khóa không mở được, runtime báo lỗi để owner xử lý.

Dashboard nhận API key qua HTTPS hoặc HTTP loopback của launcher local. Owner mới có quyền lưu.
SQLite v14 giữ bản mã AES-GCM ràng buộc theo dự án và phương thức. Launcher trên Mac và POSIX
tạo khóa mã hóa riêng trong file `<tên-db>.provider-vault.key` quyền `0600`, rồi truyền khóa
cho API và worker qua môi trường. Khi đưa bản backup sang workspace khác, cấp lại đúng khóa
mã hóa từ kho riêng. Với Windows hoặc server tự khởi chạy, đặt cùng
`AIBOTMANH_PROVIDER_VAULT_KEY` cho API và worker bằng khóa base64url ngẫu nhiên 32 byte.
Kho này dùng khóa riêng với OAuth. [AES-GCM trong cryptography](https://cryptography.io/en/latest/hazmat/primitives/aead/#cryptography.hazmat.primitives.ciphers.aead.AESGCM)

## Ranh giới lưu trữ và kiểm thử

- AES-256-GCM bảo vệ access/refresh token và dữ liệu PKCE. AAD gắn ciphertext với dự án, mode và bản ghi. Cookie HttpOnly/SameSite Lax và state một lần hết hạn sau 5 phút. State lưu dạng băm. Query callback bị loại khỏi ASGI access log, phản hồi chuyển đến trang trung tính có no-referrer. Tệp backup giữ SQLite ciphertext và cần cùng khóa để truy cập; giữ lịch backup/retention phù hợp.
- Callback/refresh trao đổi mạng ngoài transaction. Cấu hình được đóng dấu revision và kiểm lại trước khi persist token hoặc đánh dấu dispatch inference. Refresh chỉ có một claim bền vững; nếu kết quả mơ hồ, uỷ quyền lại để tránh phát lại refresh token có thể đã xoay. Dự án bị ngắt sẽ chặn dispatch mới, request đã dispatch vẫn theo luồng đối soát/usage hiện tại.
- Chat và các task text draft dùng chung resolver. Trong [luồng Agent tích hợp](SYSTEM_INTEGRATION.md), Content gọi model đã chọn cho dự án. Manager, Research, SEO, Design, QA và Learning dùng các chức năng theo quy tắc. Coding và System Auditor giữ luồng riêng.
- Nhà phát hành/giấy phép theo [cryptography](https://pypi.org/project/cryptography/51.0.0/) (Apache-2.0 hoặc BSD-3-Clause), [cffi](https://pypi.org/project/cffi/2.1.1/) (MIT-0), [pycparser](https://pypi.org/project/pycparser/3.12/) (BSD-3-Clause) và [PyJWT](https://pypi.org/project/PyJWT/2.15.1/) (MIT). SHA-256 wheel Win x64/Linux x64/macOS ARM64 đối chiếu PyPI; truy vấn OSV các phiên bản khóa ngày 2026-12-02 không trả advisory. Khóa trong [requirements-oauth.lock.txt](../requirements-oauth.lock.txt).
- **Vilao trực tiếp** đã trả catalog và phản hồi một lượt thử với Model ID `claude-opus-5` trong
  workspace local VIMICRO. Google cần OAuth client thật, consent, dự án, API/IAM/billing và model
  được phép. ChatGPT cần lần uỷ quyền live từ owner đủ điều kiện và còn vướng giới hạn inference
  của preview. [Báo cáo kiểm thử](TEST_REPORT.md)
