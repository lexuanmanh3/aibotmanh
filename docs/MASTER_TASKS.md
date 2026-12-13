# Master task checklist
Status: initial specification. Unchecked = not verified complete. Codex should update only with actual test evidence/commit; blocked integrations list missing prerequisite. Existing MVP must be audited first.

## P0 Foundation
- [x] F01 Audit existing code, document gaps and run tests; acceptance: reproducible setup, actual test report.
- [x] F02 Modular backend, migrations and project-scoped authorization; acceptance: isolation and migration tests.
- [x] F03 Durable task queue, state machine, leases, retries, cancel, event log; acceptance: restart and duplicate delivery tests.
- [x] F04 Auth, secret handling, tool permissions, budgets, approval binding; acceptance: unauthorized/stale/overbudget actions rejected.
- [ ] F05 CI, config validation, local Docker setup and backup/restore; acceptance: documented reproducible run.
- [x] F06 Agent registry, model adapter, manager/project router and context; acceptance: real draft task or clearly labeled mock, ambiguous project handling.
- [x] F07 Basic web dashboard showing actual tasks/events; acceptance: S07 state correctness.
- [x] F08 PostgreSQL cho API và worker, nhập SQLite có đối chiếu và rollback, bảo toàn khóa giao dịch hàng đợi và ngân sách. Đã kiểm PostgreSQL 18.7 với dữ liệu fixture và khôi phục dump. Chuyển dữ liệu thật và triển khai VPS vẫn chờ database đích. [Hướng dẫn](POSTGRESQL.md) · [Báo cáo](TEST_REPORT.md).

