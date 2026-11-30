# Roadmap — AIBotManh / VIMICRO

Yêu cầu bổ sung C01/P1: coding agent GitHub, skill riêng và adapter Vilao/OpenAI đã có implementation/local contract tests. Tiếp theo owner cấu hình secret/model rồi nghiệm thu một coding run và Draft PR thật; còn blocked, không tự merge/deploy. P2 tiếp tục sandbox/network supervision mạnh hơn, usage ledger có bằng chứng và L02 promotion/eval/rollback tổng quát. Xem [CODING_AGENT](docs/CODING_AGENT.md).

Ưu tiên P0 → P1 → P2 → P3; không gán ngày hoàn thành khi chưa biết dữ liệu, ngân sách và thời gian vận hành. Mỗi module có [cổng nghiệm thu](docs/ACCEPTANCE.md). Trạng thái thật xem [PROGRESS](PROGRESS.md); thiết kế không được tính là chức năng hoàn thành.

## P0 — Nền chạy được, có bằng chứng và hướng dẫn

| ID | Công việc | Phụ thuộc / cổng hoàn thành | Trạng thái |
|---|---|---|---|
| P0-01 | Đọc toàn bộ source/docs, audit kiến trúc/chức năng/bảo mật | Inventory 7 file V1, baseline reproduction, findings có xử lý/nợ kỹ thuật | Hoàn thành |
| P0-02 | Kiểm môi trường và dependency | `.venv`, wheel-only/hash lock, PyPI/OSV review, pip check | Hoàn thành trên Win AMD64/Python 3.14 |
| P0-03 | Sửa lifecycle/validation/auth/project scope | Regression + Uvicorn smoke, không làm mất dữ liệu V1 | Hoàn thành |
| P0-04 | Run claim/recovery/fence và review history | Concurrent/recovery/revision tests, không auto retry tính phí | Hoàn thành nền local |
| P0-05 | Provider boundary và config | OpenAI/generic protocol, key separation, redirect/error tests | Hoàn thành contract; live model chưa kiểm chứng |
| P0-06 | Backup/restore và migration SQLite | No-overwrite/integrity/FK/restore tests, runbook | Hoàn thành trên fixture |
| P0-07 | Kiến trúc, nguồn chính thức, AGENTS, tiến độ, tiêu chí module | Tài liệu có link, phân biệt implementation/design/evidence | Hoàn thành |
| P0-08 | Rà diff/secrets, lưu báo cáo và commit local | Checks pass, không secrets/DB/key trong index | Hoàn thành trong commit khởi tạo; hash xem Git log |

P0 nghiệm thu nền local không đồng nghĩa AI OS tự trị hoặc pilot VIMICRO đã sẵn sàng nghiệp vụ. Không có live model/research/SEO result trong đợt này.

## P1 — Pilot SEO, Content, Research và Memory có nguồn thật

| ID | Công việc tiếp theo | Phụ thuộc và điều kiện đầu ra | Ưu tiên trong P1 |
|---|---|---|---|
| P1-01 | Xác nhận domain, sản phẩm/claim, audience, dữ liệu và ngân sách VIMICRO | Owner intake theo docs/VIMICRO; không tự suy đoán tài sản | Trước mọi live crawl/SEO |
| P1-02 | PostgreSQL schema/migration, project identity và access model | Review DB/driver/pgvector pin; import parity; backup restore; RLS nếu có principal phụ | Nền dữ liệu |
| P1-03 | Durable worker/DAG/outbox/lease/cancel/budget | P1-02; fault injection, idempotency, DLQ và cost reconciliation | Trước autonomy |
| P1-04 | Evidence store + search/crawl adapters | P1-01, pin/security/license gate; source snapshots/hash/claim links | Research |
| P1-05 | GPT Researcher/Crawl4AI PoC cách ly | P1-04; hợp đồng, network tests, một research job thật có owner review | Research |
| P1-06 | Memory provenance/version/expiry/delete + full-text/pgvector | P1-02/04; corpus thật có nhãn; exact baseline trước ANN | Memory |
| P1-07 | GSC/GA4 read-only hoặc import export đã xác nhận | P1-01; property/date/source/dimensions; không metric giả | SEO |
| P1-08 | SEO audit/cluster/brief + Content/QA workflow | P1-04/06/07; artifact refs, claim/citation validator, review version | SEO/Content |
| P1-09 | Live provider qualification và model registry | Egress consent/keys/budget; ≥2 provider thật cùng contract, usage thực/unknown, eval tiếng Việt | Không khóa model |
| P1-10 | UI real-browser test, input/concurrency limits, vận hành pilot | P1-03/08; kiểm UX/paging/race/permissions, rate/body limit; restore drill | Trước dùng thường xuyên |

