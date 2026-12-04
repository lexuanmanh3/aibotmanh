# OPENCLAW_INTEGRATION — Kiến trúc tích hợp AIBotManh ↔ OpenClaw

Trạng thái: **Milestone 1 (research) hoàn tất; Milestone 2 (PoC) hoàn tất phần chạy được, Vilao live BLOCKED.**
Milestone 3+ (adapter, UI, orchestration) chưa triển khai. Không có endpoint hay method nào dưới đây
được gọi là "đã chạy" trừ khi ghi rõ trong [OPENCLAW_RESEARCH §10](OPENCLAW_RESEARCH.md#10-kết-quả-proof-of-concept-2026-12-05).

## 1. Quyết định kiến trúc

```
┌──────────────────────────────────────────────┐
│ AIBotManh (FastAPI + SQLite)                 │
│  Auth/owner token · projects · tasks · queue │
│  budget ledger · approvals · knowledge       │
│  credential store (env, hash-only)           │
└───────────────┬──────────────────────────────┘
                │ OpenClaw adapter (operator WS, loopback + token)
┌───────────────▼──────────────────────────────┐
│ OpenClaw Gateway 127.0.0.1:18789             │
│  agents · sessions · tools · skills · memory │
│  ACP → Claude Code / Codex (khi bật)         │
└───────────────┬──────────────────────────────┘
        ┌───────┴────────┬──────────────┬───────────────┐
   Vilao/[OI]     OpenAI/Anthropic   Gemini      local fixture
  (custom provider)  (built-in)     (built-in)   (chỉ test)
```

- **Backend AIBotManh vẫn là nguồn quyền lực** cho task state, project scope, credential, budget,
  approval, evidence (giữ ADR 002/005). OpenClaw không được ghi trực tiếp vào DB của AIBotManh.
- OpenClaw là **execution runtime** cho agent: phiên, tool, skill, workspace, streaming, cancel.
- Mọi kết nối Gateway dùng **loopback + token**; adapter chạy cùng host với Gateway (sidecar/container
  network nội bộ trên VPS). Không expose cổng 18789 ra Internet.
- Một Gateway = một trust boundary; người dùng không tin nhau phải tách Gateway/OS user.

## 2. Mapping module hiện có

| AIBotManh hiện có | Sau tích hợp |
|---|---|
| `tasks.py` route theo keyword | Giữ; thêm bước "agent dispatch" khi OpenClaw bật |
| `queue.py` durable queue + lease | Giữ làm nguồn dispatch; OpenClaw runId là external ref |
| `providers.py` (Chat Completions) | Giữ cho Chat Mode trực tiếp; model catalog đồng bộ sang OpenClaw cho Agent Mode |
| `policy.py` budget/approval | Giữ; budget chặn trước `chat.send`, usage lấy từ `chat.history.usage` + `sessions.usage` |
| `coding.py` GitHub Actions | Giữ; là đường coding chính. ACP là lựa chọn bổ sung sau |
| `chat.py` | Chat Mode giữ provider trực tiếp; Agent Mode đi qua adapter |
| `knowledge.py` | Giữ là nguồn tri thức xác nhận; OpenClaw memory không phải primary store |
| Scheduler | AIBotManh giữ duy nhất; không bật cron trùng trong OpenClaw |

## 3. Hợp đồng adapter (Milestone 3 — chưa code)

Module đề xuất: `aibotmanh/openclaw.py`, cấu hình `OPENCLAW_*` trong `.env` (không commit).

Input: `project_id`, `agent_id` (map sang OpenClaw agent), `session_key` (nullable), `message`,
`idempotency_key` (bắt buộc, từ job/task), `timeout_ms`, budget reservation, allowed tools.

Luồng:
1. Kiểm owner/project scope, budget reservation, tool policy **trước** khi mở WS.
2. Kết nối `ws://127.0.0.1:18789`, `connect` role `operator`, scopes `operator.read` +
   `operator.write` (admin chỉ trong luồng quản trị owner-only).
3. `sessions.create` (lần đầu, kèm `idempotencyKey`) hoặc `sessions.resolve`/`sessions.describe`.
4. `sessions.messages.subscribe` để nhận event; `chat.send` với `idempotencyKey`, lưu `runId` vào
   task/job trước khi chờ.
5. Ghi event sanitize vào task timeline; usage lấy từ transcript/history, unknown giữ unknown.
6. `chat.abort`/`sessions.abort` khi cancel; nếu timeout sau khi đã dispatch → `ambiguous_after_dispatch`,
   không blind retry.
7. Đóng WS; không giữ transaction DB trong lúc chờ mạng.

Output: `status`, `run_id`, `session_key`, transcript ref, usage actual/unknown, tool events đã redact,
error code (ánh xạ `INVALID_REQUEST`/`FORBIDDEN`/`UNAVAILABLE`/timeout → taxonomy hiện có).

Ràng buộc:
- Không log token; token chỉ đọc từ env, không trả qua API/UI.
- Không đưa nội dung web/memory/model vào shell; tool policy nằm ngoài model.
- `gateway-client` + `mode: backend` chỉ dùng khi kết nối loopback bằng shared token — đúng mô hình
  triển khai; mọi kết nối non-loopback phải dùng auth + device identity.
- Runtime Python cần WebSocket client. Chưa thêm dependency: phải review license/version/hash của
  `websockets` (hoặc implement client tối thiểu) trước khi code — **chưa làm**.

## 4. Đồng bộ cấu hình AI (không tạo hệ key thứ hai)

- Credential vẫn nằm trong credential store của AIBotManh (env per project).
- Khi owner bật OpenClaw: adapter sinh/cập nhật `openclaw.json` với
  `models.providers.<slug>` (`api: "openai-completions"`, `baseUrl`, `apiKey: "${ENV_NAME}"`),
  `agents.entries.<id>.model`, `agents.defaults.model`.
- Secret không ghi plaintext vào file cấu hình; process OpenClaw nhận env qua hệ điều hành/secret
  store. Ghi đè cấu hình phải idempotent và có backup file trước khi ghi.
- Không tự đổi provider/fallback gây phát sinh chi phí; fallback chỉ khi owner cấu hình rõ.

## 5. Lộ trình

| Milestone | Nội dung | Trạng thái |
|---|---|---|
| 1 | Audit + research + quyết định kiến trúc + tài liệu | ✅ hoàn tất |
| 2 | PoC cài đặt, Gateway, token, agent, chat, fixture; Vilao live | ✅ phần chạy được; Vilao/Docker BLOCKED |
| 3 | Adapter `openclaw.py` + API owner-only + test + Chat/Agent Mode dispatch | ⬜ chưa bắt đầu |
| 4 | Quản lý AI employees (agents CRUD qua `agents.*`, cần admin scope), UI | ⬜ |
| 5 | Orchestration Manager, bounded loop/budget, skills UI | ⬜ |
| 6 | ACP cho Claude Code/Codex (đọc permission modes trước), giữ C01 GitHub Actions | ⬜ |
| 7 | Docker/VPS, backup/restore, monitoring, tài liệu vận hành | ⬜ |

## 6. Điều kiện trước khi bật production

1. Nâng Node lên ≥ 24.22.1 (hoặc 26.12.1+) — cảnh báo bảo mật eMudhra đã quan sát.
2. Pin image/tag OpenClaw cụ thể + ghi digest; không dùng `latest`.
3. Gateway chỉ bind loopback/private network; token ≥ 24 ký tự; firewall `DOCKER-USER` nếu VPS.
4. Chạy non-root; volume state riêng; read-only root nếu dùng container.
5. Sandbox bật cho agent có tool exec; tool allow/deny theo agent; exec approvals review.
6. Đọc kỹ `/tools/acp-agents-setup`, `/gateway/security/tool-permissions`, `/tools/exec-approvals`
   trước khi mở ACP/exec.
7. Backup/restore state volume đã diễn tập; exit code 78 không tự xóa state.
8. Test live Vilao (chat, tool calling, streaming, usage, lỗi auth) — hiện BLOCKED vì thiếu credential.

## 7. Việc chưa làm (khai báo trung thực)

- Chưa có adapter/API/UI nào trong AIBotManh gọi OpenClaw.
- Chưa xác minh tool execution end-to-end.
- Chưa kiểm Vilao, Claude Code ACP, Codex, skills cài đặt, browser tool.
- Chưa có Docker/VPS thật.
