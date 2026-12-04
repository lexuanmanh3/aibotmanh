# Personal AI OS — system blueprint
Status: target design, not implemented. Existing FastAPI/SQLite/HTML is a starter. Prefer modular monolith, one authoritative task database. OpenClaw, n8n and research frameworks are replaceable adapters; evaluate actual compatibility before adoption.

```mermaid
flowchart TD
 U[Owner / Zalo / Web Chat] --> API[Authenticated API]
 API --> M[AI Manager / Project and Goal Router]
 M --> Q[Durable task queue and scheduler]
 Q --> A[Agent workers]
 C[Project scoped context and skills] --> A
 A --> T[Allowlisted tools and research adapters]
 A --> E[QA and evaluation]
 E --> H[Human approval]
 H --> P[Authorized execution adapter]
 P --> R[Metrics and feedback]
 R --> L[Learning candidates]
 L --> K[Verified versioned knowledge]
 K --> C
 Q --> O[Event log and AI Office]
 A --> O
 P --> O
```

## Responsibilities
Manager resolves project, goal, required output, budget and permissions; asks if ambiguous; decomposes task DAG, not every message needs multiple agents. Research collects cited evidence, SEO analyzes site and competitors, Content drafts, Design creates assets, Developer proposes code in sandbox, QA independently checks criteria, Publishing executes exact approved artifact, Analytics measures, Learning proposes changes. Agent registry declares skills, tool allowlist, model, budget, input/output schema. Report and System jobs summarize and monitor. No separate service required per role.

## Data and execution
Project, memberships, goals, agents, tasks, runs, dependencies, artifacts/versions, approvals, evidence, memory candidates, verified rules, skill versions, experiments, cost ledger, events. Project ID enforced server-side on every retrieval and action. Use PostgreSQL + pgvector when justified; migrations and tests; private object storage/Drive for assets. Markdown for reviewed rules and skills, Git for reviewed code and non-sensitive config. Credentials via environment/secret store; no raw secrets to model. Context retrieval filters project first, then relevance, provenance, validity and token budget. Model router based on capabilities and cost; no hardcoded provider promises.

Task states: queued → running → review → approved → executing → succeeded; failure/retry/cancel/blocked paths; draft-only may terminate at approved. Persist checkpoint, worker lease, attempt ID, timeout, retry cap, idempotency key and evidence. Approval binds artifact hash, target, action, project, expiry; changes invalidate approval. Ambiguous external response must reconcile rather than blind retry. Atomic state transition and audit event. Queue and budget reservations survive restart. Dashboard reads these events, not invented percentages. Provide emergency pause and cancellation.

## Autonomous loop
Goal → scheduled/event-triggered observation → evidence → hypothesis → prioritized tasks → review → authorized execution → delayed metric measurement → lesson candidate → independent evaluation → versioned promotion. GSC, GA4, SERP, crawler and research adapters only claim real observations when connected. Separate hypotheses from confirmed facts. SEO experiments record baseline, comparison, confounders and rollback; never guarantee ranking. New skills are proposals tested in restricted sandbox, reviewed before installation. No self-granted permissions or unrestricted self-modifying production code.

## Interfaces
Web dashboard and Zalo adapter share authenticated backend. n8n executes approved workflows via signed requests; OpenClaw may run agents via adapter, not own competing state. Research adapter may use GPT Researcher/Tavily/Crawl4AI; use approved domains and SSRF safeguards, rate limits, provenance, prompt-injection isolation. WordPress/Facebook/Drive/GSC integrations require scoped credentials and explicit enablement. Missing credentials = blocked, not success.

## OpenClaw execution runtime (quyết định 2026-12-05)

OpenClaw được chọn làm execution runtime cho agent, điều khiển qua Gateway WebSocket loopback
(`127.0.0.1:18789`, role `operator`, token auth). Backend AIBotManh tiếp tục sở hữu project/task
state, credential, budget, approval và knowledge; OpenClaw sở hữu session, tool, skill, workspace và
streaming. Adapter phải map `runId` của OpenClaw vào job/task AIBotManh, giữ idempotency key và
không retry mù sau dispatch. Model provider cấu hình qua `models.providers` với `api:
"openai-completions"` cho Vilao/[OI]; key nằm trong env/credential store, không có hệ key thứ hai.

Quản trị agent (`agents.create/update`, `config.set`) cần `operator.admin` và chỉ owner AIBotManh
được gọi; dispatch chat dùng `operator.read/write`. Gateway không được expose công khai; một gateway
là một trust boundary. Sandbox mặc định tắt và workspace không phải hard sandbox, nên agent có
tool exec phải bật sandbox + tool allow/deny. Nghiên cứu, PoC và giới hạn tại
[OPENCLAW_RESEARCH](OPENCLAW_RESEARCH.md); hợp đồng adapter/lộ trình tại
[OPENCLAW_INTEGRATION](OPENCLAW_INTEGRATION.md).
