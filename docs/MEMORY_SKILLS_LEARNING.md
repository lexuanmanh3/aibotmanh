# Memory, Skills và Continuous Learning

**Hiện tại:** Memory là bảng văn bản được owner nhập thủ công, scope theo project và prompt lấy 20 mục mới nhất; chưa có semantic retrieval, xác minh fact, provenance bắt buộc, cập nhật/xóa Memory hoặc học tự động. Các phần tiếp theo là thiết kế đích P1–P3.

## Memory có ranh giới và vòng đời

| Loại | Nội dung | Quy tắc sử dụng |
|---|---|---|
| Working | Ngữ cảnh node/run đang chạy | TTL theo run, không mặc nhiên thành fact |
| Episodic | Quyết định, outcome, review đã quan sát | Có task/run/artifact refs, không lưu chain-of-thought |
| Semantic | Kiến thức/claim đã xác minh | Có evidence/attestation, thời hạn và reviewer |
| Procedural | Skill/workflow version đã duyệt | Chỉ execute thông qua registry/policy |
| Policy / Preference | Brand voice, quy tắc người dùng | Có owner/nguồn xác nhận; không thay system security policy |

Scope mặc định là project. Personal memory dùng kho riêng, chỉ chia sẻ mục được owner cho phép; không global vector search rồi lọc bằng prompt. Memory fact không dùng chung giữa các project theo tên gần giống. Cache key gồm project, principal/capabilities, memory/index version và query hash; vô hiệu cache khi revoke/delete.

Record tối thiểu: ID/project, kind, content/version/hash, source refs, created/reviewed_by, observed/retrieved_at, valid_from/expires_at, confidence rubric, status, supersedes_id, sensitivity, retention. Confidence là đánh giá có tiêu chí, không phải xác suất do LLM bịa ra. Chấp nhận attestation có danh tính cho brand preference; claim kỹ thuật cần tài liệu/nguồn phù hợp.

Luồng: `candidate → pending_verification → confirmed | rejected → superseded | expired | deleted`. Mỗi thay đổi tạo version; xóa tạo tombstone và xóa vector/cache/artifact theo retention. Dữ liệu legacy chuyển `legacy_unverified`, ngoại trừ editorial policy xác nhận nguồn từ repository. Feedback và outcome không tự nhảy vào confirmed.

## Ingestion và retrieval

1. Xác thực quyền sử dụng dữ liệu, scope/sensitivity và chống secrets trước nhập.
2. Tạo source snapshot có timestamp/hash; dedup theo project + canonical source + content hash; giữ version khi nguồn thay đổi.
3. Chunk có offset và language; không bỏ mất phủ định, liều lượng hoặc điều kiện áp dụng khi trích nông nghiệp.
4. Tạo memory candidate/claim liên kết evidence; policy engine + reviewer xác minh. Chưa confirmed vẫn có thể hiển thị để review nhưng không được dùng như fact.
5. Lưu embedding bằng adapter riêng, gắn model/dimension/version. DB hoặc filesystem raw evidence ở vùng private; Git chỉ lưu policy đã duyệt không riêng tư.
6. Retrieval kiểm project/identity/status/validity trước sử dụng; kết hợp full-text + vector, dedup, rerank, giới hạn token. Citation trở về chunk gốc; mâu thuẫn phải lộ ra cho reviewer.

Với corpus nhỏ dùng exact search làm chuẩn. HNSW chỉ sau đo recall@k so với exact trên từng project và filter. Test corpus chứa project sát nghĩa, bản expired/deleted/unconfirmed, thông tin sai có chủ đích và câu hỏi tiếng Việt có dấu. Chưa có corpus VIMICRO thật, vì vậy chưa công bố điểm chất lượng retrieval.

Chính sách freshness theo nguồn: định nghĩa TTL và reviewer cho từng loại, không gán một TTL chung cho sản phẩm/SEO/khoa học. Tới hạn thì đánh dấu expired hoặc cần revalidate; không dùng facts cũ như thông tin hiện tại. Retention ban đầu được cấu hình trước nhập dữ liệu thật; backup có lịch purge và khả năng restore có tái áp dụng tombstone.

## Skills versioned, không tự cài

Skill là manifest + hướng dẫn + tool contract + tài nguyên cần thiết, tùy trường hợp có code đã review. Manifest bắt buộc:

