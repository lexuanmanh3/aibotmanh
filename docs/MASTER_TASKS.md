# Master task checklist
Status: initial specification. Unchecked = not verified complete. Codex should update only with actual test evidence/commit; blocked integrations list missing prerequisite. Existing MVP must be audited first.

## P0 Foundation
- [ ] F01 Audit existing code, document gaps and run tests; acceptance: reproducible setup, actual test report.
- [ ] F02 Modular backend, migrations and project-scoped authorization; acceptance: isolation and migration tests.
- [ ] F03 Durable task queue, state machine, leases, retries, cancel, event log; acceptance: restart and duplicate delivery tests.
- [ ] F04 Auth, secret handling, tool permissions, budgets, approval binding; acceptance: unauthorized/stale/overbudget actions rejected.
- [ ] F05 CI, config validation, local Docker setup and backup/restore; acceptance: documented reproducible run.
- [ ] F06 Agent registry, model adapter, manager/project router and context; acceptance: real draft task or clearly labeled mock, ambiguous project handling.
- [ ] F07 Basic web dashboard showing actual tasks/events; acceptance: S07 state correctness.

## P1 Research and execution
- [ ] R01 Review OpenClaw/GPT Researcher/n8n/Crawl4AI alternatives and licenses; document ADR and adapter contracts, no redundant orchestration.
- [ ] R02 Scoped knowledge ingestion, retrieval, source verification and versions; acceptance: S04 isolation, S06 injection.
- [ ] R03 Search/crawl and GSC/GA4/SERP adapters, research report; acceptance: S02 evidence, missing credentials clearly blocked.
- [ ] R04 SEO analysis, goals and experiment planning; acceptance: real provenance, hypothesis and rollback.
- [ ] R05 Content/Design/QA pipeline, versioned artifacts; acceptance: S01 revision and evidence tests.
- [ ] R06 Approved publishing and external integrations (Facebook/WordPress/Drive/n8n/Zalo); acceptance: sandbox/test destination, duplicate prevention, S01/S06.
- [ ] R07 Scheduler/event processing, reporting; acceptance: S03 timezone/dedup/pause.

## P2 Learning and advanced UI
- [ ] L01 Feedback extraction, verified memory and regression evaluation; acceptance: S05.
- [ ] L02 Versioned skill proposals, sandbox and security review; acceptance: S05 approval/rollback.
- [ ] L03 Experiment metrics and learning, model routing and actual cost ledger; acceptance: evidence and budget tests.
- [ ] U01 AI Office, chat, project onboarding, research, memory, skills, reports, settings; acceptance: S07 and UI spec.
- [ ] O01 Operational monitoring, restore drill, security/performance tests, production guide; acceptance: documented checks, no automatic production deploy.

## Release discipline
Complete vertical slices, not placeholder modules. Every task: scope, test evidence, status, limitations, commit. Update PROGRESS.md and CHANGELOG.md. Push only verified scoped changes to authorized branch and confirm remote SHA; no force push. VIMICRO pilot before generalizing. External credentials and paid services require owner configuration and budget.
