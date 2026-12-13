# Rà soát độc lập trong phát triển

## O05 — DAG và recovery (2026-12-13)

Reviewer chỉ đọc đã rà project/role, fencing, budget, claim và migration; chạy 14 ca O05,
12 integration, 18 OpenClaw và 11 queue ở các checkpoint tương ứng. Đã tái hiện và kiểm lại
hai lỗi được sửa: khóa chống trùng v16 và Content phải chờ slot đầy. Fixture riêng xác minh
OpenClaw crash sau Content checkpoint rồi resume QA, Gateway dispatch đúng một lần.

Ca subprocess thật của bộ O05 phát hiện thread có thể chạy trước commit claim; đã đưa submit
ra sau transaction và reviewer chạy lại 14/14 đạt. API chỉ lộ enum/kết quả an toàn; checkpoint
gắn project/task/job/hash, kiểm lease và token trước ghi. Không thêm quyền công cụ, xuất bản,
merge/deploy hoặc thay đổi quy trình phê duyệt. PostgreSQL thật còn cần DB fixture riêng.

## Issue #7 — Hợp đồng Tool Registry

Reviewer kiểm owner, cách ly dự án, quyền đọc Knowledge, agent trong registry và kiểm dữ liệu vào.
Biên nhận chỉ có metadata và số lượng. UI hiển thị schema bằng `textContent`. Chạy 23 fixture
tập trung, kiểm cú pháp JavaScript và whitespace. Không có thay đổi quyền thực thi công cụ.

## Issue #7 — Nguồn báo cáo theo phiên API

Reviewer kiểm filter project và giá trị phiên chính xác trước `LIMIT`, hai API chung SQLite,
biên nhận phiên ẩn khỏi API và lỗi lượt kiểm bị ngắt. Lịch sử cũ vẫn đọc được. Báo cáo lệch
phiên không làm thay đổi cấu hình dự án hay quyền của Development Controller.

## Issue #7 — Monitor giờ và giới hạn dữ liệu

Reviewer kiểm claim nguyên tử khi tranh chấp, thiếu phản hồi, API loopback và xác minh workflow
push main. Snapshot chỉ giữ project, thời điểm, SHA, CI run và enum. Luồng không chạy test nặng,
không gọi tool MCP/OpenClaw, không đọc nội dung nghiệp vụ và không thay đổi trạng thái duyệt job.

## Issue #7 — Biên nhận Telegram và kiểm CI

Reviewer kiểm bảng báo cáo riêng, khóa nhiệm vụ/SHA/kết quả, chat riêng đã ghép và bằng chứng CI
push `main` đúng workflow. Hộp báo cáo không chứa prompt, ID owner hoặc ID tin nhắn. Retry chỉ khi
Telegram trả từ chối rõ kèm thời gian chờ hợp lệ. Lỗi mạng và tiến trình ngắt sau claim giữ `unknown`.
Luồng này giữ nguyên phê duyệt và quyền điều khiển coding. 33 fixture đạt trong phạm vi rà soát.

## Issue #7 — Kho khóa runtime và MCP Google Sheets

Giữ nguyên khóa hiện có và kiểm owner, kiểu file và quyền POSIX khi mở. MCP dùng bearer
riêng theo project, kiểm loopback, Host và Origin, ghim một nguồn, từ chối tham số đổi đích và
kiểm lại quyền sau khi đọc. Kết quả xem trước giới hạn 14 KB. Reviewer đã tái hiện lỗi giao
dịch SQLite lồng nhau trong bản nháp và kiểm bản sửa. Chưa thấy P0/P1 trong phạm vi này.

## T02 — MCP Streamable HTTP

