# Hướng dẫn chạy bản test local — AIBotManh

Tài liệu này hướng dẫn cách tự mở và kiểm thử AIBotManh trực tiếp trên máy cục bộ (Windows hoặc macOS) bằng backend và SQLite thật, tách riêng database test khỏi workspace chính.

Tab **Lập trình** mới chạy theo [hướng dẫn Coding agent](CODING_AGENT.md). Có thể xem trạng thái default-off mà chưa có key; để bot lập trình thật cần GitHub coding token riêng trong launcher và secret Vilao/Model ID tại GitHub. Chọn model Chat `disabled` không vô hiệu coding đã bật riêng; hãy tắt coding/pause để chặn dispatch mới. Bot không chạy code sinh ra trên máy này.

Để thử AI Chat với Vilao, chọn **`vilao`** ở mục **Chế độ AI**. Launcher điền endpoint cố định và
gợi ý Model ID `claude-opus-5`. Kiểm tra Model ID trong tài khoản Vilao, nhập khóa Chat vào ô
**API key** rồi khởi động. Khóa nhập qua launcher cần nhập lại sau khi đóng phiên. Nếu dùng
**Cấu hình AI → Vilao API key** trên dashboard, hệ thống lưu phương thức và Model ID theo dự án.
[Kết nối AI theo dự án](AI_CONNECTIONS.md)

## Phạm vi và nguyên tắc an toàn

- **Chỉ chạy nội bộ (`127.0.0.1`)**: launcher không mở truy cập mạng ngoài và không triển khai production.
- **Database test riêng**: mặc định lưu tại `data/local-test/workspace.db` (đã nằm trong `.gitignore`, không commit vào Git). Trạng thái hoạt động không chứa bí mật được ghi tại `data/local-test/launcher-state.json`.
- **Lưu ý thư mục OneDrive**: repository hiện nằm trong OneDrive; `.gitignore` không chặn OneDrive tự đồng bộ file trên máy. Không nhập dữ liệu cá nhân nhạy cảm hoặc bí mật vào bản test này nếu chưa tách thư mục lưu dữ liệu phù hợp.
- **Không lưu token ra file hoặc dòng lệnh**: nếu shell hiện tại chưa có `APP_TOKEN`, launcher sinh ngẫu nhiên một owner token 32 byte chỉ dùng trong bộ nhớ của phiên đang chạy; khi đóng cửa sổ launcher, backend/observer dừng và clipboard được xóa nếu vẫn đang giữ token phiên đó.
- **Không có AI giả**: khi chọn `disabled`, hệ thống không tạo kết quả AI giả; gọi chạy task AI sẽ bị chặn rõ ràng (`blocked` / `503`).
- **Chưa tự động xuất bản hoặc sửa hệ thống**: mọi thao tác Research, Knowledge, duyệt bản nháp và System Auditor chỉ chạy theo quyền chủ sở hữu; không có chức năng tự đăng bài lên Facebook/WordPress/Zalo/Drive.

## Khởi chạy nhanh

Yêu cầu đã cài sẵn `.venv` theo [README](../README.md) (launcher không tự cài package từ Internet).

1. Trên **Windows**: nhấp đúp [start-test.cmd](../start-test.cmd) ở thư mục gốc dự án, hoặc chạy từ PowerShell:

```powershell
.\.venv\Scripts\python.exe scripts/start_local.py
```

   Trên **macOS**: nhấp đúp [start-test.command](../start-test.command) trong Finder, hoặc chạy từ Terminal:

```zsh
./start-test.command
# hoặc:
.venv/bin/python scripts/start_local.py
```

2. Trong cửa sổ **AIBotManh · Bản test local**:
   - **Cổng local**: mặc định `8000` (chọn cổng khác `1024–65535` nếu cổng đang bận; launcher không tắt ứng dụng khác đang dùng cổng).
   - **Chế độ AI**:
     - `disabled` *(khuyến nghị khi test lần đầu)*: không cần API key; vẫn kiểm thử đầy đủ Research công khai, Knowledge, Memory, phê duyệt và System Auditor.
     - `inherit`: kế thừa biến môi trường `LLM_*` / `OPENAI_*` đang có sẵn trong shell hiện tại.
     - `openai` hoặc `openai-compatible`: nhập `Model ID`, `Endpoint compatible` (chỉ dùng cho `openai-compatible`, HTTPS từ xa hoặc HTTP loopback) và `API key` chỉ giữ trong phiên hiện tại. Sau khi backend sẵn sàng, ô nhập key trên giao diện tự xóa.
   - **Bật nguồn công khai `vimicro.vn`**: chỉ tự bật chính sách đọc công khai cho `vimicro.vn` khi workspace test chưa có chính sách domain nào; nếu bạn đã tùy chỉnh chính sách trước đó, launcher giữ nguyên.
   - **Chạy System Auditor mỗi 5 phút**: bật observer chỉ đọc (`scripts/system_auditor.py --interval 300`) cho project VIMICRO.
   - **Chạy worker nền liên tục**: tự bật `scripts/worker.py` chạy nền cùng cấu hình DB/AI để tự động xử lý các nhiệm vụ được đưa vào hàng đợi mà không cần bấm thủ công trong AI Office.