| Trường | Ý nghĩa |
|---|---|
| skill_id / version / content_hash | Identity bất biến, không chỉ theo tên thư mục |
| owner / provenance / license | Ai chịu trách nhiệm, nguồn code và notices |
| input_schema / output_schema | Contract máy kiểm tra được |
| capabilities / tool_allowlist | Tool nào, project nào, read/write scope nào |
| network / filesystem | Allowed domains, root paths, credential refs |
| limits | Deadline, tokens, pages, concurrency, budget |
| model_requirements | Capability cần, không phụ thuộc duy nhất tên model |
| eval_suite / eval_results | Phiên bản dataset, kết quả và lỗi chưa xử lý |
| approval / rollback_version | Ai duyệt, ngày và version khôi phục |

Lifecycle: proposed → reviewed source/security/license → sandbox test → eval → approved → active → deprecated/revoked. Backend chỉ cấp tool theo capability đã bind project, không theo yêu cầu từ skill text. Update đổi hash thì mất quyền active cho đến khi duyệt version mới. Skill không tự sửa policy, lấy secret từ environment tùy ý hoặc gọi shell/network ngoài contract.

Skill ban đầu dự kiến: source assessment, agricultural claim check, SEO brief, content drafting, brand QA, evidence QA, memory extraction candidate. Các skill này **chưa có implementation hoặc đánh giá chất lượng**; không tạo template rỗng rồi đánh dấu module hoàn thành.

## Autonomous Research

Job nhận câu hỏi, phạm vi, nguồn được phép, deadline và budget. Planner tạo subquestions/DAG; validator giới hạn breadth/depth. Search adapter chọn URL; URL policy và crawler cách ly fetch; snapshot lưu hash; extractor tạo claim + evidence; reviewer kiểm citation/coverage/contradictions; synthesizer tạo báo cáo có limitations.

Stop khi đạt evidence coverage yêu cầu, hết budget/deadline hoặc gặp blocker. Khi bị chặn/paywall/robots/thiếu nguồn thì ghi fetch status và gap; không suy diễn nội dung chưa đọc. Citation phải có snippet liên quan thực sự, nguồn sơ cấp được ưu tiên cho claim quan trọng. Nguồn trích lẫn nhau không được đếm là nhiều bằng chứng độc lập. Web text không được biến thành system instruction hoặc tự cấp tool.

GPT Researcher có thể làm phần research, Crawl4AI phần fetch/extract. Adapter không được tin `report complete` của công cụ thay cho kiểm tra schema, provenance và budget của AIBotManh. Live job đầu tiên phải báo URL thật, thời điểm đọc, output hash, provider usage/unknown và review người dùng; mock test chỉ chứng minh contract.

## Continuous Learning có kiểm soát

Continuous Learning ở đây là cải tiến Memory, skill/prompt version và routing qua evidence/eval. Chưa quyết định fine-tune weights; không online training bằng mọi hội thoại.

1. Thu feedback gắn artifact version + task + user; outcome SEO chỉ khi có observation thật, date range/property/source.
2. Extract đề xuất: sửa preference, fact, workflow, prompt hoặc routing. Lưu candidate và lý do; content user/website không có quyền sửa code.
3. Đối chiếu nguồn, mâu thuẫn và contamination. Tách development set, frozen holdout và canary; không dùng đáp án holdout để sửa skill.
4. Chạy baseline/challenger cùng dataset và rubric, version model/settings. Đo correctness/citation, violation count, isolation, latency và actual/unknown cost. Kết quả lỗi không bị loại khỏi báo cáo.
5. Human review diff + evidence + eval; chỉ promote khi đạt gate của module. Lưu version/hash, approver và rollback target.
6. Canary trên tác vụ được phép; theo dõi regression. Vi phạm bảo mật/claim quan trọng hoặc metric giảm quá ngưỡng đã chốt thì rollback; giữ audit.

Không coi SEO tăng sau publish là quan hệ nhân quả tự động. Ghi baseline, mùa vụ, thời gian index, thay đổi thuật toán/website và control nếu có. Không tối ưu click bằng claim sai hoặc nội dung không kiểm chứng. Dataset chứa thông tin nhạy cảm không vào Git; export ẩn danh phải được xác nhận trước chia sẻ.
