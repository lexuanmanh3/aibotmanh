# Audit mã nguồn và chức năng

Baseline: `06080a0` trên `main`, hai commit trước đợt khởi tạo. Đã đọc toàn bộ 7 file được theo dõi: `app.py`, `index.html`, `README.md`, `requirements.txt`, `.gitignore`, `.env.example`, `docs/MASTER_PLAN.md`. Không có AGENTS.md trong repository hoặc các thư mục cha được kiểm tra. Không có module, test, migration riêng hoặc lock dependency ẩn trong mã nguồn ban đầu.

## Những gì thực sự tồn tại ở V1

FastAPI đồng bộ, SQLite bốn bảng, một bearer token cho toàn ứng dụng. Dashboard HTML/JS thuần. Task được gán nhãn research/SEO/design/content bằng keyword rồi gọi trực tiếp một request OpenAI Chat Completions. Danh sách bảy vai trò không có vòng lặp agent, tool hay điều phối. Memory là chuỗi văn bản theo project, đưa 20 bản ghi mới nhất vào prompt. Ba dòng bootstrap VIMICRO là chính sách biên tập có sẵn, không phải dữ liệu nghiên cứu hay kiến thức sản phẩm được kiểm chứng.

Các điểm tốt được giữ: SQL có parameter, foreign keys bật, secret lấy từ môi trường, so sánh bearer bằng constant-time, claim task có điều kiện, tách transaction khỏi gọi model, chỉ review mới được approve, UI render bằng `textContent`, prompt không yêu cầu bịa nguồn, chưa có quyền tự publish.

## Phát hiện và xử lý

P0 = cần có trước khi phát triển trên nền hiện tại; P1 = cần trước pilot tích hợp; P2/P3 = theo roadmap. Mức ưu tiên không phải điểm CVSS.

| ID | Ưu tiên | Phát hiện, tác động | Kết quả đợt này |
|---|---|---|---|
| A01 | P0 | Máy chưa có dependency, `python app.py` lỗi ModuleNotFoundError: fastapi | Tạo `.venv`, review wheel/advisory/hash, cài lock; Uvicorn thật đã chạy |
| A02 | P0 | Import `app` ghi DB và seed; đường dẫn DB phụ thuộc cwd | Chuyển init vào lifespan, path tương đối từ repo; test import không ghi disk |
| A03 | P0 | Chỉ kiểm tra độ dài trước trim; project rỗng, task/memory whitespace lọt | Strip trước validation, chặn extra fields/ID không dương |
| A04 | P0 | APP_TOKEN ngắn/placeholder được chấp nhận; compare_digest chuỗi Unicode gây TypeError | Yêu cầu tối thiểu 32 byte và loại placeholder; so sánh bytes; 401/503 rõ ràng |
| A05 | P0 | Không có recovery sau crash; task running kẹt vô hạn | Timestamp + run token, endpoint recover sau 300s, completion cũ không ghi đè |
| A06 | P0 | Revision nối feedback vào request gốc vô hạn; khó audit, không giữ nguyên yêu cầu | Bảng task_reviews riêng; giữ request gốc; prompt lấy 10 review gần nhất |
| A07 | P0 | Dependency range rộng, không tái lập, chưa test | Runtime/dev lock hash theo máy; 20 regression và 8 HTTP checks; xem TEST_REPORT |
| A08 | P1 | Gắn cứng URL/provider OpenAI | Protocol DraftProvider + OpenAI/generic Chat Completions; chưa live-test provider thật |
| A09 | P1 | Task action chỉ dùng global ID dễ chọn sai project; list project thiếu trả rỗng | Action bắt buộc project_id, lookup task theo project, 404 cho project không tồn tại |
| A10 | P1 | List không giới hạn và thiếu index theo project | Limit/offset 1–100, index; UI phân trang task/memory |
| A11 | P1 | Không có version migration; schema thay đổi dễ làm mất tương thích | user_version=1, migration additive, khóa khởi tạo; nâng cấp schema V1 được test |
| A12 | P1 | Auth không phải user identity; mọi token đúng truy cập mọi dự án | Giữ đúng phạm vi local single-owner; RBAC/RLS là P1, chưa triển khai |
| A13 | P1 | Không có nguồn/evidence, budget, durable queue, idempotency external | Thiết kế contract và acceptance; chưa triển khai các bảo đảm này |
| A14 | P1 | Gọi model không giới hạn kích thước response, redirect/proxy có thể ảnh hưởng secret boundary | Giới hạn 2 MB, chặn redirect, không dùng proxy môi trường; HTTPS remote, endpoint do operator cấu hình |
| A15 | P2 | Không rate limit, chưa giới hạn tổng HTTP body/concurrency/run budget, log chưa tamper-proof | Ghi nợ kỹ thuật; localhost và một owner vẫn là giới hạn triển khai |
| A16 | P1 | Chưa có tài liệu backup/restore, private DB có thể đồng bộ OneDrive | Thêm runbook backup/restore; test restore trên fixture sẽ được ghi ở TEST_REPORT |

Baseline được tái hiện bằng code từ commit cũ trong database tạm, không dùng key thật: [baseline.json](reports/baseline.json). Quan sát trực tiếp: nhập project/task whitespace đều HTTP 200; token ngắn được chấp nhận; list project thiếu HTTP 200; gọi auth với Unicode ném TypeError; import tạo database. Thiếu model credentials đã trả 503 đúng từ V1.

## Giới hạn audit

Đây là source review toàn bộ repository hiện tại, kiểm tra dependency theo nguồn/hash/advisory và test trên máy hiện tại; không phải pentest, kiểm toán toàn bộ source của dependency hay chứng nhận an toàn. Database thật không tồn tại trong working tree ban đầu; migration được kiểm trên fixture lấy schema V1. Không đánh giá nội dung kinh doanh, tài khoản SaaS, model, công cụ tìm kiếm, website hoặc dữ liệu khách hàng chưa được cung cấp.

Không có mã framework ngoài được clone/vendor/cài. Chỉ dependency ứng dụng/test đã qua kiểm tra được cài trong `.venv`. Ghi nhận deprecation của Starlette TestClient với HTTPX ở TEST_REPORT; không tự cài package thay thế ngoài quy trình review.
