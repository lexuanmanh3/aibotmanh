# Tài liệu kỹ thuật

Bộ khởi tạo ngày 2026-11-30, múi giờ Asia/Bangkok. Thiết kế đích trong các tài liệu không đồng nghĩa đã triển khai. [PROGRESS](../PROGRESS.md) là nguồn xác nhận trạng thái; [báo cáo kiểm thử](TEST_REPORT.md) là bằng chứng thực thi.

| Tài liệu | Nội dung |
|---|---|
| [Audit](AUDIT.md) | Kiểm kê toàn bộ V1, lỗi, mức độ và xử lý |
| [Audit theo checklist chính thức](IMPLEMENTATION_AUDIT.md) | Đối chiếu từng F/R/L/U/O và các kịch bản S01–S07 |
| [System blueprint](SYSTEM_BLUEPRINT.md) | Kiến trúc đích chính thức |
| [System simulation](SYSTEM_SIMULATION.md) | Các luồng nghiệm thu S01–S07; ví dụ là fixture |
| [UI specification](UI_SPECIFICATION.md) | UI tiếng Việt dựa trên dữ liệu lưu thật |
| [Master tasks](MASTER_TASKS.md) | Checklist ưu tiên triển khai chính thức |
| [Môi trường](ENVIRONMENT.md) | Phần cứng, công cụ, hạn chế và lựa chọn triển khai |
| [Nghiên cứu nền tảng](RESEARCH.md) | Nguồn chính thức, build/reuse, license và cổng tích hợp |
| [Adapter contracts](ADAPTER_CONTRACTS.md) | Pin nguồn R01, error taxonomy, evidence/metrics/external-write contracts |
| [Kiến trúc](ARCHITECTURE.md) | Multi-Agent/Multi-Project, model routing, worker và ranh giới tin cậy |
| [Dữ liệu và API](DATA_API.md) | Schema hiện tại/đích, state machine, migration và hợp đồng API |
| [Memory, Skills, Learning](MEMORY_SKILLS_LEARNING.md) | Provenance, retrieval, version, eval, promotion và quên dữ liệu |
| [Knowledge runtime](KNOWLEDGE.md) | R02 text ingestion, owner verification, FTS5, versions, rollback/purge và giới hạn |
| [VIMICRO](VIMICRO.md) | Pilot SEO/Content/Research/Memory, đầu vào thiếu và quy trình nghiệm thu |
| [Bảo mật](SECURITY.md) | Threat model, dependency gate và quyền thực thi |
| [Rà soát độc lập](SECURITY_REVIEW.md) | Lỗi tái hiện và các bản sửa có regression |
| [System Auditor](SYSTEM_AUDITOR.md) | Snapshot diagnostics, reports và loop định kỳ |
| [Coding agent](CODING_AGENT.md) | Owner coding, Vilao/OpenAI, runner tách riêng, kiểm thử và Draft PR; cổng live còn blocked |
| [Development Controller](DEVELOPMENT_CONTROLLER.md) | Telegram, duyệt theo SHA, pilot kiểm thử và launchd theo xác nhận |
| [Coding upstream review](CODING_UPSTREAM_REVIEW.md) | Pin official CLI/Action, license/advisory, skill và giới hạn kiểm chứng |
| [Public Research](PUBLIC_RESEARCH.md) | R03 public crawl/SSRF/robots, live VIMICRO evidence và giới hạn |
| [Kết nối AI](AI_CONNECTIONS.md) | Chọn provider trực tiếp, OAuth và quản lý kết nối theo dự án |
| [Google Sheets](GOOGLE_SHEETS.md) | Kết nối nguồn chỉ đọc, xem trước và lập kế hoạch SEO trong AI Chat |
| [Luồng Agent và Local Bridge](SYSTEM_INTEGRATION.md) | Kế hoạch, hàng đợi, bản nháp, QA và nhận GitHub Issues |
| [OpenClaw Gateway](OPENCLAW_INTEGRATION.md) | Runtime tạo văn bản tùy chọn của dự án qua WebSocket loopback |
| [Vận hành](OPERATIONS.md) | Khởi chạy, backup/restore, phục hồi và xử lý lỗi |
| [PostgreSQL](POSTGRESQL.md) | Cấu hình VPS, chuyển dữ liệu SQLite và kiểm thử khôi phục |
| [Bản test local](LOCAL_TEST.md) | Launcher giao diện, DB test riêng và quy trình thao tác thử trên máy hiện tại |
| [CI/config/Docker](CI_SETUP.md) | Các bước tái lập và cổng container/CI còn blocked |
| [Nghiệm thu](ACCEPTANCE.md) | Tiêu chí có thể đo cho từng module |
| [Quyết định kiến trúc](ADR.md) | Lý do lựa chọn, phương án khác và hệ quả |
| [Kiểm thử](TEST_REPORT.md) | Kết quả thật, phạm vi và phần chưa kiểm chứng |
| [Roadmap](../ROADMAP.md) | P0–P3, phụ thuộc và cổng hoàn thành |

[MASTER_PLAN](MASTER_PLAN.md) giữ đường dẫn tài liệu V1 và trỏ tới thiết kế mới.
