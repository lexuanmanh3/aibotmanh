# OPENCLAW_RESEARCH — Nghiên cứu OpenClaw cho AIBotManh (Milestone 1)

Phần 1–9 ghi lại nghiên cứu trước khi thử nghiệm. Phần 10 ghi bằng chứng PoC O02. Luồng O03
hiện hành được mô tả ở [tài liệu tích hợp](OPENCLAW_INTEGRATION.md). Dữ kiện nghiên cứu được đọc
từ `docs.openclaw.ai` và npm registry trong phiên 2026-12-05. Nghiên cứu pin trước đó ở
[ADAPTER_CONTRACTS](ADAPTER_CONTRACTS.md) và [reports/upstream-review.json](reports/upstream-review.json).

## 1. Phiên bản, license, runtime

| Mục | Giá trị đã xác minh | Nguồn |
|---|---|---|
| npm package | `openclaw@2026.12.2` (latest tại thời điểm kiểm tra) | registry.npmjs.org/openclaw |
| Repository | `https://github.com/openclaw/openclaw.git`, MIT | npm manifest |
| Integrity dist | `sha512-+XmyPxA8GjIZvSwkkYpTdhmAtUjY0Ho1eTNcj5aAO9ZF37HTmLUGwaz3hmWY4pjaxVwNwkjtdUMHq/ztbjuajw==` | npm metadata và [release v2026.12.2](https://github.com/openclaw/openclaw/releases/tag/v2026.12.2) |
| Node engine | `>=24.16.0 <25 \|\| >=26.1.0` — máy hiện tại có Node 24.19.0 → đạt | npm manifest |
| Pin review trước | commit `0ebe4149…`, manifest 2026.11.11, MIT (R01) | upstream-review.json |
| Docker image | `ghcr.io/openclaw/openclaw:<version>` hoặc Docker Hub `openclaw/openclaw`; có tag version cụ thể (vd `2026.9.3`), `slim`, `browser`; **cần pin tag version, không dùng `latest`** | docs.openclaw.ai/install/docker |

License đã xác nhận ở cả pin R01 và npm latest: MIT, không có rào cản attribution như Crawl4AI hay
Sustainable Use License như n8n.

## 2. Kiến trúc Gateway (đã xác minh từ docs chính thức)

- **Một Gateway process duy nhất** là control plane; WebSocket là kênh điều khiển chính; HTTP multiplex
  cùng cổng. Cổng mặc định **18789** (env `OPENCLAW_GATEWAY_PORT`).
- Bind mặc định **loopback** trên host install. Container images mặc định **exposed bind** — phải ghép
  auth. Non-loopback **fails closed** nếu không có auth; cleartext `ws://` chỉ chấp nhận loopback,
  IP private literal, `.local`, `*.ts.net`.
- Auth: `gateway.auth.mode` = `token` / `password` / `trusted-proxy`; token qua `gateway.auth.token`
  hoặc env `OPENCLAW_GATEWAY_TOKEN` / `OPENCLAW_GATEWAY_PASSWORD`. Token rỗng/placeholder bị từ chối
  khi khởi động; audit cảnh báo token < 24 ký tự. Tạo token: `openclaw doctor --generate-gateway-token`.
- Health endpoints không cần auth: `/healthz`, `/startupz`, `/readyz`; Prometheus trên cùng cổng
  `/api/diagnostics/prometheus` (có auth).
- Kiểm tra: `openclaw --version`, `openclaw doctor`, `openclaw gateway status`,
  `openclaw security audit`, `openclaw devices list`.

## 3. Giao thức Gateway WebSocket (handshake + RPC)

Đã đọc `/gateway/protocol/handshake` và `/gateway/protocol/rpc-session-control`. Schema chính thức:
`packages/gateway-protocol/src/schema/frames.ts`.

**Handshake** (protocol version **4**, `minProtocol`/`maxProtocol` = 4):
1. Frame kết nối: `{"type":"req","id":…,"method":"connect","params":{…}}`.
2. `connect.params`: `minProtocol`, `maxProtocol`, `client` (`id`,`version`,`platform`,`mode`), `role`,
   `scopes`, `caps`, `auth`, `locale`, `userAgent`, `device`.
3. Roles: `operator` (control-plane client — **AIBotManh adapter thuộc role này**), `node`, `worker`.
4. Scopes: `operator.read`, `operator.write` (write bao hàm talk); secret talk cần
   `operator.talk.secrets`; một số RPC plugin cần `admin`.
5. Auth: `auth.token` ở connect; server trả `hello-ok` với payload bắt buộc
   `protocol, server, features, snapshot, policy, auth`. `hello-ok.features.methods` là **discovery
   list** của các RPC method khả dụng — adapter nên dùng list này thay vì hard-code tên method.
6. Giới hạn: max 15 frame xếp hàng, frame ≤ 64 KiB, payload policy `maxPayload` 26 MiB; handshake
   deadline mặc định 30s (`OPENCLAW_HANDSHAKE_TIMEOUT_MS`). Exception loopback: `client.id
   "gateway-client"` + `client.mode "backend"` có thể bỏ device khi dùng chung gateway token —
   đúng trường hợp adapter backend AIBotManh chạy cùng host.

**RPC đã xác minh tên method** (từ `rpc-session-control`):

| Mục đích | Method | Ghi chú |
|---|---|---|
| Liệt kê phiên | `sessions.list` | filters `sortBy`, `activeMinutes`, `excludeSubagents`… |
| Tạo phiên | `sessions.create` | có `agentId`, `model`, `idempotencyKey`, `worktree` |
| Gửi message | `chat.send` | `queueMode` (`steer`/`followup`/`collect`/`interrupt`), `idempotencyKey`, `timeoutMs` |
| Gửi vào phiên có sẵn | `sessions.send` | |
| Hủy run | `chat.abort` / `sessions.abort` | `runId` exact; `clearQueued` |
| Lịch sử | `chat.history` | cursor paging; `maxBytes` |
| Stream | `sessions.messages.subscribe` | per-session events; `includeApprovals` |
| Events list-level | `sessions.changed` | |
| Usage | `sessions.usage` | |

Không có method `agent.run` trong tài liệu — chạy việc qua `chat.send`/`sessions.send`. Các nhóm RPC
khác (models, approvals, nodes) có ở `hello-ok.features.methods`; sẽ xác minh tên cụ thể khi PoC,
không suy đoán.

## 4. Model providers — đồng bộ cấu hình AI hiện có

Đọc `/concepts/models` và `/concepts/model-providers/custom-providers`:

- Custom provider cấu hình tại `models.providers.<id>` trong `openclaw.json` (hoặc `models.json`):
  - `api: "openai-completions"` cho endpoint Chat Completions tương thích [OI] — **khớp trực tiếp
    với adapter Vilao/[OI] hiện có của AIBotManh**; `api: "anthropic-messages"` cho Anthropic.
  - `baseUrl` (bắt buộc HTTPS với endpoint chính thức; custom/local cho phép khác),
    `apiKey` dạng `"${ENV_VAR}"` — **secret ở env, không ghi plaintext vào config**, khớp quy tắc
    secrets-only-in-env của AIBotManh.
  - `models[]` với `id`, `name`, tùy chọn `contextWindow`, `maxTokens`, `cost` (mặc định 0 —
    **không coi cost 0 là chi phí thật**, AIBotManh vẫn giữ usage unknown là upper bound).
  - `mode: "merge"` (cộng catalog discovery) hoặc `mode: "replace"` (static).
- Model mặc định: `agents.defaults.model.primary`, fallbacks `agents.defaults.model.fallbacks`;
  per-agent: `agents.entries.<id>.model`.
- Alias/env: `OPENROUTER_API_KEY` cho scan; provider keys riêng per-provider.

Kết luận tương thích: Vilao (OpenAI-compatible base URL + key) cấu hình được như custom provider
`openai-completions` mà **không cần hệ thống key thứ hai** — key do AIBotManh giữ trong credential
store, inject vào env của process OpenClaw khi sync cấu hình.

## 5. Multi-agent, workspace, skills, tools

Đọc `/concepts/multi-agent` và `/tools/skills`:

- Một Gateway host nhiều agent cách ly: mỗi agent có `workspace`, `agentDir` riêng, SQLite session
  store riêng (`openclaw-agent.sqlite`). `agents.entries.<agentId>.*` với `workspace`, `agentDir`,
  `model`, `name/identity`, `skills`, `sandbox.mode/scope`, `tools.allow/deny`,
  `subagents.allowAgents`, `subagents.delegationMode`.
- Roster team: `openclaw agents team create --non-interactive` tạo coordinator/researcher/writer/
  reviewer với workspace riêng — khớp yêu cầu bộ AI employees (Manager, Developer, Reviewer, Tester,
  SEO, Content, Research, Marketing, Data Analyst, Automation).
- Sub-agent: `sessions_spawn` với runtime `acp` hoặc native; routing `delegationMode: "prefer"` là
  prompt guidance, **không phải scheduler** — orchestration/budget/vòng lặp sửa lỗi vẫn phải do
  AIBotManh backend kiểm soát.
- Sandbox: `sandbox.mode` `off`/`all`, backend docker/podman/SSH; **off mặc định**. Workspace là
  "default cwd, not a hard sandbox" — absolute path thoát được nếu không bật sandbox. Với VPS: một
  trust boundary per gateway, tách gateway/credentials per trust boundary.
- Skills: thư mục `SKILL.md` nhiều nguồn ưu tiên (workspace → project → personal → managed →
  bundled). Gating `metadata.openclaw` (bins/env/config). **Allowlist skill không phải authorization
  boundary** — tool gating riêng bằng `tools.allow/deny` + sandbox. Skill của AIBotManh (VD
  `.agents/skills/aibotmanh-coding`) đặt tại `<workspace>/.agents/skills` là nguồn rank 2, hợp lệ.
- Tool permissions chi tiết và exec approvals nằm ở `/gateway/security/tool-permissions`,
  `/tools/exec-approvals`, `/tools/elevated` — cần đọc ở PoC trước khi bật exec cho agent.

## 6. Docker / VPS deployment

Đọc `/install/docker`:

- Compose headless bootstrap: `docker compose run -T --rm --no-deps --entrypoint node
  openclaw-gateway dist/index.js onboard --non-interactive --accept-risk --skip-health …` rồi
  `docker compose up -d openclaw-gateway`.
- State volume `/home/node/.openclaw`; container chạy user `node` (không root); hỗ trợ read-only root
  với mount table chính thức; `/tmp` tmpfs. Env: `OPENCLAW_GATEWAY_PORT`, `OPENCLAW_GATEWAY_TOKEN`,
  `OPENCLAW_SANDBOX`, `OPENCLAW_EXTRA_MOUNTS`…
- Một Gateway replica per state volume; stop-first khi thay container. Exit code 78 = unsafe
  migration — không xóa state để "sửa".
- **AIBotManh hiện chưa có Docker trên máy phát triển** — PoC OpenClaw sẽ chạy **bare process trên
  máy local** (Node 24.19.0 đã đạt); Docker/VPS để Milestone 7.

## 7. ACP — tích hợp Claude Code / Codex

Đọc `/tools/acp-agents` (trang index; chi tiết tại các sub-page đã liệt kê):

- [CC] qua ACP: control plane Gateway → plugin `@openclaw/acpx` → Claude ACP adapter. Session key
  `agent:<agentId>:acp:<uuid>`.
- Codex: plugin app-server native là đường chính (`/codex bind`, `/codex threads`); ACP chỉ là
  fallback. **Điều này có nghĩa C01 coding agent hiện tại (GitHub Actions) vẫn giữ nguyên giá trị**
  — OpenClaw là lớp điều phối mới, không bắt buộc thay.
- `sessions_spawn({runtime:"acp", task, cwd, model, resumeSessionId, streamTo, …})`; lệnh `/acp spawn`.
- Permission modes và sandbox boundary của ACP: `/tools/acp-agents-setup` — **chưa đọc chi tiết**,
  phải đọc trước khi cho phép ACP spawn trong sản phẩm.
- MCP thay thế: `openclaw mcp serve` cho phép [CC]/Codex attach như MCP client.

## 8. Bảng so sánh yêu cầu nhiệm vụ ↔ năng lực OpenClaw

| Yêu cầu | OpenClaw hỗ trợ | Đánh giá |
|---|---|---|
| Chạy đội AI employees | Multi-agent roster, per-agent workspace/model/skills | ✅ phù hợp |
| Provider Vilao/[OI] custom | `models.providers` + `api: "openai-completions"` | ✅ khớp, không cần key system thứ hai |
| Chat từ chatbot → agent | `chat.send` qua Gateway WS, role operator | ✅ adapter khả thi |
| Streaming tiến độ thực | `sessions.messages.subscribe` | ✅ |
| Cancel/stop | `chat.abort` / `sessions.abort` | ✅ |
| Idempotency | `idempotencyKey` trên `chat.send`, `sessions.create` | ✅ khớp queue AIBotManh |
| Budget/token control | OpenClaw **không có budget ledger theo project** như AIBotManh; usage qua `sessions.usage` | ⚠️ backend giữ budget authority (đã là ADR 002) |
| Approvals | RPC approvals family tồn tại | ⚠️ cần đọc chi tiết; AIBotManh giữ approval version-binding làm source of truth |
| Orchestration bounded loops | delegationMode chỉ là prompt guidance | ⚠️ vòng lặp/concurrency/budget phải do AIBotManh |
| Skills | SKILL.md + gating | ✅; skill riêng AIBotManh đặt được vào workspace |
| Memory | Per-agent SQLite + memory plugin; **không dùng làm primary knowledge** | ⚠️ theo ADR hiện tại |
| Scheduler | OpenClaw có cron/automation | ⚠️ AIBotManh giữ scheduler duy nhất (không nhân đôi) |
| Coding ([CC]/Codex) | ACP + native Codex plugin | ✅; C01 GitHub Actions giữ lại |
| Docker/VPS | Image chính thức, non-root node user, compose | ✅ Milestone 7 |
| Public exposure security | Loopback mặc định, fails closed, token auth | ✅ với cấu hình đúng |

**Kết luận kiến trúc:** OpenClaw đáp ứng yêu cầu làm nền tảng thực thi agent. AIBotManh giữ nguyên:
task/project/budget/approval/credential authority (ADR 002, ADR 005), queue durable, knowledge store.
OpenClaw là **execution runtime** điều khiển qua Gateway WS (role `operator`, loopback + token).
Không duplicate: provider keys, scheduler, approval, budget.

## 9. Rủi ro và việc chưa xác minh

1. **Chưa cài, chưa chạy PoC** — mọi kết luận runtime (handshake thật, `chat.send` thật, Vilao thật)
   phải chờ Milestone 2. Không có credential Vilao trên máy → test live model sẽ BLOCKED nếu thiếu.
2. RPC method cho models/approvals/nodes chưa đọc tên cụ thể — dùng `hello-ok.features.methods`
   khi PoC.
3. ACP permission modes chưa đọc — bắt buộc đọc `/tools/acp-agents-setup` trước khi bật ACP.
4. Exec approvals / sandbox chi tiết chưa đọc — bắt buộc đọc trước khi cho agent chạy tool.
5. OpenClaw phiên bản mới (2026.12.2) nhanh hơn pin R01 (2026.11.11) — PoC phải pin version cụ thể
   và ghi lại integrity hash khi cài.
6. Tranh chấp branch: yêu cầu nhánh riêng nhưng AGENTS.md cấm tự chuyển nhánh — cần owner xác nhận
   nhánh; hiện làm việc trên `main` như các phiên trước.

## 10. Kết quả Proof of Concept (2026-12-05)

Môi trường: macOS arm64, Node 24.19.0, không Docker. OpenClaw `2026.12.2` cài trong thư mục tạm
với HOME và npm cache cách ly; cài bằng `--ignore-scripts` (đã đọc trước `preinstall`/`postinstall`;
không chạy lifecycle script). OSV không trả advisory cho phiên bản này. Bằng chứng không chứa token:
[reports/openclaw-poc.json](reports/openclaw-poc.json).

| Bước | Kết quả thật |
|---|---|
| Gateway khởi động | `/healthz` 200, `/readyz` 200 sau ~19s; version 2026.12.2 (commit `8c9b2cb`) |
| WS không token | Bị từ chối `NOT_PAIRED` / `DEVICE_IDENTITY_REQUIRED` — fails closed |
| WS có token | `hello-ok`, protocol 4, role `operator`, `features.methods` liệt kê hơn 500 RPC |
| Agent | `agents.create` đòi `operator.admin`; tạo `poc-tester` thành công với `{name}` (id tự sinh) |
| Session | `sessions.create` trả key `agent:poc-tester:dashboard:<uuid>` |
| Chat dispatch | `chat.send` nhận `sessionKey/message/idempotencyKey/timeoutMs`, trả `runId`; `chat.abort` hủy được |
| Không có model | Run được nhận rồi transcript ghi "No model is configured…" — **không giả thành công** |
| Custom provider | `api: "openai-completions"`, `baseUrl`, `apiKey`, `request.allowPrivateNetwork` hoạt động với endpoint local |
| Fixture local | Trả lời `PONG (fixture)` được lưu trong `chat.history`; **là fixture có nhãn, không phải Vilao** |
| Context window | `contextWindow` quá nhỏ → "Context overflow"; tăng lên 200000 thì chạy |
| Tool catalog | `tools.effective` (cần `sessionKey`) trả catalog tool core |
| Tool call thật | **CHƯA XÁC MINH**: fixture trả `tool_calls` một lần nhưng transcript rỗng, chưa chứng minh thực thi tool |
| Vilao live | **BLOCKED**: không có base URL/key Vilao trong môi trường này |
| Docker/VPS | **BLOCKED**: máy không có Docker daemon |

Phát hiện bảo mật: Node 24.19.0 thấp hơn mức vá khuyến nghị 24.22.1+ (sự cố eMudhra 10/2026) —
production phải nâng Node trước khi triển khai. `agents.create`/`config.set` cần `operator.admin`,
nên adapter AIBotManh phải tách quyền quản trị (owner-only) khỏi dispatch runtime.