Thoát P1 khi có một luồng VIMICRO thật end-to-end từ nguồn tới research/brief/draft được duyệt và Memory có provenance, không cross-project leakage; số liệu/cost đều có nguồn hoặc ghi unknown. Chưa yêu cầu publish để nghiệm thu pilot.

## P2 — Skills và autonomy có giới hạn

| ID | Công việc | Phụ thuộc / cổng |
|---|---|---|
| P2-01 | Skill registry/manifests/version/policy/sandbox | P1 core; reject unapproved skill/tool; reviewed source/license/eval |
| P2-02 | Scheduler/goals/stop rules/kill switch | Durable queue/budget, max depth/pages/time, replay/cancel tests |
| P2-03 | OpenClaw channel adapter | Security/pin review; project mapping, scoped keys; không chia sẻ session như tenant boundary |
| P2-04 | n8n trigger/connectors | License-use review; HMAC/idempotency/replay/outage tests; backend giữ domain state |
| P2-05 | Publisher draft/external-write adapters | Exact artifact approval+destination+expiry, least privilege, sandbox/reconcile/dedup |
| P2-06 | Quan sát/eval nâng cao, di chuyển HTTP test client khi cần | Trace/redaction, qualification package thay thế nếu deprecation bắt đầu ảnh hưởng; không cài tùy tiện |

Thoát P2 khi workflow tự chạy trong phạm vi đã cho phép, dừng đúng điều kiện, không tự publish hoặc cài skill và không vượt budget. Mỗi kết nối mới có review và rollback riêng.

## P3 — Continuous Learning và mở rộng vận hành

| ID | Công việc | Phụ thuộc / cổng |
|---|---|---|
| P3-01 | Feedback/outcome → candidate → eval → review → canary | Dữ liệu thật có provenance, holdout độc lập, không auto promote |
| P3-02 | Regression learning và rollback | Security violation=0, quality không giảm so baseline, có rollback drill |
| P3-03 | SEO experiments và đối soát outcome | Baseline/control khi khả thi, mùa vụ/confounders, không tự gán nhân quả |
| P3-04 | Scale worker/DB/artifact store theo đo đạc | Load test, SLO, queue lag, cost; không thêm hạ tầng trước nhu cầu |
| P3-05 | Hardening triển khai dài hạn | Secret store/RBAC, private backups/PITR, incident/audit/retention, disaster recovery |

Fine-tuning chưa là mặc định. Chỉ mở khi có dữ liệu phù hợp, quyền sử dụng, objective đo được và chứng minh tốt hơn memory/skill/routing improvements.

## Bước tiếp theo cụ thể

P1-01 intake VIMICRO và P1-02/03 thiết kế triển khai chi tiết là hai luồng độc lập có thể tiến hành khi tiếp tục dự án. Chưa cần OpenClaw/n8n hoặc toàn bộ stack local để khởi động pilot. Trước bất kỳ live integration nào, cần đầu vào/credentials thực trong secret config và phạm vi dữ liệu được phép, không cần đưa chúng vào repository.
