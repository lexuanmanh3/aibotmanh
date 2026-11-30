# VIMICRO — dự án pilot đầu tiên

Đã có project bootstrap trong SQLite và ba chính sách biên tập từ V1. Người dùng đã xác nhận domain `https://vimicro.vn/`; [public crawl probe](reports/vimicro-public-crawl.json) đã đọc homepage thật, không xác minh claim sản phẩm. **Chưa có danh mục/nhãn/hồ sơ kỹ thuật đã được duyệt, cấu hình GSC/GA4 được xác minh, đối thủ hoặc bộ dữ liệu khách hàng**. Người dùng cho biết có đầy đủ quyền/nguồn, chưa cung cấp property/export/config cụ thể; không diễn giải thành analytics đã kết nối.

## Đầu vào phải có trước pilot nghiệp vụ

| Đầu vào | Nguồn xác nhận cần có | Nếu chưa có |
|---|---|---|
| Domain và tài sản | Owner xác nhận domain, property, kênh chính thức | Chưa crawl/audit website hay lấy KPI của thương hiệu khác |
| Sản phẩm và claim được phép | Nhãn/hồ sơ kỹ thuật bản có version, owner/chuyên gia xác nhận | Không khẳng định công dụng, liều lượng, hiệu quả hoặc chứng nhận |
| Đối tượng/địa bàn/cây trồng | Brief owner và nghiên cứu khách hàng có nguồn | Ghi giả thuyết nghiên cứu, không đóng vai insight đã có |
| Brand/content policy | Tone, từ cần tránh, legal/claim review, kênh | Giữ ba editorial policy hiện có, bổ sung theo xác nhận |
| SEO baseline | GSC/GA4 được cấp read-only hoặc export có date range | Không dùng traffic, volume, ranking, revenue giả |
| Search/research | Provider, ngân sách, nguồn được phép và chính sách crawl | Dừng ở research plan, không ghi báo cáo web đã chạy |
| Data handling | Dữ liệu nào được gửi cloud, retention và người duyệt | Chưa nhập dữ liệu khách hàng riêng vào provider |

## Workflow ưu tiên

**Memory trước:** nhập policy/brand/sản phẩm được xác nhận; gắn source/version/sensitivity; reviewer duyệt. Dữ liệu cũ chưa có provenance không tự coi confirmed fact. Trong MVP người dùng tự nhập ghi nhớ, semantic pipeline theo P1.

**Research:** nhận một câu hỏi cụ thể từ owner, thí dụ một vấn đề kỹ thuật của nhóm cây trồng đã xác nhận. Lập plan và evidence requirement; tìm nguồn chính thức/tài liệu chuyên môn phù hợp; crawl cách ly; lưu snapshot và claim/evidence; tách consensus, contradiction, uncertainty. Ví dụ ở đây là loại công việc, chưa phải báo cáo đã thực hiện.

**SEO:** xác minh property và baseline → inventory URL → technical observations có URL/status/timestamp → intent/cluster với nguồn search/keyword metrics → content gap có evidence → brief. Keyword volume/rank chỉ điền từ provider/export thật cùng quốc gia, thiết bị, thời điểm. Điểm audit tự đặt phải kèm công thức và dữ liệu, không tạo con số để làm đầy dashboard.

**Content:** brief đã duyệt + Memory confirmed + evidence → outline → draft → QA từng claim/brand/citation → human review exact version. Output gồm title, intent, audience, outline, copy, references, claims needing review, suggested internal links đã xác minh URL. Liên kết nội bộ chưa tồn tại là đề xuất cần tạo, không là URL đang hoạt động.

MVP hiện cho phép tạo bản nháp thiếu evidence và đánh dấu thiếu dữ liệu trong prompt; chưa có validator cưỡng chế claim đúng. Vì vậy chưa dùng nó như hệ thống xuất bản nội dung kỹ thuật tự động. Claim về bệnh cây/sản phẩm cần chuyên gia nghiệp vụ kiểm tra trước sử dụng thực tế.

## Cổng pilot và đo kết quả

Pilot đề xuất, chỉ chạy sau khi có đầu vào: một câu hỏi research thật, một nhóm chủ đề SEO, một content brief và một bản nháp được owner review, toàn bộ có provenance. Không đặt hạn chót kinh doanh hoặc ngân sách tiền khi owner chưa cung cấp.

| Artifact | Điều kiện nghiệm thu |
|---|---|
| Research bundle | Mọi claim được trình bày là fact có evidence thực đã đọc; tất cả gap/mâu thuẫn được nêu; có retrieved_at và snapshot/hash |
| SEO baseline | Property/date range/dimension/source đầy đủ; mọi số liệu truy ngược được; thiếu quyền thì trạng thái blocked |
| Content brief | Có intent/audience/evidence/input version, angle khác biệt có cơ sở và danh sách claim cần xác minh |
| Draft | Không bịa công dụng/nguồn/số liệu; không claim chưa được owner/chuyên gia duyệt; chứa citation mapping; approval gắn version |
| Memory | Project scope, provenance/version/status/expiry; retrieve không lẫn project khác hoặc dữ liệu revoked |
| Báo cáo outcome | Số liệu thật từ nguồn đã kết nối; có baseline/thời gian quan sát; không hứa thứ hạng và không suy diễn nhân quả |

Mọi dữ liệu fixture trong test chỉ nằm database tạm. Không seed từ khóa, thứ hạng, traffic, sản phẩm hay bài viết mẫu vào database người dùng rồi báo hoàn thành pilot.
