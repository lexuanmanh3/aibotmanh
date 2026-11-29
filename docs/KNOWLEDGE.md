# R02 — Knowledge có nguồn, version và verification

Runtime SQLite schema v5 đã có ingestion văn bản, snapshot hash/version, owner confirmation/reject, expiry, rollback, purge và FTS5 retrieval theo project. Đây là workflow local chạy thật, không tự crawl nguồn hoặc tự xác nhận kiến thức nông nghiệp đúng.

## API và quyền

- GET/POST `/api/knowledge?project_id=...`: metadata list / tạo candidate với title, kind(policy/preference/fact/reference), content ≤200000 ký tự, source_label, optional source_url/expires_at.
- GET `/api/knowledge/search?project_id=...&q=...`: chỉ confirmed, còn hạn, current version; trả excerpt tối đa 2500 ký tự cùng offset trong source, SHA256, source/provenance. SQL FTS query được tạo từ quoted terms, không thực thi query syntax người dùng tùy ý.
- GET `/api/knowledge/{id}` và `/versions` có project authorization, kiểm knowledge.read. POST `/versions` tạo version bất biến và đưa item về candidate; version cũ không tiếp tục vào context khi bản sửa đang chờ kiểm chứng.
- Owner POST `/review` với version_id đúng hiện hành, decision confirm/reject và attestation; editor chỉ đề xuất, reader không ghi. Không cho tự nâng quyền qua content hoặc request body.
- Owner POST `/rollback` với historical version_id cùng item/project và attestation; lịch sử version giữ nguyên, current pointer được ghi nhận event.
- Owner DELETE `/api/knowledge/{id}` xóa item/source versions/FTS/events của mục đó. Draft đã tạo và backup là dữ liệu phái sinh có retention riêng; không hứa xóa remote/published content hoặc secure-erasure trên disk/backup từ API này.

Tool knowledge.read/knowledge.ingest cũng được enforce ngoài model, bên cạnh credential roles. API metadata/content không xuất project khác. Disabled knowledge.read làm context không lấy nguồn đó; không thay project authorization hoặc tự revoke dữ liệu phái sinh đã được cấp trước đó.

## Ý nghĩa verification

Mọi văn bản/URL nhập là `provided_not_fetched`: nội dung thực sự được cung cấp, URL chưa được server truy cập. Hash kiểm snapshot không bị thay, không chứng minh tính đúng của claim. `confirmed`/`owner_attestation` nghĩa là owner đã nhận trách nhiệm review nội dung/nguồn được đưa vào. Không được diễn giải thành crawler đã đọc URL, chuyên gia độc lập đã xác minh hoặc thông tin sản phẩm đã được cơ quan chứng nhận.

Để tạo source web thật cần R03 fetch policy, retrieved_at, status/content hash và evidence mapping. Claim kỹ thuật vẫn cần tài liệu/chuyên gia phù hợp; hệ thống không tự cấp khoa học/claim approval từ một dòng URL. Chưa có VIMICRO business corpus hoặc quality benchmark.

## Context và bảo mật

Context ưu tiên confirmed Knowledge còn hạn từ project đang làm; giữ version/hash/URL/status/excerpt offsets trong user data, không đưa nguồn lên system role. Tổng source text + manual Memory ≤16000 UTF8 bytes; metadata overhead chưa phải token count chính xác. Manual/legacy Memory vẫn gắn unverified; FTS là keyword retrieval, không embedding hay semantic recall được benchmark.

Credential patterns/giá trị secret cấu hình được chặn khi lưu project/request/Memory/Knowledge hoặc source URL có credentials. Manual Memory cũ có secret nhận diện được bị loại khỏi context. Đây là pattern/config-value gate, không detector đầy đủ mọi secret hoặc chứng minh LLM miễn nhiễm prompt injection. Model không có shell/tools tự cấp; read/tool policy và scope được enforce trong code.

Tests thực: candidate exclusion, owner/stale/role guards, expired/rejected/deleted exclusion, cross-project FTS/version isolation, snapshot tampering, bounded excerpts/restart, credential rejection, prompt injection chỉ nằm user context, browser ingestion→confirmation→retrieval. Model fixture không được dùng để kết luận AI quality hoặc research engine đã hoạt động.
