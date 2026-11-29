# Đối chiếu mã nguồn với tài liệu hệ thống chính thức

Nguồn chính: AGENTS, MASTER_PLAN, SYSTEM_BLUEPRINT, SYSTEM_SIMULATION, UI_SPECIFICATION và MASTER_TASKS ở commit upstream `fb425cda944dab71481548411b361f81777736aa`. Đã đọc trọn bộ. Mã local ban đầu: `b3ac700` (bao gồm nền `0b7a65d`). Ngày đối chiếu: 2026-11-30, Asia/Bangkok. Đây là audit tại đầu đợt triển khai; tiến độ sau audit được cập nhật trong MASTER_TASKS và PROGRESS.

Remote có commit tài liệu mới; Git CLI vẫn thiếu credential. Đã đọc qua GitHub connector, nhập blob/tree/commit vào object database sau khi khớp SHA nguyên bản rồi merge giữ nguyên cả hai lịch sử. Conflict add/add AGENTS được giải bằng giữ chỉ dẫn chính thức trước và giữ hướng dẫn an toàn/Git Auto Sync local phía sau. Không force, không rewrite hoặc tạo commit thay thế upstream. Push chưa thành công cho tới khi có bằng chứng remote.

## Ma trận từng nhiệm vụ

| Task | Mã/tính năng hiện có lúc audit | Gap và điều kiện cần thực hiện |
|---|---|---|
| F01 | Setup lock/wheel, audit V1, 20 regression, HTTP smoke | Đối chiếu bộ chính thức mới, tái chạy và lưu báo cáo — nhiệm vụ audit hiện tại |
| F02 | app.py chứa tất cả route; storage.py migration v1; bearer toàn workspace | Tách API/domain, credential scope/membership, migration và test authorization từ nền |
| F03 | Request đồng bộ, claim/fencing, recovery thủ công | Queue bền vững, lease/heartbeat, retry cap, cancel/pause, duplicate/restart tests |
| F04 | Bearer, no tools; approve chỉ đổi trạng thái | Tool policy, atomic budgets, artifacts/versions, approval gắn hash/action/target/expiry, reject stale/unauthorized/overbudget |
| F05 | Config model validation và SQLite backup/restore | CI, config tổng, Docker local pin/review, documented reproducibility; Docker daemon hiện chưa dùng được |
| F06 | Dict nhãn agent; keyword route; model adapter; 20 memory mới nhất | Registry có contract, manager/project resolver có ambiguity, context theo quyền/relevance, draft execution có evidence test |
| F07 | HTML task/memory/review, data API thật | Overview/worker state/timeline thật, errors/blocked/cancel/empty states và S07 tests |
| R01 | docs/RESEARCH và ADR có nguồn/license; chưa cài framework | Chốt adapter contracts và checklist version/security; không thêm orchestrator thứ hai |
| R02 | Manual Memory; không ingestion/verifier/version/retrieval | Scoped knowledge, snapshots/provenance, versions, confirmation/expiry/delete, injection/isolation tests |
| R03 | Không web/search/GSC/GA4/SERP code | Adapters cấu hình được, source provenance, report; missing credentials blocked; live integrations cần owner config/budget |
| R04 | Chỉ keyword seo; không goals/experiment | Goals, observations/hypotheses, strategy/experiment proposal có metric/baseline/risk/rollback |
| R05 | Một draft string ghi đè task.result | Content/Design/QA workflow, evidence validation, bounded revision, immutable artifacts/version comparison |
| R06 | Không publisher/connector | Exact approval, scoped adapter, idempotency/reconcile, sandbox destination; thiếu credential không báo published |
| R07 | Không scheduler | Timezone configurable, event dedup, project/schedule pause, capped retries, daily reporting |
| L01 | Review feedback lưu riêng; không tự promote | Candidate/verified distinction, provenance, evaluation, conflict/version/rollback, retrieval next task |
| L02 | Chưa có skill registry/execution | Manifest permissions/hash/license/eval/sandbox, reviewer/promotion/rollback, không auto install |
| L03 | Chưa có ledger/routing/effect analysis | Actual/unknown usage, reservation reconciliation, model capability routing, experiment metric provenance |
| U01 | Một trang CRUD nhỏ | UI navigation theo spec với action thật hoặc unavailable rõ; chat/onboarding/office/research/memory/skills/report/settings từ backend |
| O01 | Backup test fixture, basic event log | Restore drill, health/monitoring/security/load tests, production runbook; không auto deploy |

## Đối chiếu các kịch bản S01–S07

S01: mới có draft/revise/approve, chưa research/image/versioned approvals/publication. S02: chưa có dữ liệu crawl/search/GSC/GA4 hoặc experiment. S03: chưa scheduler/event thresholds/dedup. S04: project create/scoped text Memory có, chưa chat onboarding/Drive/knowledge authorization. S05: chưa learning/skills promotion. S06: có manual recovery/fence, thiếu durable retry/cancel/budget/tools. S07: task list hiện là dữ liệu thật nhưng chưa office/run timeline/version/cost. Không đánh dấu kịch bản end-to-end đạt chỉ từ một phần chức năng.

## Trình tự và blocker

Thực hiện F01 → F02 → F03 → F04; F05/F06/F07 theo phụ thuộc trên nền đó. Sau đó P1/P2 theo checklist, hoàn chỉnh từng lát cắt có dữ liệu lưu thật, tests và log thay đổi. Không thiết kế UI placeholder để thay cho backend. SQLite được giữ cho local single-host có kiểm soát; PostgreSQL/pgvector chỉ chuyển khi đã review và có migration thực.

Thiếu provider credentials/model thật, tài sản VIMICRO xác nhận, credential search/analytics/publishing/Drive/Zalo và sandbox destination. Chúng chặn live qualification/side effects, không chặn code độc lập, authorization, queue, artifact/memory state hoặc contract tests. Docker CLI có nhưng daemon chưa truy cập; không tự đổi hệ thống để vượt chặn. Git transport credential chặn push, không được tuyên bố sync từ commit local.
