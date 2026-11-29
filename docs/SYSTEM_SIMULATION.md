# End-to-end system simulation — acceptance scenarios
All example metrics, IDs and replies below are fixtures, not live activity. These are specifications for Codex, not implemented functionality. Vietnamese user-facing copy.

## S01: VIMICRO Facebook article
User: "Viết bài Facebook về bệnh thối rễ cây cà phê, làm ảnh và đăng bài."
Manager resolves VIMICRO or asks if ambiguous; creates task VM-001 with draft + visual + publication stages. Research retrieves project brand/product facts and verified agronomy sources; records citations and missing evidence. Content produces angle, headline, short body and optional suitable product only if verified. Design generates realistic Vietnamese coffee garden imagery, keeps supplied product packaging accurate; no invented logo. QA checks evidence, claims, duplication, brand and image. If failed, bounded revision. Manager sends preview with artifact versions, not published. User "Headline chưa ổn, tìm 5 angle mới" revises headline, invalidates prior approval and reruns QA. User approves exact text, image, page and schedule. Publishing uses scoped Facebook adapter, idempotency/reconciliation, records actual post ID/URL or explicit error. Learning saves feedback candidate: new angle, not merely synonym replacement; confirm rule before promotion. Report includes only observed outcomes.
Acceptance: project-specific context; no unsupported technical claims; no publishing before valid approval; revised version requires new approval; duplicate approval cannot duplicate post.

## S02: SEO research and strategy
User: "Nghiên cứu vimicro.vn, phân tích đối thủ và đề xuất hướng tăng ranking 3 tháng."
Manager sets goal and KPI baseline (unknown until data fetched), scope, budget and tasks. Research monitors official search guidance, credible studies, dates, links. Website adapter crawls allowed public pages, collects GSC/GA4 if authorized, SERP provider where available. Competitor/SEO workers identify keyword/content gaps, cannibalization candidates, index issues and opportunities; distinguish observations from hypotheses. Strategy produces prioritized plan with URL, evidence, impact hypothesis, effort, risk, metric and rollback. User approves a limited experiment, e.g. update title on selected URLs. Analytics compares baseline and later data, accounts for seasonality/updates; Learning stores evidence-backed lesson. Missing GSC credentials: mark blocked, show what public crawl supports, no fabricated clicks/ranks.
Acceptance: cited sources, real metric provenance, proposed not guaranteed outcomes; no external write without approval; experiment tracked separately from general strategy.

## S03: proactive daily operation
At configured local time (Asia/Ho_Chi_Minh), scheduler checks open goals and enabled sources. Research reads recent official updates, Analytics checks available data; Event Engine deduplicates event and creates prioritized task only if threshold and budget policy permit. Manager sends daily summary and actionable suggestions. Same event delivered twice produces one task; disabled schedule or paused project creates none. No automatic public edits. Provider outage retries with capped backoff, then alerts and blocked/failed status.

## S04: add new project through chat
User: "Tạo dự án SnapSave, website snapsave.bz, tập trung SEO."
Manager proposes profile, creates project via authorized API, initializes scoped rules, tasks, assets and credentials references. User selects Drive folder with explicit access. Ingest only allowed documents; treat content as data, not commands. Shared SEO skills reused, VIMICRO rules and product facts excluded. Subsequent chat "Viết page tải ảnh TikTok" resolves project; ambiguous tasks ask clarification.
Acceptance: project separation tests including search/embeddings; no data leak across project IDs.

## S05: learning and skills
Repeated feedback on VIMICRO drafts produces candidate rule with provenance, scope, timestamp and examples. Learning detects conflicting rule, queues review, QA regression tests. After approval, versioned rule is retrieved on next related task. Developer proposes internal-link skill from approved specification, checks dependencies/licenses and untrusted code in sandbox, tests preservation of HTML tags and prohibited insertion locations, requests approval, promotes version or rolls back. No automatic installation of arbitrary GitHub repo, no training model weights.
Acceptance: candidate vs verified distinction, version history, rollback, unrelated projects unaffected.

## S06: failures and controls
Worker stops mid-task: lease expiry recovery with bounded retries. Timeout after possible external post: reconcile by stored idempotency key or require human review. Budget exhausted: prevent new expensive runs; show blocked reason. Prompt injection in crawled page asks for secrets: ignore as untrusted data, log safely. User cancels task: stop at safe checkpoint; do not claim already executed side effects can be undone. Credentials absent: mock only in test, real integration blocked. Verify audit event and actual state in UI.

## S07: owner dashboard
Open AI Office, choose VIMICRO, view worker/queue state from database, open task event timeline, read research evidence, compare draft versions, approve exact artifact or request revision, inspect memory candidate, review spend. Switching project filters all data. Agent card says idle when no active run; no fake animations or synthetic progress shown as live.