Reviewer độc lập kiểm lifecycle, timeout, quyền, giới hạn parser và lọc dữ liệu có chứa mã phiên.
Gateway loopback phải được khai báo trong môi trường tiến trình và gắn riêng với project. Request
không nhận URL, tên tool hay tham số từ browser. `tools/call` chỉ chạy khi đúng schema đã ghim,
danh mục đủ trong trang đầu và server khai báo chỉ đọc. Xử lý phản hồi SSE mở đầu rỗng đã được
sửa và chạy fixture. Chưa phát hiện P0/P1 trong lát cắt này. [Cấu hình và giới hạn](DATA_API.md#mcp-streamable-http-theo-dự-án)

## T01 — Tool Registry nội bộ

Reviewer kiểm endpoint owner, project scope, permission hiện có, allowlist agent và biên nhận.
Không phát hiện P0/P1 trong phạm vi tính năng này. Đã sửa nguy cơ kết quả cũ hiển thị khi đổi
dự án hoặc quyền đổi trong lúc gọi API. Truy vấn, trích đoạn và ID tài liệu không đi vào lịch sử
kiểm thử. Nhánh chạy thử dùng đúng một adapter nội bộ với input đã kiểm và giới hạn năm kết quả.

## O03 — Danh mục OpenClaw

Reviewer độc lập đối chiếu source v2026.12.2, scope, ràng buộc agent và projection. Trong phạm vi
metadata chưa phát hiện P0/P1. Fixture xác minh cross-project, token giả, ID phản hồi không khớp,
đường dẫn Windows/POSIX và xử lý thiếu trường trạng thái. Gateway chỉ chạy qua địa chỉ loopback
đã cấu hình. Khi vận hành thật, Gateway chuyên dụng cần tắt remote Skills và giữ các workspace riêng.
Đường dẫn RPC trả về chỉ hỗ trợ kiểm cấu trúc, chưa chứng minh symlink vật lý. [Tích hợp](OPENCLAW_INTEGRATION.md)

Coding C01: reviewer `coding_security_reviewer` chỉ đọc, tái hiện ba P2 bằng fixture không credential: snapshot bỏ lọt `.env` trong thư mục con; test sửa source trước HTTP/browser nhưng fingerprint vẫn cũ; PAT bị dùng nhầm làm provider key. Đã sửa basename casefold/allow example, manifest source sau mỗi lệnh validation và guard credential hai chiều. Reviewer kiểm lại 17 coding/provider tests qua, không còn P1/P2 phát hiện trong phạm vi; kiểm thủ công skill không chứng minh model luôn tuân thủ. Giới hạn/live gates tại [CODING_AGENT](CODING_AGENT.md). Windows validation VM không được quảng bá thành sandbox mạng tuyệt đối.

Người dùng yêu cầu một agent riêng kiểm tra bảo mật, xử lý lỗi và luồng hoạt động, đồng thời có bộ kiểm tra trong sản phẩm. Agent Codex `system_auditor` rà soát source và tái hiện lỗi trên DB/credential fixture, không sửa file chung, không gọi model thật hoặc cài công cụ. Bộ kiểm tra trong sản phẩm được triển khai riêng; không coi hai cơ chế là cùng một chức năng.

## Phát hiện đã sửa

| ID | Mức | Bằng chứng trước sửa | Kiểm soát và kiểm thử |
|---|---|---|---|
| SEC-01 | P1 | Feedback chứa configured credential được lưu rồi đưa vào prompt | Chặn feedback/destination; quét toàn bộ payload gồm history/legacy trước dispatch, rollback claim/budget khi chặn; output nhạy cảm không lưu |
| SEC-02 | P2 | project/task ID `2**80` gây SQLite overflow/HTTP 500 | ID/query/path/dependency/offset nằm trong signed64, trả 422 trước SQL |
| SEC-03 | P2 | Thu hồi approval nhưng child vẫn claim vì parent.status=approved | Kiểm exact current approval/hash/action/workspace/expiry/policy ở claim và dispatch; trạng thái legacy không thay approval |
| SEC-04 | P2 | Giá trị `1e309` bị schema từ chối nhưng error handler serialize infinity thành HTTP 500 | Chặn nonfinite và trả 422 chung, không phản chiếu input/secret/ctx |
| SEC-05 | P1 | Owner token bị nhập vào model identifier rồi trả qua settings/usage | Chặn metadata/decoded endpoint chứa credential trước reservation; owner token không là provider key; redact legacy ledger metadata và kiểm mapping không đổi process environment |

Các test mới ở `test_workspace.py` và `test_queue.py` tái hiện secret trong review/legacy prompt/output, ID overflow, nonfinite JSON, approval bị thu hồi/hết hạn và thu hồi sau claim. Agent reviewer phát hiện thêm đường bypass dependency qua synchronous `/run`; đã đặt cùng gate trong transaction trước reservation cho cả sync/worker và kiểm không có provider dispatch/reservation khi từ chối. Reviewer kiểm lại 5 test liên quan và không thấy blocker còn mở trong bản sửa. Tổng 64 regression/18 HTTP qua. Fixture là dữ liệu kiểm thử, không phải bằng chứng nghiên cứu VIMICRO.

## Giới hạn

Checkpoint R03 bổ sung: reviewer tái hiện và xác minh đã sửa special IPv6 reserved/site-local, encoded configured-secret URL, malformed meta, thiếu Content-Length bytes, spacing qua DNS/redirect, completion UPDATE rollback trước 409 và robots wildcard/encoded `$` anchor. 11 Research tests được reviewer chạy độc lập qua; live VIMICRO probe do agent chính chạy riêng. Không có blocker P1/P2 được tìm thấy trong phạm vi bounded public crawl. Xem [PUBLIC_RESEARCH](PUBLIC_RESEARCH.md) cho policy bảo thủ/giới hạn, không diễn giải thành full pentest/RFC compliance.

Quét pattern không chứng minh phát hiện mọi secret. Approval check trước dispatch không đảo ngược tác vụ đã gọi ra ngoài. Không có publisher hiện tại. Rà soát này không thay pentest, sandbox hệ điều hành, kiểm thử tải hoặc security audit toàn bộ dependency. Bộ kiểm tra runtime không được tự cấp quyền, chạy shell, cài code hay tự sửa production.
