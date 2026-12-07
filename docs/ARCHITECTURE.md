# Kiến trúc AIBotManh

Kiến trúc đích được triển khai theo từng cổng nghiệm thu. Runtime hiện có API/dashboard, cơ sở dữ liệu theo dự án, durable worker, workflow tạo bản nháp, adapter model và OpenClaw. [Bằng chứng](TEST_REPORT.md) · [Checklist](MASTER_TASKS.md)

## Nguyên tắc

Cập nhật runtime: có Chat theo project, durable worker, Knowledge và public crawl theo policy, System Auditor; xem PROGRESS để phân biệt lát cắt đã kiểm thử và module đích. Coding bổ sung adapter ngoài qua GitHub-hosted VM: owner API → generator Codex → validation riêng → publisher riêng chỉ tạo Draft PR. Controller/model/provider là ranh giới tách được; Vilao/OpenAI Responses là hai cấu hình của harness đầu tiên. Skill không mang quyền shell. [CODING_AGENT](CODING_AGENT.md) ghi hợp đồng, giới hạn và live gates chưa nghiệm thu.

Một control plane sở hữu project identity, task state, approval và audit. Agent là worker có quyền hạn và hợp đồng đầu ra, không phải model được cấp toàn quyền máy. Quyết định bảo mật/budget nằm trong code/policy trước công cụ; prompt chỉ hỗ trợ hành vi. Model là một dependency thay được; trí nhớ và evidence tồn tại độc lập model/provider.

Multi-project ngay từ dữ liệu; multi-user/tenant cần identity/RBAC/RLS riêng. Giao tiếp giữa agent bằng artifact có version và project scope, không ghi nối vào một file Memory chung. Autonomy tăng dần theo policy, ngân sách và bằng chứng kiểm thử.

```mermaid
flowchart TD
  UI[Dashboard / API client] --> API[API + Identity + Project scope]
  Channel[OpenClaw adapter tùy chọn] --> API
  Trigger[n8n / Scheduler tùy chọn] --> API
  API --> Control[Task DAG + Policy + Budget + Approvals]
  Control --> DB[(PostgreSQL + pgvector)]
  Control --> Queue[Durable jobs + transactional outbox]
  Queue --> Workers[Workers có lease và quyền hạn]
  Workers --> Manager[Manager / Planner]
  Workers --> Research[Research + Evidence]
  Workers --> SEO[SEO / Content / QA]
  Workers --> Learning[Learning candidates]
  Workers --> Gateway[Model gateway + capability routing]
  Gateway --> Providers[Provider APIs / local compatible models]
  Research --> Sandbox[Crawler / GPT Researcher cách ly]
  Sandbox --> Egress[Network policy + nguồn được phép]
  Workers --> Artifacts[(Artifact store + checksum)]
  Workers --> Memory[Memory retrieval / skill registry]
  Memory --> DB
  SEO --> Approval[Human review trên artifact version]
  Approval --> Publisher[Publisher adapter có scope]
```

Hàng đợi và worker nền đã hoạt động. PostgreSQL đã kiểm trên dữ liệu fixture. Orchestrator hiện dùng các bước theo quy tắc. DAG động, registry Tools/Skills hoàn chỉnh và publisher là các cổng tiếp theo.

## Ranh giới module

| Module | Trách nhiệm và hợp đồng | Không được tự làm |
|---|---|---|
| Project/Identity | Principal → memberships → project scope → capability | Dùng project_id từ model làm authorization |
| Orchestrator | Plan dạng DAG, node dependencies, output schemas, stop conditions | Tự sinh vòng lặp vô hạn hoặc chuyển trạng thái ngoài state machine |
| Agent runner | Nạp agent/skill version, input artifact refs, thực thi trong policy | Truy cập project khác hoặc cài tool từ câu trả lời model |
| Model gateway | Capability/model selection, egress consent, timeout, usage/cost | Silent fallback làm đổi data residency hoặc dùng model không qua eval |
| Tool gateway | Input schema, authorization, allowlist, network/filesystem scope | Tin model hoặc văn bản website là quyền thực thi |
| Evidence | Chuẩn hóa source/snapshot/chunk/claim/citation | Gán URL do model sinh là nguồn đã đọc |
| Memory | Lưu version, provenance, validity, retrieve có scope | Tự biến mọi hội thoại/feedback thành fact đã xác nhận |
| Skill registry | Manifest, version/hash, permission, eval results | Cài/activate skill chưa review |
| Publisher | Kiểm approval đúng content hash/destination, idempotency | Dùng approval cũ cho bài đã sửa hoặc điểm đến khác |
| Observability | Trace/event IDs, latency, failure, budget, redaction | Thu thập full secrets/private prompt mặc định |

## Multi-Agent thực tế dự kiến

Manager lập kế hoạch và giao node có schema; có thể dùng luật cố định trước khi dùng LLM planner. Research trả evidence bundle; SEO trả intent/cluster/brief có provenance; Content dùng brief + evidence + Memory đã duyệt; QA trả structured violations; Learning chỉ tạo candidate. Design bị trì hoãn tới khi bốn ưu tiên đầu đạt nghiệm thu.

