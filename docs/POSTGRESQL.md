# PostgreSQL cho AIBotManh trên VPS

AIBotManh chọn PostgreSQL khi có `AIBOTMANH_DATABASE_URL`. API và worker phải dùng cùng URL.
Launcher `start-test.command` trên Mac tiếp tục dùng workspace SQLite riêng.

## Chuẩn bị database

1. Chuẩn bị PostgreSQL 18 trên mạng nội bộ của VPS hoặc từ dịch vụ database riêng. Tạo database
   trống cùng một tài khoản ứng dụng làm owner của database, không cần quyền superuser. Với kết nối
   qua mạng, dùng TLS xác thực máy chủ và chứng thư của nhà cung cấp.
2. Cài driver vào môi trường Python 3.14 bằng lệnh bên dưới. Image ứng dụng từ Dockerfile của repo
   đã dùng cùng lock. Base image Docker vẫn phải được duyệt theo digest.

```sh
python -m pip --require-hashes --only-binary=:all: -r requirements-postgres.lock.txt
```

3. Cấp URL database qua môi trường hoặc secret store. Ví dụ định dạng
   `postgresql://<user>:<password>@<db-host>:5432/<database>?sslmode=verify-full`.
   API tự tạo schema trên database trống lúc khởi động. Chỉ dùng database dành riêng cho
   AIBotManh. Xem `GET /ready` sau khi khởi động.
   Từ schema v14, API nâng lên v15 bằng cách thêm hai bảng Google Sheets trong một giao dịch.

## Chuyển từ SQLite

1. Dừng API, worker và tiến trình ghi vào workspace SQLite. Giải quyết lượt đang chạy trước khi
   chuyển. Giữ một bản sao nhất quán của file SQLite tại nơi lưu trữ riêng.
2. Cấp URL của **database PostgreSQL trống** qua `AIBOTMANH_POSTGRES_IMPORT_URL` cho riêng tiến trình
   nhập. Chạy lệnh bên dưới trước khi khởi động API mới. Lệnh tạo snapshot SQLite, nâng schema cũ
   trên snapshot khi cần, nhập trong một transaction và kiểm từng dòng. Đợt nhập giữ ID, thứ tự
   Job và xây lại chỉ mục Knowledge.
   Nếu nhập lỗi, transaction PostgreSQL rollback và có thể chạy lại.

```sh
python scripts/migrate_to_postgres.py --source /duong-dan-rieng/workspace.db
```

3. Cấp `AIBOTMANH_DATABASE_URL` cho API và worker. Nếu chuyển bản mã khóa từ Mac, cấp đúng
   `AIBOTMANH_PROVIDER_VAULT_KEY` và khóa OAuth tương ứng qua secret store. Các bản dump chỉ
   chứa bản mã của những credential đã lưu. Dùng cùng owner token nếu muốn tiếp tục dùng danh tính
   owner hiện tại. Kiểm số dự án, tìm Knowledge, API Chat và trạng thái hàng đợi trước khi mở lại
   worker. Kiểm lại các kết nối OAuth nếu môi trường hoặc origin đã đổi.
4. Giữ bản SQLite cũ để quay lại trong thời gian nghiệm thu. Nếu PostgreSQL đã nhận dữ liệu mới,
   đối chiếu và sao lưu các thay đổi đó trước khi quay về SQLite.

## Sao lưu, khôi phục và quyền truy cập

- Dùng `pg_dump --format=custom` và `pg_restore` vào database riêng để kiểm khôi phục. Cấp kết nối
  và mật khẩu bằng cấu hình libpq hoặc kho bí mật. Giữ bản sao ở ngoài VPS. Giữ các khóa mã hóa
  tương ứng riêng với bản dump.
- Runtime giữ khóa giao dịch PostgreSQL cho các lượt ghi ngắn để giữ cơ chế claim, ngân sách và xác
  nhận trước dispatch. Có thể chạy nhiều worker, còn các lượt ghi AIBotManh tuần tự hóa theo
  database. Model hoặc dịch vụ bên ngoài được gọi sau khi kết thúc transaction ghi.
- Phân quyền theo dự án được kiểm tra ở API. Vận hành với một role ứng dụng dành riêng. PostgreSQL
  RLS, triển khai Docker/VPS thật, và tích hợp Zalo có tiêu chí nghiệm thu riêng.

## Phiên bản và kiểm thử

- Psycopg và Psycopg Binary **3.3.9**, giấy phép LGPL-3.0-only, wheel CPython 3.14 khóa SHA-256
  cho Linux x64/ARM64, Mac ARM64 và Windows x64. Windows cần tzdata 2026.2. OSV không trả
  advisory áp dụng cho các gói này tại thời điểm review.
  [Psycopg](https://www.psycopg.org/install/) · [Wheel Psycopg Binary](https://pypi.org/project/psycopg-binary/3.3.9/)
- PostgreSQL **18.7**, giấy phép PostgreSQL. Mã nguồn dùng để kiểm Mac có SHA-256
  `441dfae4280cae3e0425e5f876f80559fb0731c140f1aae22b3e5a54d0411bfd`.
  [Mã nguồn và checksum chính thức](https://www.postgresql.org/ftp/source/v18.7/) · [Cơ chế khóa](https://www.postgresql.org/docs/18/explicit-locking.html#ADVISORY-LOCKS)
- Đặt `AIBOTMANH_POSTGRES_TEST_URL` trỏ vào database fixture mới cho mỗi bộ kiểm. Chạy
  `python -m unittest discover -s tests -p test_postgres.py` hoặc
  `python scripts/smoke_http.py --postgres`. Kiểm thử dùng dữ liệu tạm và phản hồi model fixture.
  [Kết quả kiểm thử](TEST_REPORT.md)
