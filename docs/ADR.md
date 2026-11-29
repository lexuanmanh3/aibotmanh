# Quyết định kiến trúc

Các quyết định sau được đề xuất cho đích và áp dụng từng phần theo roadmap; phần đã code được nêu riêng. Ngày ghi nhận 2026-11-30.

| ADR | Quyết định | Lý do / hệ quả |
|---|---|---|
| 001 | Modular monolith trước, tách worker/browser sau | Repo nhỏ, RAM trống thấp; giảm vận hành. API hiện vẫn đồng bộ; queue/service chỉ khi đạt gate |
| 002 | Backend duy nhất sở hữu task/project/approval | Tránh session OpenClaw và workflow n8n thành nhiều nguồn sự thật; adapters qua API/outbox |
| 003 | Giữ SQLite cho MVP; PostgreSQL+pgvector đích P1 | Dữ liệu hiện nhỏ, không Docker daemon. Nhiều worker/RLS/retrieval cần migration thật trước đổi backend |
| 004 | Chọn provider qua interface và config | Đã code OpenAI/generic Chat Completions; không đưa SDK/provider-specific state vào domain. Native adapters/embedding thêm qua contract |
| 005 | Không dùng framework agent làm authorization boundary | Prompt/agent persona không cưỡng chế quyền. Policy/tool gateway và OS/network sandbox bắt buộc khi có tools |
| 006 | Manual Memory trước, provenance/version đích | Không học fact sai từ output/feedback. Chi phí review cao hơn nhưng có nguồn, expiration và rollback |
| 007 | GPT Researcher/Crawl4AI qua isolated adapter | Tận dụng research/browser engine mà không import toàn stack vào API. Phải review pin/license/advisory trước cài |
| 008 | n8n/OpenClaw tùy chọn, hoãn sau core pilot | Không cần khởi động thêm service trước Research/SEO/Content/Memory thật. n8n license không được coi MIT/Apache |
| 009 | Immutable artifact/version approvals trước publisher | Approval phải chỉ đúng nội dung/đích. Chưa có publishing ở MVP, nên approve hiện chỉ là state của draft |
| 010 | At-least-once jobs + dedup/fence/reconcile | Không hứa exactly-once cho provider hoặc Internet. MVP đã có task claim/fence, chưa có job outbox |
| 011 | Learning qua candidate → eval → review → canary | Không self-modify production hoặc auto fine-tune. Giữ frozen holdout, rollback và lịch sử version |
| 012 | Reviewed wheel locks theo nền tảng hiện tại | Tránh source install/build hooks chưa kiểm tra, có hash/advisory evidence. Đổi Python/OS cần review lock mới |
| 013 | Pinned upstream review + contracts trước engine installation | R01 đã chốt [adapter contracts](ADAPTER_CONTRACTS.md) và pin/source metadata. Giữ backend queue/approval/evidence authoritative; GPTR license metadata còn khác LICENSE, không cài trước khi xử lý. Chưa adapter nào được coi live vì có contract |

Phương án chưa chọn: rewrite toàn app bằng OpenClaw, vector database riêng, Kubernetes, nhiều broker, auto-publishing và tự cài marketplace skills. Chỉ xem lại khi có requirement/tải/giới hạn cụ thể; không triển khai chỉ vì các công cụ sẵn có.

Khi thay đổi ADR, ghi điều kiện thay đổi, migration/rollback và kết quả đo. Không sửa nội dung để che rằng một giả định ban đầu không đúng; bổ sung quyết định superseding có liên kết.
