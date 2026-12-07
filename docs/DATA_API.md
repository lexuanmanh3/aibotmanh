# Dữ liệu, trạng thái và API

## Runtime F06 — manager và registry

POST `/api/manager/tasks` nhận request và optional project_id. Owner có nhiều project mà không resolve duy nhất thì needs_clarification/candidates, không tạo task; scoped token chỉ có project được cấp. Resolved response có task_id, task_status pending và chưa chạy AI. POST `/api/tasks` có thể chọn agent content/research/seo/qa/design; role chưa hỗ trợ không được generate giả.

GET `/api/agent-registry?project_id=...` trả code-reviewed version/capabilities/tool/schema/notes, actual active jobs và idle/running state từ valid leases. No attempt token. Research/SEO chỉ text draft; Design chưa có image provider. Context Memory là keyword ranking trong 200 mục gần nhất, giới hạn 20 mục/16000 UTF8 bytes, không semantic embedding hay fact verification.

## Runtime F04 — schema v4

`usage_reservations` lưu run fence ID nội bộ, request/output-token reservation và actual/unknown usage; không xuất fence ID qua usage API. `project_budgets` default 100 request/200000 output-token trên vòng đời project; owner thay bằng PUT `/api/projects/{id}/budget`. GET `/api/budget`, `/api/usage`, `/api/permissions`, `/api/approvals` đều có project_id và authorization. Owner PUT `/api/projects/{id}/permissions` có tool allowlist; external.publish mặc định false. Chưa có external publisher dù permission có thể được owner cấu hình.

`artifact_versions` chứa version/content/hash bất biến qua API; GET `/api/tasks/{id}/artifacts?project_id=...` đọc lịch sử. Task list trả artifact_version_id mới nhất. POST review phải gửi `artifact_version_id` đúng version hiện hành, `action:approve|revise`, feedback khi revise. Approval mặc định `approval_action:draft.accept`, `destination:workspace`, `expires_in_seconds:86400`; publish approval cần external.publish permission và destination explicit, không tự thực thi. DELETE `/api/approvals/{id}?project_id=...` revoke owner-only. Validator kiểm hash/project/version/action/destination/expiry/current permission, không thay thế publisher adapter hoặc receipt.

V4 migration backfill result V1–V3 thành legacy_draft version riêng, không tự tạo publication approval. Unknown provider usage giữ max-output-token reservation; monetary cost trả null/unknown_not_priced, không suy ra giá hoặc phí thực.

## Runtime bổ sung F02 (ưu tiên hơn mô tả v1 lịch sử bên dưới)

Schema hiện tại v2 thêm `project_credentials(id,project_id,token_hash,label,role,created_at,revoked_at)`. Owner APP_TOKEN có mọi dự án; credential reader/editor giới hạn một project, đọc/ghi được kiểm server-side. Editor không thể approve hoặc tự cấp quyền; reader không ghi. Owner-only GET/POST `/api/projects/{project_id}/credentials` và DELETE `/api/projects/{project_id}/credentials/{id}` quản lý metadata/thu hồi. POST trả token một lần; hash không xuất qua GET, không gửi token vào model. Mỗi token sinh ngẫu nhiên 32 byte; thu hồi có hiệu lực request tiếp theo. Không có PostgreSQL RLS trong backend SQLite.

Module `api.py`/`auth.py`/`schemas.py`/`tasks.py`/`storage.py`; `app.py` chỉ ASGI entry. Migration v0/v1→v2 additive và idempotent; không làm mất request/result/review hay active run token. Revoke không hủy tác vụ đang chạy: cancel/queue nằm F03.

## Schema đang chạy

SQLite `PRAGMA user_version=1`, foreign keys bật trên mỗi connection, transaction write tách khỏi mạng. Migration giữ bốn bảng gốc và thêm cột/bảng/index; không xóa hoặc tái phân loại dữ liệu cũ.

| Bảng | Trường chính |
|---|---|
| projects | id, name UNIQUE, description |
| tasks | id, project_id FK, request, agent, status, result, created_at; **thêm** run_token, started_at |
| memory | id, project_id FK, content, created_at |
| logs | id, task_id FK, event, created_at |
| task_reviews | id, task_id FK, action approve/revise, feedback, created_at |

Index: tasks(project_id,id), memory(project_id,id), logs(task_id,id), task_reviews(task_id,id). `run_token` là cơ chế nội bộ và không xuất ra list API. `started_at` là Unix seconds UTC; created_at của SQLite là UTC. Task review được giữ riêng, event mới không ghép feedback vào tên sự kiện. Dữ liệu log V1 cũ giữ nguyên. API hiện chưa có delete/edit Memory hoặc version artifact.

