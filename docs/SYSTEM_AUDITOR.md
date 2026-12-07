# Agent kiểm tra hệ thống

Agent Codex độc lập rà soát source trong lúc phát triển. Agent `system_auditor` trong runtime là bộ kiểm tra trạng thái DB bằng luật xác định, không cần model/API key. Hai cơ chế bổ sung cho nhau.

Dashboard: chọn project → **Kiểm tra hệ thống** → **Chạy kiểm tra**. Chỉ owner chạy; project credential chỉ đọc báo cáo trong scope. API POST/GET `/api/system-checks?project_id=...`; cooldown 30 giây/project được giữ bằng transaction.

Controller đọc với `current_runtime=true` để lấy báo cáo do đúng phiên API đang phục vụ ghi.
Dashboard vẫn có lịch sử tổng hợp, gồm các báo cáo từ CLI độc lập. Sau khi restart API có thể
phải đợi một lượt tự làm mới. Cooldown 30 giây dùng chung dự án để giới hạn truy cập DB ngay
cả khi chạy launcher và CLI song song.

Operator có quyền filesystem database chạy loop tự kiểm tra sau khi backend đã migrate:

```powershell
.\.venv\Scripts\python.exe scripts/system_auditor.py --project-id 1 --interval 300
```

Thêm `--once` để chạy một lần. Lấy DB_PATH hoặc mặc định `data/workspace.db`, không bootstrap DB mới. Exit 0=ok trong phạm vi, 2=attention/incomplete, 1=blocked; Ctrl+C dừng. Không cài service hoặc tự khởi động; chưa phải scheduler nghiệp vụ R07. CLI dùng quyền filesystem của operator, không biến project token thành quyền quản trị.

Schema v6 lưu báo cáo riêng. Mỗi lần kiểm mở SQLite mode=ro/query_only với transaction snapshot: schema, lease, job/task fence, run sync treo, blocked jobs, usage unknown, budget, source version/hash/expiry và model config. Quét pattern trên profile/tasks/result/Memory/feedback/approval destination/Knowledge metadata/content; trả code/count, không raw content, credential, prompt, path hoặc exception string.

Giới hạn SQL 2 giây, 100 row gần nhất/bảng nội dung, 8 MB nội dung được scan. Duyệt từng row; có thể đọc một row vượt byte budget để xác định truncation. Đây không phải hard RSS cap. Truncation/type sai/corruption được ghi unknown/incomplete, không coi toàn DB sạch. Report bị gián đoạn được hiển thị incomplete sau 60 giây. Không tự sửa jobs, policy, Memory, reservation, approval; không shell/mạng/model.

`ok` chỉ nghĩa là các check trong phạm vi không thấy bất thường. Không thay pentest, static code analysis toàn bộ, load/dependency audit hoặc kiểm chất lượng AI/SEO. Patterns có false negative; source attestation không chứng minh scientific truth.

Nghiệm thu: 71 regression/20 HTTP/20 Edge qua; readonly dump parity, scope/role/429/restart, truncation/BLOB corruption, migration v5→v6, CLI subprocess và browser report/project switch/reader controls. Reviewer độc lập kiểm lại 7 SystemCheckTests qua, không còn P1/P2 trong phạm vi slice. Browser model là fixture. O01 vẫn partial, chưa container/load/production restore drill.