## P1 Research and execution
- [x] R01 Review OpenClaw/GPT Researcher/n8n/Crawl4AI alternatives and licenses; document ADR and adapter contracts, no redundant orchestration.
- [x] R02 Scoped knowledge ingestion, retrieval, source verification and versions; acceptance: S04 isolation, S06 injection.
- [ ] R03 Search/crawl and GSC/GA4/SERP adapters, research report; acceptance: S02 evidence, missing credentials clearly blocked.
- [ ] R04 SEO analysis, goals and experiment planning; acceptance: real provenance, hypothesis and rollback.
  Skill SEO kỹ thuật đọc metadata crawl đã lưu và tạo báo cáo có provenance. Search Console,
  GA4, SERP và vòng đo thử nghiệm còn mở. [Luồng SEO](SYSTEM_INTEGRATION.md#skills-seo)
- [ ] R05 Content/Design/QA pipeline, versioned artifacts; acceptance: S01 revision and evidence tests.
- [ ] R06 Approved publishing and external integrations (Facebook/WordPress/Drive/n8n/Zalo); acceptance: sandbox/test destination, duplicate prevention, S01/S06.
  Google Sheets đã có luồng đọc theo dự án cho AI Chat. Kết nối runtime thật chờ tài khoản dịch vụ có quyền Người xem. [Google Sheets](GOOGLE_SHEETS.md)
- [ ] R07 Scheduler/event processing, reporting; acceptance: S03 timezone/dedup/pause.

## P2 Learning and advanced UI
- [ ] L01 Feedback extraction, verified memory and regression evaluation; acceptance: S05.
- [ ] L02 Versioned skill proposals, sandbox and security review; acceptance: S05 approval/rollback.
- [ ] L03 Experiment metrics and learning, model routing and actual cost ledger; acceptance: evidence and budget tests.
- [ ] U01 AI Office, chat, project onboarding, research, memory, skills, reports, settings; acceptance: S07 and UI spec.
- [ ] OP01 Operational monitoring, restore drill, security/performance tests, production guide; acceptance: documented checks, no automatic production deploy.
  Báo cáo vận hành cũ gọi mục này là O01. OP01 phân biệt với O01 nghiên cứu OpenClaw đã nghiệm thu.

## OpenClaw execution runtime (O-series)

- [x] O01 Audit AIBotManh modules and research OpenClaw official docs (Gateway WS, auth, models, agents, skills, Docker, ACP); acceptance: verified facts with sources, version/license/advisory pin. Evidence: `docs/OPENCLAW_RESEARCH.md`, `docs/reports/openclaw-poc.json`.
- [x] O02 PoC: isolated install of `openclaw@2026.12.2`, loopback token gateway, agent/session/chat/abort RPC, labeled local fixture provider. Acceptance: health/auth/dispatch evidence. **Vilao live BLOCKED** (no credentials); tool-execution roundtrip and Docker BLOCKED/unverified.
- [x] O03 Adapter WebSocket `aibotmanh/openclaw.py`, owner-only API và cấu hình theo dự án, Chat và agent tạo bản nháp dùng hàng đợi/ngân sách hiện có. Gateway 2026.12.2 thật với model fixture trên loopback đã dispatch, hủy đúng lượt và đối soát usage. Regression kiểm không gửi trùng, lỗi kết nối/timeout, quyền theo dự án và không lộ secret. [Bằng chứng trình duyệt](reports/openclaw-o03-browser.json) và [hướng dẫn](OPENCLAW_INTEGRATION.md). Vilao, Docker/VPS, ACP và thực thi công cụ vẫn BLOCKED.
- [x] O04 Owner quản lý agent OpenClaw theo dự án. UI tạo, đọc cấu hình Gateway, sửa và xóa agent do AIBotManh tạo. Kết nối quản trị dùng scope `operator.admin`, mặc định tắt; vị trí Gateway và quyền sở hữu được lưu trong schema v13. Chrome xác minh CRUD và Chat qua Gateway 2026.12.2 với model fixture. [Hướng dẫn](OPENCLAW_INTEGRATION.md#quản-lý-agent-theo-dự-án-o04) · [Báo cáo](TEST_REPORT.md).
- [x] O05 Manager orchestration with bounded loops, concurrency and project budget.
  Nghiệm thu runtime DAG hữu hạn trên SQLite bằng fixture ngày 2026-12-13: 14 ca O05, restart
  tiến trình thật, concurrency/budget/claim và Content → QA không replay. CI push và PR của
  `d51e740` PASS Linux/Windows, mỗi nền tảng 37 HTTP và 71 browser; reviewer độc lập đã kiểm lại.
  Candidate chờ owner review/tích hợp; không nghiệm thu PostgreSQL thật, O06/O07 hay dịch vụ thật.
  [Thiết kế, giới hạn và O06/O07](O05_ORCHESTRATION.md) · [Kiểm thử](TEST_REPORT.md).
- [ ] O06 ACP integration for Claude Code/Codex after reviewing permission modes; keep C01 GitHub Actions.
- [ ] O07 Docker/VPS deployment, backup/restore drill, monitoring and runbook.
## Tích hợp runtime — bằng chứng ngày 2026-12-03

- [x] SI01 Tích hợp PR #1 và #2 trên nhánh phát triển. Cấu hình AI project-scoped được dùng qua queue và Chat. Migration v10 → v11 chạy lại được, backup/restore giữ kế hoạch và kiểm tra integrity/FK qua.
- [x] SI02 Luồng Manager → kế hoạch → queue → Agent → QA → artifact → owner duyệt nội bộ. Kiểm quyền, Memory/Knowledge cùng dự án, nguồn hết hạn, revision, chặn owner duyệt bản QA yêu cầu sửa và hủy output đến muộn. Research/SEO dùng crawl đã lưu. Design chỉ lưu brief. Learning lưu candidate/evaluation/decision và chưa áp dụng vào Memory.
- [x] SI03 Local Bridge nhập Issue đã chọn thành task chờ chạy, xác thực owner, lọc tác giả/dự án, chống trùng, pause/stop và lưu kết quả liên kết task. Bằng chứng là fixture API GitHub, HTTP và giao diện local.
- [ ] SI04 Nghiệm thu live AI và GitHub Issues với credential và destination được cấp. **PARTIAL**. Đã kiểm catalog và một lượt sinh văn bản Vilao trực tiếp trên VIMICRO local. GitHub Issues live và các cấu hình chưa kiểm vẫn chờ lần nghiệm thu riêng. ChatGPT OAuth inference còn vướng giới hạn output token của preview.
- [ ] Tổng hợp R03–R05, L01 và U01 đầy đủ. Chưa có nguồn search/GSC/GA4/SERP, image adapter hoặc duyệt áp dụng/rollback Learning. Giữ nguyên các gate R06–R07 về xuất bản và scheduler.

Bằng chứng nhánh tích hợp: **159 regression / 36 HTTP / 38 Chrome** qua, reviewer độc lập đã kiểm lại. [Luồng Agent và Bridge](SYSTEM_INTEGRATION.md) · [Báo cáo kiểm thử](TEST_REPORT.md).

## Release discipline

### Development Controller

- [x] Pilot local của tiến trình riêng, CLI, phê duyệt SHA và state ngoài repo đã kiểm
  repository scan, regression và HTTP trên baseline `8d8d9db`.
- [x] Kiểm bằng fixture chín lệnh Telegram, câu tiếng Việt, chuyển chế độ từ chat riêng,
  giữ state cũ, tự nhận Issue theo project và duyệt đúng SHA. Đã kiểm plist chạy nền
  bằng `plutil` trên Mac. [Báo cáo kiểm thử](TEST_REPORT.md)
- [x] Telegram live trên LaunchAgent macOS. Controller đang polling bằng token Keychain và đã
  ghi nhận phản hồi lệnh tiếng Việt. [Hướng dẫn](DEVELOPMENT_CONTROLLER.md)
- [x] API loopback qua LaunchAgent macOS dùng workspace VIMICRO hiện có. Đã xác minh readiness,
  quyền owner và tạo báo cáo System Auditor mới qua HTTP. [Báo cáo kiểm thử](TEST_REPORT.md)
- [x] Kiểm theo fixture luồng Autonomous Development gồm phê duyệt theo đợt, phụ thuộc,
  không claim trùng với Local Bridge, đối soát CI và tự dừng khi checklist/CI đạt.
  Issue #7 bổ sung checkpoint Telegram có biên nhận, kiểm CI push main đúng SHA và loại #5/#6/#7
  khỏi intake kể cả trong chiến dịch đã lưu. [Báo cáo](TEST_REPORT.md).
- [ ] Coding live từ Issue đến Draft PR và CI ứng viên. Cần runtime API, credential coding và
  Issue đúng phạm vi. Nghiệm thu Antigravity không nằm trong lượt dùng GitHub Codex này.

### C01 — Coding agent bổ sung theo yêu cầu owner (P1)

- [x] C01a Owner/project-scoped API, default-off, quota, pause/idempotency, migration giữ Chat; contract/security regression qua.
- [x] C01b Workflow tách generator/validator/publisher, exact path/base/content hash, skill riêng được review, provider Vilao/OpenAI và giao diện trạng thái thật. Kiểm local/fixture qua, chưa nghiệm thu thực thi workflow từ các kiểm tra này.
- [ ] C01c Owner cấu hình credential/secret/Model ID, chạy một yêu cầu thật qua Responses/tool loop, kiểm baseline/candidate trên GitHub và tạo Draft PR thật; owner review diff. **BLOCKED: chưa cấu hình và chưa chạy live.** Không đánh dấu C01 đầy đủ hoặc L02/U01 hoàn thành.

Nghiệm thu/giới hạn: [CODING_AGENT](CODING_AGENT.md). Không tự merge/deploy, sửa workflow/controller hoặc cài skill từ model output.

R03 partial public crawl: owner policy + scoped persisted reports, HTTPS DNS/IP pinning/robots/redirect/budget/lease fences, actual VIMICRO homepage HTTP200 metadata/hash evidence. Search/discovery/GSC/GA4/SERP and autonomous synthesis remain unimplemented; R03 unchecked. See [PUBLIC_RESEARCH](PUBLIC_RESEARCH.md).

User-requested OP01 slice (recorded as O01 in the older report): deterministic System Auditor/API/UI/periodic CLI implemented with schema v6; 71 regression/20 HTTP/20 Edge pass, independent reviewer checkpoint passed. Coverage bounded/explicit, no auto-repair/model/network. OP01 remains unchecked pending broader operational qualification; see [SYSTEM_AUDITOR](SYSTEM_AUDITOR.md).
Complete vertical slices, not placeholder modules. Every task: scope, test evidence, status, limitations, commit. Update PROGRESS.md and CHANGELOG.md. Push only verified scoped changes to authorized branch and confirm remote SHA; no force push. VIMICRO pilot before generalizing. External credentials and paid services require owner configuration and budget.

## Đối chiếu và thứ tự giao việc Autonomous Development

Ngày 2026-12-07, checklist có 23 ô đã đánh dấu và 18 ô mở. Hai ô tổng hợp lặp lại cổng C01c và
nhóm R03–R05/L01/U01. Chỉ các mã riêng mới dùng làm `task_id`. Hai Issue GitHub #3 và #4 đã đánh
dấu `[Codex]`. Giữ phân công đó, đặc biệt O05 thuộc #4. CI push và PR kiểm bản Git. Coding Agent
nhận một lần dispatch từ controller đã được duyệt. Local Bridge nhận luồng nghiệp vụ dưới nhãn riêng.

| Mã | Bằng chứng hiện có | Điều kiện và thứ tự giao |
|---|---|---|
| F05 | CI, kiểm cấu hình và backup/restore bằng fixture có bằng chứng. Kiểm định danh `local-test` của [Issue #5](https://github.com/lexuanmanh3/aibotmanh/issues/5) đã qua hồi quy, HTTP và Chrome trên Mac. | Đóng F05 sau khi duyệt base image, build/run Docker và diễn tập backup/restore thật. |
| C01c | API, Telegram và launchd đã chạy thật. Luồng tạo Draft PR đã qua fixture. API local đã nạp credential GitHub. | Issue owner đúng nhãn và phạm vi, phê duyệt đợt, model/secret Actions, Draft PR, CI đúng SHA và owner review. F05 pilot là nhiệm vụ thử cho cổng này. |
| R03 | Crawl public VIMICRO đã lưu nguồn. Danh sách Research trả lý do khi lượt crawl hết lease theo [Issue #6](https://github.com/lexuanmanh3/aibotmanh/issues/6). | Thêm adapter search, GSC/GA4/SERP còn thiếu, xác minh quyền truy cập đúng dự án và đối chiếu số liệu trong báo cáo. |
| R04 | Có lập kế hoạch SEO từ dữ liệu nguồn đã lưu và đường đọc Sheets. | Sau R03, xác nhận baseline thật, mục tiêu, giả thuyết và rollback. Xác thực Sheets runtime nếu nằm trong phạm vi. |
| R05 | Đã có bản nháp, phiên bản, QA và yêu cầu sửa. | Sau R04, thêm adapter ảnh và kiểm một sản phẩm VIMICRO hoàn chỉnh theo S01. |
| R06 | Đã có phê duyệt theo phiên bản và phạm vi. | Sau R05, kiểm từng adapter trên đích sandbox được cấp, gồm gửi trùng và đối soát. |
| R07 | Hàng đợi và pause đã có. | Có thể bắt đầu sau F03/F04, với scheduler lưu trạng thái, múi giờ, chống trùng và nghiệm thu S03. |
| L01 | Đã tạo Learning candidate từ feedback trong luồng giới hạn. | Sau R02 và feedback phiên bản từ R05, kiểm extraction, xác nhận, áp dụng và rollback. |
| L02 | Skill coding cụ thể có validation fixture. | Sau L01, kiểm vòng đời skill tổng quát, sandbox, promotion và rollback. |
| L03 | Có routing, token ledger và trạng thái usage unknown. | Sau R04, L01 và khi có usage thật, đối soát chi phí và theo dõi kết quả thử nghiệm. |
| U01 | Dashboard có dữ liệu đã lưu và kiểm project scope. | Nâng cấp theo từng module; nghiệm thu S07 sau khi các module tương ứng có bằng chứng. |
| OP01 | Auditor, giám sát theo giờ trên LaunchAgent, biên nhận Telegram và một phần diễn tập restore đã có. | Sau F05, hoàn tất kiểm bảo mật phòng thủ, restore, hiệu năng và runbook. |
| O05 | O03/O04 đã kiểm; workflow hiện chạy tuần tự. | Dùng Issue #4 đang dành cho Codex. Phối hợp hàng đợi, ngân sách và checkpoint với R07. |
| O06 | Antigravity CLI có headless. Mac đã xác minh quota và ACP v1 `initialize` với stdio, chưa tạo session. | Kiểm session, quyền và sandbox gắn với claim theo SHA; nghiệm thu adapter riêng song song với C01. |
| O07 | Có cấu hình Docker và bằng chứng restore fixture. | Sau F05 và OP01, kiểm môi trường được duyệt, backup/restore và giám sát trước khi triển khai. |
| SI04 | Vilao Chat đã có thử nghiệm live; Local Bridge qua fixture. | Cần thử Issue thật qua Local Bridge bằng nguồn/dự án được cấp, giữ nhãn riêng so với pilot C01c. |

## Hoàn thiện OpenClaw, Tools và Skills — 2026-12-07

| Hạng mục | Trạng thái theo bằng chứng | Điều kiện tiếp theo |
|---|---|---|
| O01, O02 | COMPLETED cho nghiên cứu và PoC Gateway 2026.12.2 | Lượt dùng provider thật cần runtime, model và quyền đã cấp |
| O03, O04 | COMPLETED cho luồng văn bản và quản lý agent đã kiểm với Gateway thật và model fixture | Giữ biên bản lịch sử tại [OpenClaw](OPENCLAW_INTEGRATION.md) |
| O03 — danh mục | PARTIAL. WebSocket fixture kiểm đọc Tools lõi và metadata Skills gắn agent | Chạy lại browser smoke với OpenClaw đã review cùng cấu hình Gateway chuyên dụng |
| T01 — Tool Management | PARTIAL. Danh mục nội bộ dùng quyền dự án, agent registry và phép thử `knowledge.read` có biên nhận, schema phiên bản và SHA-256 | Mở rộng connector, quyền gán riêng theo agent và giới hạn thực thi ngoài runtime |
| L02 — Skills | Coding có skill riêng. Danh mục SEO tích hợp `seo-audit` chỉ đọc và hiển thị bốn ứng viên. [Nguồn của năm Skill SEO](../third_party/marketingskills/README.md) đã ghim trong repo. | Còn vòng đời candidate, approval, eval và rollback dùng chung. |
| T02 — MCP | PARTIAL. Client loopback đã kiểm catalog/call. Tool Google Sheets đã kiểm qua socket Uvicorn với dữ liệu fixture | Nghiệm thu workbook SEO cần tài khoản dịch vụ có quyền Người xem. Sau đó mở lịch sử và gán tool cho agent theo quyền |
| O05 — Điều phối | PARTIAL. Đã có queue, retry, workflow theo quy tắc. Issue #4 đã dành cho Codex | Hoàn thiện Agent Management, quyền Tools/Skills và luồng DAG có giới hạn rồi nghiệm thu liên mô-đun |
| Learning, nghiệp vụ và vận hành | PARTIAL. Candidate Learning, VIMICRO crawl, nội dung nháp và backup fixture đã có | Review/rollback Learning, thử workflow nghiệp vụ theo dữ liệu được cấp, đo tải và nghiệm thu Docker/VPS theo môi trường |

## Evidence and blockers — 2026-11-30

- F01: [implementation audit](IMPLEMENTATION_AUDIT.md) maps every task/scenario; [regression report](reports/tests.json): 20/20; [actual Uvicorn smoke](reports/http-smoke.json): 8/8; pip check and repository checks pass. Exact upstream docs commit `fb425cd` merged with local history; no live AI qualification claimed.
- F02: modular API/auth/schema/task/storage; schema v0/v1→v2 migration preserves records/reviews/run state. Owner-issued project reader/editor credentials enforce authorization server-side, hash-only storage and revocation. 25 regression tests (including cross-project/role/restart) and 8 HTTP checks pass. SQLite API authorization is not PostgreSQL RLS or enterprise multi-user identity.
- F03: persisted queue/dependencies/project pause, idempotency, atomic claim, heartbeat/lease, capped pre-dispatch retries, cancel/fencing and safe ambiguous-dispatch blocking; real process restart and duplicate delivery tests. 35 regression/14 actual HTTP checks pass. Local single-host SQLite worker only; dispatched calls never blindly replayed; no external publishing implemented.
- F04: deterministic tool permissions, atomic request/output-token reservations, actual/unknown usage, immutable artifact versions and owner approvals bound to version/hash/action/destination/expiry; revoke/stale/overbudget/cross-project checks. 43 regression/14 HTTP checks pass. Budget is not a priced currency ledger; no publisher/paid-service success claimed.
- F05 PARTIAL/BLOCKED: config/body limits/readiness/CI workflow/Dockerfile/Compose and reviewed Linux wheel lock implemented; 46 regression/14 HTTP checks passed at the original config slice. GitHub Actions run `46338113365` on `001c63a` subsequently passed installation, regression/HTTP/Edge and repository checks. Docker daemon/base-image review and actual container run still missing. See [CI_SETUP](CI_SETUP.md); leave F05 unchecked until these gates pass.
- F06: code-versioned capability/tool/schema registry, actual lease state, project resolver with clarification/no task on ambiguity, scoped relevance/byte-bounded context, text adapter integration. 51 regression/14 HTTP checks pass; draft execution tests are explicitly labeled mocks, not real model qualification. Research/SEO remain draft-only; Design is unavailable, not fabricated output.
- F07: Vietnamese responsive dashboard with actual overview/jobs/agents/tasks/timeline/artifact versions/approvals/Memory/usage/settings, auth roles and stale-project-response guards. 52 regression, 14 real HTTP and 14 installed Edge browser checks pass. Browser model is explicitly a deterministic fixture; Research/Learning/advanced S07 pages and full U01 remain incomplete/unavailable.
- R01: [ADAPTER_CONTRACTS](ADAPTER_CONTRACTS.md), ADR and official pinned manifest/license review in [upstream-review](reports/upstream-review.json). No framework installed/executed; unresolved GPTR license metadata and browser/runtime/security gates remain prerequisites for adoption, not live integration success.
- R02: [KNOWLEDGE](KNOWLEDGE.md): persisted text/version/hash/provenance, candidate→owner confirmation, expiry/reject/rollback/purge, scoped FTS5 retrieval and bounded model context, secret/injection guards. 60 regression/18 HTTP and 18 browser checks; model fixture explicit. Owner attestation is not live source fetch/scientific validation; embedding/web ingestion still absent. R03 requires confirmed VIMICRO domain/source access/config before live research.
- Git push: RESOLVED. Existing GCM credentials work with explicit `credential.username=lexuanmanh3`; pushed through `001c63a` and verified exact remote SHA with ls-remote. Prior failures occurred during account selection in noninteractive mode. GitHub Actions job passed for this push; F05 remains unchecked pending actual container qualification. Never expose stored credentials or replace histories.
- Live provider/search/analytics/publishing/Drive/Zalo: BLOCKED until owner supplies scoped credentials/configuration/budget. Contract fixtures do not imply live integration complete.
