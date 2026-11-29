# Tiêu chí nghiệm thu module

Mỗi dòng phân biệt **nền đã kiểm thử** và **cổng còn phải đạt**. Unit/mock/contract tests không đủ nghiệm thu năng lực AI/research/SEO thật. Test dùng dữ liệu fixture phải gắn nhãn, không trộn vào business report. Đích P1–P3 là yêu cầu thiết kế, chưa có kết quả đạt.

| Module / ưu tiên | Cổng nghiệm thu | Bằng chứng bắt buộc / trạng thái hiện tại |
|---|---|---|
| Local API/Auth — P0 | Mọi private route từ chối bearer sai/thiếu; token config không an toàn fail closed; whitespace/extra fields/ID sai bị 422; public page không có private data | Regression auth/validation, HTTP smoke; **nền đã qua** |
| Project scope — P0/P1 | Task action sai project 404; context Memory không trộn project; P1 thêm membership và RLS cả SELECT/INSERT/UPDATE/join/cache/worker reuse | P0 tests đã qua; tenant identity/RLS **chưa có** |
| Task/review — P0 | Một task chỉ có một claimant; revision giữ request gốc; approve chỉ từ review; audit events; completion cũ không ghi đè | Concurrent/failure/recovery/review tests đã qua; chưa queue durable |
| Storage/migration — P0/P1 | V1→v1 giữ record/FK; migrate lặp không duplicate; schema mới hơn bị từ chối; backup/restore giữ dữ liệu | SQLite fixture tests; PostgreSQL migration/real restore **chưa chạy** |
| Provider boundary — P0/P1 | Generic không dùng nhầm key OpenAI; reject URL không hợp lệ, redirect; response rỗng lỗi; không silent retry; thiếu cấu hình không claim | Loopback HTTP protocol + config/error tests đã qua; **chưa live AI**; P1 cần 2 provider thực đạt cùng contract và lưu actual usage |
| Dashboard — P0/P1 | Kết nối/select project, CRUD/create-memory, draft/review/recover và paging; output không dùng innerHTML; response cũ không đổi project đang xem | HTML được serve thật, source/JS syntax được kiểm; **chưa kiểm thao tác trình duyệt tự động/thủ công đầy đủ** |
| Durable orchestration — P1 | DAG không cycle; stop/cancel có hiệu lực; crash/restart/duplicate event không tạo duplicate artifact/publish; lease/fence/retry/DLQ; reserve budget nguyên tử | Integration trên PostgreSQL thật, fault injection ≥3 điểm (trước gọi/đang gọi/sau response); **thiết kế** |
| Research/evidence — P1 | URL đã fetch có status/timestamps/hash; mọi fact claim có evidence liên quan; citation sai/nguồn không đọc bị chặn; gap/mâu thuẫn được báo | Contract + adversarial fixtures và ≥1 research job thật VIMICRO owner review; **chưa tích hợp** |
| Crawler — P1 | Chặn private/link-local/metadata/redirect/DNS rebinding ở network boundary; robots/rate limit; không host FS/cookies; artifact bounded | Security tests và crawl nguồn thật được phép; scan image/browser pin; **chưa cài** |
| Memory/retrieval — P1 | 0 cross-project/expired/deleted/unconfirmed fact leakage; provenance/version/consent; exact retrieval baseline; recall@10 ≥0.90 trên corpus có nhãn ≥50 câu tiếng Việt trước bật ANN | Dataset/version và human labels được ghi; test deletion/cache/vector và report recall/latency; **hiện chỉ manual text Memory** |
| SEO — P1 | Domain/property xác nhận; observation có nguồn/date range/dimensions; không volume/rank/traffic giả; recommendation tách hypothesis | Một baseline thật từ GSC/GA4/export/crawl và một brief được owner duyệt; **chưa có đầu vào** |
| Content/QA — P1 | Brief/evidence/version refs; 100% claim kỹ thuật được chỉ nguồn hoặc nêu gap; 0 claim/citation bịa; review exact version trước sử dụng | ≥1 draft VIMICRO thật, owner/chuyên gia đánh giá claim, citation audit và rubric; **chưa nghiệm thu nội dung thật** |
| Skills — P2 | Manifest/hash/license/permission/eval/rollback đầy đủ; reject unapproved version/tool; skill độc hại không đọc secret/chạy lệnh ngoài policy | Sandbox/adversarial tests, reviewed initial skill và promotion record; **thiết kế** |
| OpenClaw/n8n — P2 | Scope service identity, HMAC/replay/dedup, không duplicate domain state; outage/retry không mất task; source/license pin được review | Contract/failure/security tests và workflow thật giới hạn; **chưa cài** |
| Publisher — P2 | Approval gắn content hash/action/destination/expiry; thay một yếu tố làm vô hiệu; duplicate retry không publish hai lần; revoke hoạt động | Sandbox destination trước, live write chỉ khi được phép; audit exact payload/response ID; **chưa có** |
| Continuous Learning — P3 | Candidate có evidence/diff; holdout riêng; security violations=0, correctness/citation không thấp hơn baseline, rollback test; human approve promotion | Eval dataset/model/version, challenger report, canary và rollback record; **thiết kế** |
| Observability/budget — P1/P3 | Trace ID xuyên run; redact secrets; quota/reservation không vượt khi concurrent; usage thiếu ghi unknown; audit chống sửa theo deployment | Fault/concurrency test + actual provider billing reconciliation; **hiện event log tối thiểu** |
| Ops/scale — P1/P3 | Pilot RPO≤24h/RTO≤2h; CRUD p95<500ms với 10k tasks/1k memories/5 clients; isolation invariant luôn đạt; backup private | Benchmark dataset gắn nhãn, load config/máy đo, restore drill và alerts; **chưa benchmark production** |

Ngưỡng retrieval/performance là mục tiêu ban đầu của nhóm phát triển, không trích từ vendor hoặc kết quả hiện tại. Nếu corpus/tải thay đổi phải chốt lại rubric trước chạy. Không giảm ngưỡng sau khi xem kết quả chỉ để đánh dấu pass.

Để đánh dấu module hoàn thành: implementation + test thích hợp + security gate + tài liệu vận hành + report thực + các dữ liệu/credential cần thiết đều phải đủ. Nếu chỉ có contract mock pass thì cập nhật `contract_verified`, chưa phải `live_verified`. Duyệt bản nháp không chứng minh tác động SEO hoặc tự học thành công.