```mermaid
stateDiagram-v2
  [*] --> pending
  pending --> running: explicit run + valid config + claim
  revision --> running: explicit run
  failed --> running: explicit retry
  running --> review: fenced successful response
  running --> failed: provider error / explicit stale recovery
  review --> revision: revise with feedback
  review --> approved: human approve
```

`approved` là trạng thái cuối của bản nháp hiện tại; không publish. Gọi run trên review/approved/running trả 409. Recover chỉ nhận running quá 300s hoặc legacy started_at=NULL, chuyển failed và vô hiệu run token. Kết quả muộn phải match cả status và run token, nếu không trả 409/discard. Cơ chế này không cung cấp durable queue, automatic retry, idempotency của provider hoặc crash-resume execution.

## API hiện tại

Mọi `/api/*` yêu cầu `Authorization: Bearer <APP_TOKEN>`. Một token đại diện một owner có quyền toàn workspace. `project_id` là scope chọn dữ liệu, chưa phải kiểm tra membership giữa user.

| Method / path | Input / scope | Kết quả |
|---|---|---|
| GET / | Không auth, static dashboard | HTML, no-store |
| GET /health | Không auth | Liveness `{status:ok}` |
| GET /api/projects | limit=100, offset=0 | Array project theo id tăng |
| POST /api/projects | name 1–100, description ≤4000 | id; trùng tên 409 |
| GET /api/agents | Không input | Dictionary nhãn vai trò, không phải danh sách worker đang hoạt động |
| GET /api/tasks | project_id bắt buộc; limit/offset | Array mới nhất trước |
| POST /api/tasks | project_id >0, request 1–10000 | id, agent, pending |
| GET /api/memory | project_id; limit/offset | Ghi nhớ mới nhất trước |
| POST /api/memory | project_id, content 1–4000 | id |
| POST /api/tasks/{id}/run | query project_id bắt buộc | review/result hoặc lỗi |
| POST /api/tasks/{id}/review | query project_id; action, feedback ≤4000 | approved hoặc revision; revise cần feedback không rỗng |
| POST /api/tasks/{id}/recover | query project_id | failed; chưa đủ tuổi 409 |
| GET /api/tasks/{id}/events | query project_id; limit/offset | id,event,created_at mới nhất trước |

List limit 1–100, offset ≥0; dữ liệu chuỗi được trim, field lạ bị từ chối. Query thiếu/sai trả 422; bearer sai 401; cấu hình token/model thiếu 503; project/task không tồn tại trong scope 404; state conflict 409; model/network/response lỗi 502 đã loại chi tiết riêng. OpenAPI `/docs` mô tả schema ứng dụng, không phải bằng chứng readiness; không expose service ra Internet.

API action đã thay đổi so với V1: client phải gửi project_id, whitespace/extra fields bị từ chối, list có giới hạn. SQLite schema vẫn tương thích dữ liệu cũ. Chưa có API version prefix; khi thêm client tích hợp ổn định sẽ chốt `/api/v1` và migration window.

## Tool Registry nội bộ — schema v16

Các endpoint sau chỉ dành cho owner và nhận `project_id`.

| Endpoint | Hành vi |
|---|---|
| `GET /api/tools` | Đọc metadata của công cụ nội bộ, quyền dự án hiện có, các agent đã khai báo và lần kiểm thử gần nhất |
| `PUT /api/projects/{id}/permissions` | Bật hoặc tắt quyền qua chính sách F04 hiện có |
| `POST /api/tools/knowledge.read/check` | Nhận `agent_id` và `query` dài tối đa 200 ký tự, kiểm tra trong Knowledge đã xác nhận của dự án |
| `GET /api/tools/checks` | Đọc biên nhận theo dự án, có `limit` từ 1 đến 100 |

`tool_checks` lưu ID, project, tool, phiên bản bộ kiểm, agent, thời điểm, kết quả và số mục tìm
được. Bộ kiểm sử dụng tối đa năm kết quả từ truy vấn Knowledge hiện có rồi bỏ nội dung tài liệu
và truy vấn. Mỗi thao tác kiểm tra thành công ghi một biên nhận riêng. `passed` với số mục bằng
0 vẫn là lượt truy vấn hợp lệ. Quyền bị từ chối hoặc dự án tạm dừng không tạo biên nhận thành công.
API không nhận tên RPC, URL, lệnh shell hoặc tham số thực thi tùy ý từ model.

`check.contract` chứa `version`, `input_schema`, `output_schema` và `sha256`. Để tính lại SHA-256,
bỏ trường `sha256` rồi dùng `json.dumps(..., sort_keys=True, separators=(',', ':'), ensure_ascii=True)`
và mã hóa UTF-8. Chọn agent từ `agent_ids` của công cụ. API vẫn kiểm quyền dự án và từ chối từ khóa
không có ký tự từ Unicode hoặc có credential. Schema đầu ra áp dụng cho biên nhận thành công.

