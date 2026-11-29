# Vận hành và phục hồi

## Worker durable local — F03

Sau khi khởi động API và tạo task thật, POST `/api/tasks/{id}/enqueue?project_id=...` với body `{}` và header `Idempotency-Key` duy nhất; gửi lặp cùng key/payload trả cùng job, key/payload khác bị 409. Chạy worker bằng `.\.venv\Scripts\python.exe scripts/worker.py --project-id 1` hoặc thêm `--once`; dùng đúng project ID thực, không mặc định mọi VIMICRO luôn có ID 1. Worker lấy jobs từ DB qua lease/heartbeat. Owner cũng có POST `/api/worker/run-once?project_id=...`.

GET `/api/jobs?project_id=...` trả state/attempt/error code, không attempt token/secret. POST `/api/tasks/{id}/cancel?project_id=...` hủy ở checkpoint/fence kết quả muộn; không thể đảo ngược provider call đã gửi. PUT `/api/projects/{id}/pause` với `{paused:true}` là owner-only, ngăn enqueue/claim/dispatch mới. Cả synchronous run cũng kiểm pause.

Crash trước dispatch: retry_wait với capped exponential backoff và max_attempts (1–5). Crash sau model dispatch/provider error không rõ outcome: blocked, không auto replay. Sau đối soát, retry bằng key mới và `acknowledge_ambiguous_cost:true` nếu đã có dispatch. Thiếu cấu hình chưa dispatch không cần acknowledgment chi phí. Dependency phải cùng project, không cycle, và parent approved/succeeded trước claim child. Queue hiện dành cho local một host; không chạy SQLite trên nhiều host/volume mạng.

## Khởi chạy local

Làm theo [README](../README.md), sử dụng Python của `.venv`, bearer ngẫu nhiên và bind `127.0.0.1`. `.env` không được load tự động. Phiên này đã cài dependency có kiểm tra trong `.venv`; chưa đặt key thật, chưa khởi động service bên ngoài. Không cần đổi ExecutionPolicy; gọi trực tiếp executable.

Database mặc định `data/workspace.db` thuộc repo nhưng bị Git ignore. Có thể đặt `DB_PATH` tuyệt đối tới vùng private được phép ghi trước startup. Relative DB_PATH tính từ repo, không cwd. Project VIMICRO/chính sách biên tập từ V1 được bootstrap idempotent; không có traffic/product data mẫu.

Liveness: GET `/health`. Readiness hiện kiểm thủ công: auth API truy cập DB được, sau đó một request model nhỏ được phép với credentials thật; health=ok không chứng minh provider sẵn sàng. Không gọi provider thật tự động khi startup hoặc health check.

## Backup và restore SQLite

Database chứa Memory, request, draft và feedback riêng. Lưu backup vào vùng có ACL/encryption/retention phù hợp, không Git hoặc thư mục chia sẻ. Chưa có backup scheduler. Không copy một DB đang ghi bằng file copy đơn lẻ; dùng SQLite backup API để có snapshot nhất quán, kể cả khi phát sinh WAL.

```powershell
# Chọn tên đích mới; script không ghi đè backup đã tồn tại.
.\.venv\Scripts\python.exe scripts/backup_database.py data/workspace.db backups/workspace-before-upgrade.db
```

Script yêu cầu source đã tồn tại, không cho source=destination, tạo destination độc quyền, chạy integrity_check/foreign_key_check. Không in content. `backups/` bị ignore nhưng có thể vẫn chịu OneDrive sync: chọn đích private ngoài vùng đồng bộ khi cần và có quyền ghi. Chưa tự cấu hình OneDrive/ACL trong phiên này.

Restore trên file mới, không ghi đè database đang chạy:

```powershell
.\.venv\Scripts\python.exe scripts/backup_database.py backups/workspace-before-upgrade.db data/restored-workspace.db
# Dừng server cũ; dùng process mới với DB_PATH trỏ bản restore.
$env:DB_PATH = 'data/restored-workspace.db'
.\.venv\Scripts\python.exe -m uvicorn app:app --host 127.0.0.1 --port 8000
```

Kiểm project/task/memory/review/event count và các bản ghi quan trọng, user_version/integrity, sau đó mới chuyển sử dụng. Giữ file cũ để rollback; không hạ app version vào schema mới hơn. `user_version > 1` bị từ chối. Chạy startup migration trên bản sao trước khi nâng dữ liệu thật. Bộ test có backup → restore và migration V1; chưa restore trên dữ liệu VIMICRO nghiệp vụ vì chưa có dữ liệu đó.

P1 PostgreSQL: chọn `pg_dump`/`pg_restore` theo major/pin, backup role đọc đủ dữ liệu, kiểm restore riêng, bao gồm artifact store và secret refs. Khi cần RPO ngắn hơn, thiết kế WAL archiving/PITR và giám sát. RPO≤24h/RTO≤2h là mục tiêu pilot, chưa có backup production hoặc diễn tập PITR.

## Nhiệm vụ kẹt và lỗi model

- Khi request AI đang chạy, task `running` không thể claim lần hai. Request mạng không giữ transaction DB.
- Process crash có thể để task running. Dùng nút phục hồi hoặc POST `/api/tasks/{id}/recover?project_id=...` sau 300 giây; legacy run không timestamp được phục hồi ngay. Endpoint có auth và ghi run_recovered.
- Recovery chuyển failed, không tự chạy lại. Completion cũ bị token fence loại bỏ. Một request provider có thể đã tính phí hoặc vẫn đang chạy; quyết định retry cần kiểm tra phía provider. Không gọi recovery liên tục như retry loop.
- Model error trả 502, task failed, event model_error; không lưu raw provider body. Kiểm endpoint/model/credential/quota qua giao diện chính thức của provider mà không đưa key vào log.
- Thiếu cấu hình trả 503 trước claim, task vẫn pending/revision/failed như trước. Wrong state trả 409; sai project trả 404; nhập sai trả 422.

Timeout hiện là socket timeout của urllib, không phải deadline tổng hoặc cơ chế cancel provider. Nếu upstream trả dữ liệu rất chậm, recovery fence vẫn bảo vệ ghi dữ liệu; worker/deadline/budget đích P1 mới xử lý đầy đủ vận hành dài hạn.

## Chẩn đoán môi trường

`python` chạy được nhưng `py` không liệt kê interpreter: dùng đường dẫn Python đã xác minh. `npm.ps1` bị chặn: dùng npm.cmd, không đổi policy. Docker CLI có nhưng daemon không kết nối: chưa cần Docker để chạy MVP, không tự nâng quyền hoặc đổi cấu hình service. `pip` không trên PATH: dùng `python -m pip`.

Dependency install lỗi hash hoặc sai wheel platform: dừng và tạo lock cho môi trường mới theo SECURITY; không bỏ require-hashes. Git cảnh báo global ignore bị từ chối đọc: không in config/credential; dùng command-specific `core.excludesFile` trỏ file trống trong data nếu cần kiểm tra trạng thái, không sửa global config.

## Dừng, rollback và cập nhật

Ctrl+C dừng Uvicorn; task đang chạy có thể cần recovery. Sau thay code chạy regression + HTTP smoke phù hợp, cập nhật reports. Giữ backup trước migration; rollback code bằng thao tác Git được phép, rollback dữ liệu qua bản restore mới, không xóa lịch sử hoặc DB gốc. Không push/deploy/cài adapter chỉ vì đã commit tài liệu.
