# Luồng Agent tích hợp

## Tạo và duyệt nhiệm vụ

Chọn dự án trong dashboard, nhập yêu cầu ở **Tổng quan** rồi chọn **Lập kế hoạch Agent & xếp hàng**. Manager chọn vai trò theo yêu cầu và hỏi lại khi thiếu thông tin xác định dự án hoặc đầu ra. API tương ứng là `POST /api/manager/workflows`, nhận `request`, `project_id` tùy chọn và header `Idempotency-Key`. Editor có thể tạo kế hoạch trong dự án được cấp. Reader chỉ xem. API nhiệm vụ đơn và nút **Tạo & chạy ngay** tiếp tục hỗ trợ luồng hiện có.

Manager lưu kế hoạch, nhiệm vụ và một job trong cùng transaction. Worker chạy DAG có giới hạn,
chỉ mở bước con sau khi cha thành công. Các bước độc lập được chạy song song và lưu checkpoint
riêng. API nhận `max_concurrency` 1–4, mặc định 2; tổng trong một dự án tối đa 4 bước.
Budget, tool policy, lease và mã lần chạy dùng hàng đợi hiện có. Phản hồi Content được lưu trước
QA để restart không gọi lại model. Kết quả dispatch mơ hồ phải được đối soát. Chi tiết nhiệm vụ
hiển thị trạng thái thực thi, kết quả và lý do bị chặn. [Hợp đồng O05](O05_ORCHESTRATION.md).

| Agent | Đầu ra hiện có |
|---|---|
| Manager | Kế hoạch theo quy tắc, bắt buộc xác định phạm vi. Yêu cầu đăng bài xuất hiện trong phần bị chặn. |
| Research | Trích đoạn liên quan từ báo cáo crawl của chính dự án, kèm URL, thời điểm và SHA-256. Thiếu nguồn phù hợp thì báo bị chặn. |
| SEO | Metadata trang đã crawl và các trường cần kiểm tra. GSC, GA4 và SERP báo thiếu nguồn. |
| Content | Bản nháp có cấu trúc qua kết nối AI của dự án, dùng Memory và Knowledge ở đúng phạm vi. Claim cần trích nguyên văn từ phiên bản Knowledge đã xác nhận. |
| Design | Brief và lý do thiếu image adapter. |
| QA | Kiểm quy tắc biên tập và nguồn còn hiệu lực trên bản nháp có SHA-256. Yêu cầu sửa khi kiểm tra thất bại. Owner đối chiếu ngữ nghĩa và ghi xác nhận khi bản nháp có claim. |
| Learning | Đề xuất quy tắc biên tập từ phản hồi, kết quả ca đánh giá và quyết định có xác nhận của owner. Đề xuất được lưu riêng, chưa đưa vào Memory xác minh. |

QA chạy độc lập bằng `qa_artifact_id` trong yêu cầu Manager. Learning qua API cần owner cung cấp đối tượng `learning` với `task_id`, `artifact_id`, `feedback_id`, `rule` (`include_phrase` hoặc `exclude_phrase`), `phrase` và các `examples` (`id`, `applies`, `baseline`, `candidate`). Cần ít nhất một ca thuộc phạm vi và một ca ngoài phạm vi. Nếu tham chiếu mất hiệu lực giữa chừng, worker ghi rõ bước bị chặn. Owner duyệt đề xuất đã đạt kiểm tra bằng xác nhận gắn với hash của đề xuất và đánh giá.

Owner chọn **Yêu cầu sửa** hoặc **Duyệt đúng phiên bản** ở chi tiết nhiệm vụ. Worker chạy lại Content và QA khi xếp hàng bản sửa. Khi duyệt, backend kiểm lại artifact và nguồn Knowledge còn hiệu lực. Quyền của luồng chỉ gồm chấp nhận phiên bản trong workspace. QA xác minh trích dẫn và các quy tắc đã mã hóa. Owner vẫn phải kiểm tra tính đúng của nội dung. Memory thủ công giữ nhãn chưa xác minh và crawl giữ provenance riêng trước khi owner xác nhận qua Knowledge.

Content, Chat và task văn bản đơn dùng [cấu hình AI theo dự án](AI_CONNECTIONS.md). Khi owner bật
[OpenClaw Gateway](OPENCLAW_INTEGRATION.md), các bước gọi model chạy qua Gateway và giữ sổ ngân
sách và lease của AIBotManh. Các Agent theo quy tắc chạy local trong phạm vi dữ liệu của dự án.

## Skills SEO

Chọn dự án rồi mở **Skills → Chạy kiểm tra SEO**. Owner đưa lượt kiểm vào hàng đợi hiện có.
Kết quả lưu trong **Nhiệm vụ**, kèm URL, thời điểm, ID lượt crawl, SHA-256 của nội dung, quan sát,
mức ưu tiên và đề xuất. Khi chưa có trang HTML đã lưu, báo cáo hướng người dùng tới **Research / SEO**.