SQLite v15 nâng bổ sung bảng và index khi ứng dụng khởi động. Preflight `dev_runtime serve`
nhận workspace v15 có đủ bảng lõi. Trước khi nâng workspace thật, sao lưu và kiểm bản sao.
PostgreSQL có đường nâng bổ sung từ v14 và v15. [Báo cáo và giới hạn](TEST_REPORT.md)

## MCP Streamable HTTP theo dự án

Client ghim giao thức `2025-11-25`. Mỗi thao tác mở một phiên ngắn, thương lượng capability Tools,
đọc một trang danh mục và đóng phiên nếu server cấp ID. Phản hồi JSON và SSE LF/CRLF được đọc
theo hạn thời gian và kích thước. Khi mất kết nối, client kết thúc lượt hiện tại.
[Transport](https://modelcontextprotocol.io/specification/2025-11-25/basic/transports) ·
[Lifecycle](https://modelcontextprotocol.io/specification/2025-11-25/basic/lifecycle)

| Endpoint | Hành vi dành cho owner, theo `project_id` |
|---|---|
| `GET /api/mcp/settings` | Đọc trạng thái cấu hình, quyền, pause và tên tool đã chọn |
| `POST /api/mcp/catalog` | Đọc tối đa 80 tên tool trong trang đầu, cờ chỉ đọc và SHA-256 schema |
| `POST /api/mcp/check` | Chạy thử một tool văn bản với tên, schema và tham số đã duyệt trong cấu hình server |

Hai thao tác POST nhận object JSON rỗng `{}`. API kiểm quyền dự án trước khi kết nối, kiểm lại
trước khi gọi tool và kiểm trước khi trả kết quả. Kết quả chỉ dùng để hiển thị text trong phiên
dashboard. Hạn thời gian là 8 giây. Mỗi phản hồi MCP tối đa 128 KiB và kết quả văn bản tối đa
16.000 byte. Danh mục còn trang chưa đọc sẽ không được dùng để chạy thử tool.

### Cấu hình server local

Cài đặt này dành cho một server loopback đã được owner kiểm duyệt. Khai báo các biến sau trong
môi trường tiến trình API, sau đó mở **Cài đặt → Công cụ của dự án → Kết nối MCP**.

LaunchAgent API cũng có connector riêng cho một nguồn Google Sheets đã ghim. Nó dùng `mcp.read`,
khóa riêng theo dự án và tối đa năm dòng xem trước. [Cấu hình Google Sheets](GOOGLE_SHEETS.md)

| Biến | Ý nghĩa |
|---|---|
| `AIBOTMANH_MCP_PROJECT_ID` | ID dự án được phép dùng kết nối |
| `AIBOTMANH_MCP_URL` | URL cố định như `http://127.0.0.1:9001/mcp`, dùng port tường minh và đường dẫn không có query |
| `AIBOTMANH_MCP_TOKEN` | Token bearer riêng cho server, nếu server yêu cầu |
| `AIBOTMANH_MCP_READ_TOOL` | Tên chính xác của tool chỉ đọc đã xem xét |
| `AIBOTMANH_MCP_READ_SCHEMA_SHA256` | SHA-256 schema đầu vào của tool đã duyệt, hiển thị trong danh mục |
| `AIBOTMANH_MCP_READ_ARGS` | Object JSON tham số đã duyệt theo phạm vi dữ liệu dự án. Mặc định `{}` |

1. Kết nối server tương thích và cấu hình `PROJECT_ID`, `URL` cùng token riêng nếu cần.
2. Bật quyền **Đọc công cụ qua MCP** rồi bấm **Đọc danh mục MCP**. Quyền mặc định tắt.
3. Đối chiếu hành vi của tool và schema, ghim tên, SHA-256 và tham số. Sau khi API nhận cấu hình
   mới, đọc lại danh mục rồi bấm **Chạy thử tool MCP đã duyệt**.

Cờ chỉ đọc và mã băm xác nhận metadata do MCP server cung cấp. Việc duyệt hành vi thật vẫn cần
kiểm tra server và tool. Giai đoạn này chạy theo thao tác owner. Mở quyền cho agent, server đám
mây và lịch sử chạy tool là các cổng còn mở. [MCP Tools](https://modelcontextprotocol.io/specification/2025-11-25/server/tools)

## Schema đích PostgreSQL (thiết kế P1–P3)

Đây là data dictionary để viết migration sau, **không phải SQL đã chạy**. Khóa đối tượng mới dùng UUID; thời gian TIMESTAMPTZ UTC. Mỗi bảng thuộc project có `project_id NOT NULL`, unique `(project_id,id)`, và composite FK tới parent cùng project để chặn liên kết chéo. Global catalog chỉ chứa definition không private; project binding/capability tách riêng.

| Nhóm | Entity / trường quan trọng / invariant |
|---|---|
| Identity | users, projects, memberships(project_id,user_id,role), service_identities; deny nếu không membership/capability |
| Agents | agent_definitions(id,version,manifest_hash), project_agents(project_id,agent_version,tool_policy,model_policy) |
| Skills | skills, skill_versions(version,manifest_hash,status,eval_id), skill_bindings(project_id,version); không chạy version chưa approved |
| Work | goals, tasks(parent_task_id,workflow_version,status,budget), task_dependencies; DAG không chu kỳ |
| Execution | runs(task_id,attempt,lease_until,fence_token,model_config_hash,status), jobs, tool_calls, idempotency_records |
| Artifacts | artifacts(kind), artifact_versions(content_hash,storage_ref,input_refs,run_id); immutable version |
| Approval | approvals(artifact_version_id,content_hash,action,destination,approver,expires_at,status); thay nội dung/đích làm approval hết hiệu lực |
| Evidence | sources(canonical_url), source_snapshots(retrieved_at,published_at,hash,fetch_status), chunks(snapshot_id,offsets), claims(status), claim_evidence(claim_id,chunk_id,relation) |
| Memory | memory_items(kind,status,owner,valid_from,expires_at), memory_versions(content_hash,provenance,confidence,reviewer), memory_evidence; confirmed facts phải có evidence/attestation |
| Embeddings | memory_embeddings(memory_version_id,embedding_model_id,dimension,vector,content_hash); namespace theo model/dimension |
| Integration | connection_refs(project_id,secret_ref,scopes), external_resources, publication_attempts; không lưu plaintext secret |
| Events | events(project_id,entity_id,event_type,trace_id,metadata), outbox, consumer_receipts; mutation + outbox cùng transaction |
| Cost | budget_limits, budget_reservations, usage_ledger(currency,provider_usage,estimated_or_actual,unknown_reason) |
| Learning | feedback, learning_candidates(evidence,proposed_diff), eval_datasets/versions, eval_runs, promotions, rollback_events |
| SEO | properties(verified owner), metric_observations(source,date_range,dimensions,retrieved_at), briefs, experiment_assignments |

FK không dựa chỉ vào object ID để ngăn graph trộn project. RLS policy có cả USING và WITH CHECK theo identity/membership do backend thiết lập trong transaction bằng `SET LOCAL`; connection pool không giữ project context qua request. Runtime role không owner/superuser/BYPASSRLS; FORCE RLS trên bảng cần thiết. Không cho client gửi SQL hoặc tự set identity qua model/tool input. Kiểm thử deny, INSERT/UPDATE, join, bulk job, cache và connection reuse.

## Contract worker/evidence đích

Task submission có `Idempotency-Key` được hash và unique theo project + route + request hash. Cùng key/cùng payload trả cùng task, khác payload trả conflict. Claim chuyển trạng thái và reserve budget trong transaction; execution nhận run token + bounded input refs. Completion mang token và artifact hash; consumer dedup event. Source citation phải trỏ snapshot/chunk thực đã fetch, có URL/status/retrieved_at và hash; link model tự tạo chưa fetch là `unverified`.

Output `research_report` gồm `questions`, `claims[{claim_id,text,status,evidence_refs}]`, `sources`, `limitations`, `actual_usage`, `artifact_version`. Output SEO phải phân biệt observation/hypothesis/recommendation. Output draft gồm brief/evidence/version refs. Không điền source hoặc usage giả để đáp ứng schema; thiếu usage dùng `unknown` có nguyên nhân.

## Chuyển SQLite → PostgreSQL

1. Chốt schema/driver/extension pin, backup SQLite và kiểm restore trên bản sao; dừng ghi khi export pilot.
2. Tạo migration có version; map int IDs cũ sang UUID bằng mapping table giữ tham chiếu. Giữ task request/result/log/reviews và timestamps, không làm mất lịch sử.
3. Memory V1 phân loại `legacy_unverified`; ba chính sách bootstrap có thể thành policy có provenance từ repo. Không nâng tất cả ghi nhớ thành fact đã verified.
4. Import transaction, so counts/FK/hashes, xử lý duplicate và null project thủ công; không tự xóa bản ghi không hợp lệ.
5. Chạy project/RLS, queue race/crash, API contract, query benchmark và backup/restore trên PostgreSQL thật.
6. Cutover có thời gian rollback; giữ SQLite bản readonly riêng. Không dual-write trước khi có reconciliation. Chỉ đổi backend mặc định sau khi các cổng này qua.