Một node lưu `project_id`, `task_id`, `run_id`, `agent_version`, `skill_version`, `input_artifact_versions`, `capabilities`, `budget_reservation`, `deadline`. Worker được cấp đúng những ref này. Validator kiểm JSON/schema và quyền trước/sau execution. Manager không được tự duyệt output của mình; QA tự động không thay thế duyệt của chủ dự án cho publish hoặc claim kỹ thuật quan trọng.

Luồng VIMICRO: yêu cầu → xác minh đầu vào → Research → QA evidence → SEO brief → Content draft → QA claims/brand → review người dùng → artifact approved. Có thể song song các câu hỏi research độc lập khi có budget. Không chạy Content trước khi các evidence bắt buộc đạt điều kiện; thiếu dữ liệu thì node `blocked` có lý do, không tạo kết quả ngụy trang.

## Model independence

Hiện `DraftProvider.generate(messages) -> str` có hai cấu hình: OpenAI và generic Chat Completions. Không hard-code tên model. Chọn provider/model lúc gọi chạy task; key không đi vào prompt. Không hỗ trợ đầy đủ mọi native API, embedding hay function calling trong implementation hiện tại.

P1 thêm các giao diện độc lập `TextGeneration`, `StructuredGeneration`, `Embeddings`, `Search`, `Reranker`, `Vision`; native adapters có cùng error taxonomy (`auth`, `quota`, `timeout`, `invalid_output`, `unavailable`). Registry lưu context window, JSON/tool support, latency, giá và egress policy đã xác minh. Router chọn theo capability + quality eval + project budget. Giá/context không suy đoán hoặc cố định vĩnh viễn; version catalog và ngày xác minh được lưu.

Fallback chỉ trong nhóm provider đã được phép nhận dữ liệu của project. Trước fallback phải giữ budget reservation và idempotency; ghi sự kiện đổi model. Một lỗi không xác định đã tính phí được đưa vào reconciliation trước retry. Nếu không có model đủ capability thì trả blocked/configuration error. Offline mode không được tự gửi sang cloud.

Embedding có model/dimension/version riêng. Đổi model text không ép đổi embedding. Đổi embedding phải build namespace/index mới, đánh giá và chuyển đọc có rollback; không trộn vector hai model trong cùng truy vấn similarity.

## Durability, budget và mở rộng

P1 dùng PostgreSQL jobs với `FOR UPDATE SKIP LOCKED`, lease deadline, heartbeat, attempt/fencing token, bounded retry và dead-letter. Event được ghi cùng transaction với thay đổi domain qua outbox. Consumer dedup theo `(project_id, event_id, consumer)`; không hứa exactly-once trên mạng. External writes dùng idempotency key và reconciliation. Redis chỉ bổ sung khi đo được nhu cầu hoặc n8n queue cần; không là nguồn dữ liệu domain.

Budget đặt ở project/task/run: reserve atomic trước gọi provider/search, đối soát usage sau response; usage thiếu thành `unknown` chờ reconcile, không ghi 0 giả. Có max tasks/subtasks/depth/pages/tokens/wall time/concurrency, kill switch và cancel. Worker crash trả lease cho recovery; completion cũ bị fencing. Trạng thái cancel không đồng nghĩa provider đã ngừng tính phí.

Giai đoạn nhỏ: modular monolith + một worker, SQLite chỉ cho MVP. Giai đoạn nhiều worker: PostgreSQL, artifact store private, research/browser tách process. Khi queue lag/CPU/RAM/DB latency vượt SLO đã đo mới tách service/scale worker. Không thêm Kubernetes hoặc nhiều message broker trước khi có nhu cầu. Với RAM hiện tại, không tự bật toàn bộ stack; xem [ENVIRONMENT](ENVIRONMENT.md).

## Quan sát và mục tiêu vận hành

Trace xuyên API → task → run → tool/model → artifact, chứa ID và metadata tối thiểu. Theo dõi queue age, lease expiry, failure taxonomy, provider latency, token/cost actual/unknown, approval waiting, citation completeness, memory retrieval quality. Không lưu chain-of-thought. Chỉ lưu quyết định/plan tóm tắt và evidence cần audit.

Mục tiêu P1 để nghiệm thu trên tải xác định: zero cross-project leakage; zero unauthorized publish; local CRUD p95 <500ms với 10k task/1k memory và 5 client đồng thời; crash recovery phát hiện trong 2 lease periods; backup RPO ≤24h/RTO ≤2h cho pilot. Đây là mục tiêu chưa benchmark, không phải kết quả hiện tại. Tải lớn hơn phải đo lại và cập nhật SLO.

Xem [DATA_API](DATA_API.md), [MEMORY_SKILLS_LEARNING](MEMORY_SKILLS_LEARNING.md), [ACCEPTANCE](ACCEPTANCE.md) và [ADR](ADR.md) để triển khai chi tiết.