3. Bấm **Khởi động bản test** và chờ thông báo `Đã chạy http://127.0.0.1:<cổng>`.
4. Bấm **1. Sao chép token đăng nhập**, sau đó bấm **2. Mở AIBotManh**, dán token vào trang đăng nhập và bấm **Kết nối**.

> Giữ cửa sổ launcher mở trong suốt phiên test. Đóng cửa sổ launcher để dừng sạch cả backend, worker nền và System Auditor; dữ liệu trong `data/local-test/workspace.db` vẫn được giữ lại cho lần chạy sau. Không gửi token hoặc API key qua khung chat.

## Trình tự thao tác kiểm thử gợi ý

Sau khi đăng nhập, mở tab **Bắt đầu test** trên thanh điều hướng để xem bảng trạng thái quan sát thực tế và làm theo hai nhóm sau:

### Nhóm 1 — Không cần API key AI

1. **Research / SEO (Public crawl có giới hạn)**:
   - Kiểm tra danh sách domain được phép đọc (ví dụ `vimicro.vn`).
   - Nhập 1–5 URL HTTPS thuộc domain đã duyệt (ví dụ `https://vimicro.vn/`) và bấm **Crawl và lưu báo cáo nguồn**.
   - Kiểm tra báo cáo trả về có URL, thời điểm fetch, HTTP status, dung lượng byte và mã băm SHA256 thật; thử nhập một URL ngoài allowlist để xác nhận hệ thống từ chối.
2. **Knowledge (Nhập tài liệu, xác nhận và tìm kiếm)**:
   - Mở tab **Knowledge**, nhập một văn bản bạn có quyền sử dụng để tạo `candidate`.
   - Tìm thử bằng ô tìm kiếm — xác nhận `candidate` **không** xuất hiện trước khi owner duyệt.
   - Mở chi tiết mục đó, nhập ghi nhận kiểm chứng của owner và xác nhận đúng version hiện tại, sau đó tìm lại để xem đoạn trích có provenance (`provided_not_fetched`).
3. **System Auditor (Kiểm tra hệ thống chỉ đọc)**:
   - Mở tab **Kiểm tra hệ thống**, xem báo cáo định kỳ hoặc bấm **Chạy kiểm tra** (cooldown 30 giây/project).
   - Trạng thái `attention` báo có hạng mục cần chú ý trong phạm vi kiểm tra, không mặc định là sự cố bảo mật; auditor không tự sửa dữ liệu.

### Nhóm 2 — Khi đã cấu hình model AI thật

1. **AI Chat (hỏi đáp trực tiếp ngay theo dự án)**:
   - Mở tab **AI Chat**, gõ câu hỏi và bấm **Gửi câu hỏi** (hoặc nhấn `Enter`; `Shift+Enter` để xuống dòng).
   - AI trả lời ngay trong ngữ cảnh dự án (có đọc Knowledge đã xác nhận, Memory và lịch sử hội thoại gần nhất của dự án đó), tự lưu lịch sử trong database và tính chung vào ngân sách project.
2. **Nhiệm vụ & worker chạy nền tự động**:
   - Ở tab **Tổng quan**, nhập yêu cầu rồi bấm **Tạo & chạy ngay** để tạo task và đưa thẳng vào hàng đợi cho worker nền tự xử lý (hoặc bấm **Tạo nhiệm vụ** nếu muốn giữ ở `pending`).
   - Mở chi tiết nhiệm vụ để đọc bản nháp, chọn **Yêu cầu sửa** (tạo version mới không ghi đè bản cũ) hoặc **Duyệt đúng phiên bản**.
   - Nếu một lần chạy đồng bộ bị treo quá 300 giây và không còn job worker đang chạy, nút **Phục hồi run bị treo** sẽ xuất hiện để đưa trạng thái về `failed` một cách có chủ ý sau khi bạn tự kiểm tra chi phí/provider.

## Sao lưu hoặc làm mới dữ liệu test

- Muốn sao lưu database test trước khi thử nghiệm lớn, dùng [backup_database.py](../scripts/backup_database.py) theo [OPERATIONS](OPERATIONS.md).
- Muốn bắt đầu lại từ đầu, đóng cửa sổ launcher rồi xóa hoặc di chuyển thư mục `data/local-test/`.

## Những phần chưa sẵn sàng trong bản test này

- Mục tiêu (Goals), Skills, Workflows, Learning, Thử nghiệm (Experiments) và Báo cáo tổng hợp.
- Web search/discovery tự động, GSC, GA4, SERP, tạo ảnh (`design`), xuất bản ngoài (Facebook, WordPress, Drive, Zalo, n8n) và scheduler production.
