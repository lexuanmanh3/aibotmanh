# Google Sheets cho kế hoạch SEO

Owner có thể kết nối nhiều vùng Google Sheets với một dự án và đính kèm tối đa bốn vùng
cho một lượt **AI Chat**. AIBotManh đọc dữ liệu mới từ Google mỗi lần gửi, đưa số dòng và
giá trị ô vào ngữ cảnh của model đang dùng cho dự án, rồi lưu câu trả lời cùng nguồn đã đọc.
Đây là luồng đọc dữ liệu để phân tích và lên kế hoạch.

## Kết nối tài khoản Google

1. Trong Google Cloud, bật Google Sheets API và chuẩn bị một tài khoản dịch vụ riêng cho
   AIBotManh. Chia sẻ đúng workbook cần đọc cho email của tài khoản dịch vụ với quyền **Người xem**.
   Giữ file JSON chứa khóa ở một vị trí riêng ngoài repo với quyền chỉ tài khoản chạy app được đọc.
   [Xác thực tài khoản dịch vụ](https://developers.google.com/identity/protocols/oauth2/service-account)
2. Trên Mac, đóng launcher đang chạy. Từ thư mục repo, mở Terminal và chạy lệnh sau. Đổi đường dẫn
   ví dụ thành đường dẫn tuyệt đối tới file khóa trên máy.

   ```sh
   AIBOTMANH_SHEETS_CREDENTIALS_FILE="/đường/dẫn/riêng/google-sheets.json" ./start-test.command
   ```

   Với API chạy trên VPS, cung cấp biến môi trường trên cho tiến trình API qua cấu hình dịch vụ.
   Adapter yêu cầu scope `spreadsheets.readonly`. [Phạm vi Google Sheets API](https://developers.google.com/workspace/sheets/api/scopes)

   Với LaunchAgent API trên Mac, mục Keychain `com.aibotmanh.local-api.sheets-file.8000` lưu **đường
   dẫn tuyệt đối** của file JSON ngoài repo. File phải thuộc tài khoản chạy API và chỉ tài khoản
   đó đọc được. Dùng tên mục có hậu tố theo cổng API, rồi khởi động lại LaunchAgent API.
3. Trong **AI Chat → Nguồn Google Sheets của dự án**, nhập tên nguồn, link của tab có `gid`
   và vùng có cả tiêu đề cột nếu vùng dùng hàng tiêu đề. Bấm **Thêm nguồn**, rồi **Xem trước**
   để xác nhận đúng dữ liệu và quyền đọc. Có thể thêm nhiều tab và nhiều vùng.

Để dùng cùng nguồn qua MCP, lấy `id` từ API `GET /api/google-sheets/sources?project_id=…` bằng
quyền owner. Mục Keychain `com.aibotmanh.local-api.sheets-mcp.8000` nhận `<project_id>:<source_id>`.
Khởi động lại API, bật **Đọc công cụ qua MCP** và chạy thử `google_sheets_read`. Kết quả là tối đa
năm dòng xem trước, giới hạn 14 KB, kèm cờ `truncated` nếu còn dòng. Thao tác không gửi ô vào AI Chat.

## Lên kế hoạch SEO

Chọn dự án, tích các nguồn muốn dùng và bấm **Soạn yêu cầu kế hoạch SEO tuần**. Sửa câu hỏi theo
mục tiêu rồi bấm **Gửi câu hỏi**. Ví dụ với tab **Internal Link SEO Review**, thử vùng `A1:S30`
để lấy hàng tiêu đề và các dòng đầu. Khi cần ưu tiên các dòng gần đây, chọn phạm vi chứa các
dòng đó. Kế hoạch hiển thị trong AI Chat cùng liên kết, vùng ô, số dòng có dữ liệu và giờ đọc.

Mỗi vùng giới hạn 100 dòng và 40 cột. Dữ liệu gửi mỗi lượt giới hạn 40.000 byte. Chọn ít cột hoặc
ít dòng hơn nếu dữ liệu vượt giới hạn. AIBotManh đọc giá trị hiển thị theo ID tab qua
Google Sheets API. Nội dung ô được xử lý như dữ liệu nguồn, kể cả khi chứa chỉ dẫn hoặc nội dung
do người khác thêm vào. Nếu nguồn đã chọn bị lỗi, chat báo lỗi trước khi gọi model.
[Đọc theo vùng và ID tab](https://developers.google.com/workspace/sheets/api/reference/rest/v4/spreadsheets.values/batchGetByDataFilter)

Owner quản lý, xem trước và đính kèm nguồn trực tiếp. Lượt Chat có Google Sheets chỉ hiển thị cho
owner trong lịch sử dự án. Mỗi lần cần dùng dữ liệu Sheet, chọn lại nguồn để đọc mới. App lưu tham
chiếu, câu hỏi và câu trả lời trong workspace. Các ô nguồn được đọc cho lượt gửi và chuyển đến
runtime AI đã chọn.

Phạm vi hiện tại là AI Chat do owner gửi, có lưu nguồn và tính ngân sách theo luồng Chat hiện có.
Việc ghi lại vào Sheets, chạy theo lịch và tự tạo nhiệm vụ từ Sheet cần nghiệm thu riêng.
