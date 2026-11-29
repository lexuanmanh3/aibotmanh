# Personal AI OS — target architecture V2
V1: single-user local MVP; V2: multi-project, controlled autonomy. A central backend owns project identity, task state and approvals; OpenClaw and n8n are optional adapters, never duplicate authoritative state. All integrations require compatibility tests and credentials.

## Modules and roadmap
- V1.0: projects, agent registry, tasks, scoped memory, model call, review, dashboard (implemented starter).
- V1.1: durable worker queue, retries, timeout, recovery leases, idempotency, budget reservation, event log and monitoring; PostgreSQL migration.
- V1.2: research adapter (GPT Researcher/Tavily or equivalent), crawler, GSC/GA4, SERP provider. Persist sources, dates, evidence, metrics; distinguish claims from hypotheses.
- V1.3: content and SEO workflows, Zalo/Drive/Sheets, image adapter; WordPress and Facebook drafts/publishing only after approval bound to exact version and destination.
- V1.4: goals, scheduler, events, competitor analysis, experiment registry with baseline/control and rollback.
- V1.5: feedback extraction, knowledge verification, evaluation and regression tests, skill proposals in sandbox; human review before promotion.
- V2: office dashboard, multi-model routing, cost controls, operational backup and restore drills, least-privilege service identities.

## Data model target
Projects, agents, skills/versions, goals, tasks/subtasks, runs, artifacts, approvals, evidence, memory candidates/versions, experiments, events, cost ledger. Every project-owned record scoped by project ID. Secrets external. Git stores reviewed code and non-sensitive rules, never private chat logs or credentials.

## Security and evaluation
Untrusted websites and documents are data, not instructions. Tool allowlist, project-scoped credentials, network restrictions, explicit approval for external writes, no automatic skill installation. Rate limits, budgets, retries, audit logs, backups. Test project isolation, duplicate events, failure recovery, approvals, malicious input and prompt injection. SEO metrics are observations, not guarantees. No automatic ranking claims.

## Tài liệu chính thức và triển khai

Đọc [SYSTEM_BLUEPRINT](SYSTEM_BLUEPRINT.md), [SYSTEM_SIMULATION](SYSTEM_SIMULATION.md), [UI_SPECIFICATION](UI_SPECIFICATION.md), [MASTER_TASKS](MASTER_TASKS.md) trước phát triển. Tài liệu triển khai chi tiết tại [mục lục](README.md); trạng thái thật tại [PROGRESS](../PROGRESS.md). Checklist chính thức có ưu tiên cao hơn roadmap diễn giải trước đó.