`seo-audit` phiên bản 1.0.0 đọc tối đa 25 URL HTML đã crawl ở lịch sử gần đây của dự án. Phép kiểm
dùng metadata đã trích xuất để phát hiện title, H1, meta description trống và title trùng trong mẫu.
Trường chưa lưu trong báo cáo cũ được ghi là chưa quan sát. Kết quả dựa trên lần tải HTML đã lưu.
Phạm vi chưa gồm HTML sau khi chạy JavaScript, canonical, lập chỉ mục hoặc số liệu tìm kiếm.

Triển khai nội bộ tham khảo [Marketing Skills seo-audit 2.2.13](https://github.com/coreyhaines31/marketingskills/blob/b985a4d730746020a35e0cc5b40b41ce09b296d4/skills/seo-audit/SKILL.md)
theo [MIT](https://github.com/coreyhaines31/marketingskills/blob/b985a4d730746020a35e0cc5b40b41ce09b296d4/LICENSE).
Đã đối chiếu tài liệu Google về [title](https://developers.google.com/search/docs/appearance/title-link)
và [meta description](https://developers.google.com/search/docs/appearance/snippet).
Trang advisory công khai của nguồn chưa liệt kê advisory vào ngày rà soát. Lượt kiểm dùng mã Python
trong ứng dụng và chỉ đọc dữ liệu dự án đã lưu. [GitHub Security](https://github.com/coreyhaines31/marketingskills/security/advisories)

API `GET /api/settings` trả danh mục theo dự án đã xác thực. Khi tạo workflow SEO độc lập, owner
gửi `seo_audit_sha256` từ danh mục cùng `Idempotency-Key`. Workflow giữ SHA-256 của manifest trong
options và đối chiếu khi worker chạy. Đổi hành vi thực thi cần tăng version manifest. Replay đúng
yêu cầu cũ vẫn trả lại nhiệm vụ ban đầu. Tạo mới bằng SHA cũ bị từ chối. Xếp lại nhiệm vụ Skill
cần quyền owner. Quyền kiểm tra chỉ đọc và quy trình duyệt báo cáo nội bộ dùng hàng đợi hiện có.

`site-architecture`, `schema`, `content-strategy` và `analytics` có nguồn ghim trong danh mục
ứng viên. Giao diện ghi điều kiện còn thiếu cho từng mục.

Source repository lưu đủ năm thư mục nguồn, tài liệu `references`, ca đánh giá `evals` và
giấy phép MIT ở [third_party/marketingskills](../third_party/marketingskills/README.md).
Runtime kiểm SEO dùng mã nội bộ như mô tả ở trên.

## Local Bridge

Bridge đọc từ repository chính thức bằng GitHub REST API `2026-03-10`. Đặt `AIBOTMANH_BRIDGE_GITHUB_TOKEN` trong môi trường server với fine-grained token giới hạn repository và quyền **Issues: Read**. Đặt `AIBOTMANH_BRIDGE_AUTHOR_ID` bằng ID số của tài khoản owner GitHub được phép tạo yêu cầu. Kết nối này dùng credential riêng. [GitHub REST — List repository issues](https://docs.github.com/en/rest/issues/issues?apiVersion=2026-03-10#list-repository-issues).

Trong Issue mở của owner, gắn nhãn `aibotmanh-ready` và ghi dòng đầu theo mẫu dưới đây. Thay `1` bằng ID dự án đích. Nội dung sau dòng đầu là yêu cầu nghiệp vụ.

```text
/aibotmanh project=1
Nghiên cứu logistics từ nguồn đã lưu và viết nội dung.
```

Trong **Local Bridge**, owner bật nhận Issue rồi chọn **Kiểm tra Issue**. Bridge chỉ đọc các Issue mở đúng nhãn, ID tác giả và dự án. Issue hợp lệ được nhập một lần theo số Issue, dưới dạng nhiệm vụ `pending`. Mở nhiệm vụ để xem và đưa vào hàng đợi bằng quyền workspace hiện có. Lịch sử Bridge chứa liên kết Issue, trạng thái nhiệm vụ và ID phiên bản kết quả khi có. **Tạm dừng** và **Dừng** chặn poll mới và loại kết quả của poll đang chạy. Các nhiệm vụ đã nhập có điều khiển hủy riêng. API tương ứng là `GET/PUT /api/local-bridge` và `POST /api/local-bridge/poll`, cùng query `project_id` và owner bearer token.

Bridge nhận theo nút bấm hoặc gọi API có xác thực. Credential, phân quyền PAT và nhận Issue thật vẫn cần nghiệm thu live. Các kiểm thử sử dụng fixture GitHub, không gọi CLI, shell, coding workflow hoặc ghi vào GitHub Issues.

## Bằng chứng và phần còn thiếu

Kiểm thử trên macOS ARM64/Python 3.14 dùng SQLite tạm, HTTP loopback và Chrome cài sẵn. Nội dung
model, báo cáo crawl, OAuth và API GitHub trong regression là fixture. Bộ kiểm thử bao gồm migration
v10/v11 → v12, backup/restore, phân quyền, nguồn liên dự án, QA revision, budget, hủy và chống trùng.
Xem [báo cáo kiểm thử](TEST_REPORT.md).

Tìm kiếm tự động, tích hợp analytics, tạo ảnh, xuất bản, scheduler và quy trình áp dụng đề xuất Learning vẫn còn mở. Workflow và Bridge chưa được vận hành với credential thật trong đợt kiểm này.
