# O05 — DAG trong hàng đợi hiện có

Manager tiếp tục tạo một task và một durable job qua `POST /api/manager/workflows`.
Kế hoạch được kiểm trước khi lưu và khi chạy: cùng dự án, 1–6 vai trò duy nhất,
phụ thuộc tồn tại, không có chu trình. Content bắt buộc có QA phụ thuộc trực tiếp.
API nhiệm vụ đơn và bước hỏi lại dự án giữ nguyên.

## Thực thi và giới hạn

- `max_concurrency` là số nguyên 1–4, mặc định 2 trong mỗi workflow. Tổng số bước đang chạy
  trong các workflow của một dự án tối đa 4, kể cả Content đang gọi provider. Khi hết slot,
  bước chờ và tiếp tục khi có slot; transaction không được giữ trong thời gian chờ.
- Đồ thị cố định tối đa 6 bước; mỗi bước tối đa 3 lần nhận thực thi. Job vẫn chịu giới hạn
  retry 3 lần của queue. Không có vòng lặp tạo thêm Agent hoặc tự mở rộng kế hoạch.
- Claim nguyên tử được commit trước khi thread chạy adapter. Từng bước có trạng thái riêng:
  `pending`, `running`, `succeeded`, `blocked`, `failed`, `cancelled`.
- Bước con chỉ chạy sau khi mọi cha `succeeded`. Kết quả chuẩn bị báo cáo `review`, candidate
  đã đánh giá và QA đã kiểm được coi là thực thi thành công; việc owner duyệt artifact vẫn riêng.
  QA yêu cầu sửa, thiếu bằng chứng, thiếu adapter hoặc exception sẽ chặn bước phụ thuộc.
- Content tiếp tục dùng provider/OpenClaw, quyền tool, ngân sách request/token, run token và
  dispatch gate của `TaskService`. Ngân sách dùng chung theo dự án với các lượt khác; usage
  chưa biết vẫn giữ mức dự phòng. Các bước local đọc dữ liệu đã lưu, không gọi model phụ.
- Báo cáo partial vẫn có thể được đưa ra xem xét nội bộ khi có đầu ra hữu ích; điều này không
  xác nhận mọi capability đã sẵn sàng. Ví dụ Design tiếp tục báo `image_adapter_unavailable`.
  Kế hoạch có Content nhưng chưa hoàn tất Content/QA bị blocked, không được duyệt như báo cáo khác.

## Checkpoint, lỗi và restart

Schema v17 thêm `agent_workflow_steps` gắn job, task, project, vai trò và hash kế hoạch/options.
Migration additive giữ task, artifact, approval và báo cáo cũ; khóa chống trùng mặc định v16
tiếp tục dùng được. Checkpoint của từng bước cập nhật trong cùng transaction với báo cáo API.

Mỗi lần lưu kiểm lại project, job lease, attempt token, task run token và hash kế hoạch.
Pause/cancel hoặc kết quả đến từ worker cũ không thể ghi artifact hay mở bước con.
Trạng thái từng vai trò được trả trong task detail và Agent Registry; dashboard đọc các trạng thái đó.

Sau khi worker chết, queue thu hồi lease. Bước local thành công được dùng lại, bước local đang dở
được nhận lại trong giới hạn retry. Sau Content, bản nháp có cấu trúc được lưu trước QA; cùng
transaction xác nhận rằng phản hồi provider đã bền vững. Restart ở ranh giới này tiếp tục QA
và không gọi lại provider. QA và owner approval vẫn gắn SHA-256/phiên bản chính xác.

Nếu đã dispatch nhưng chưa lưu được phản hồi chắc chắn, queue chuyển blocked và giữ usage
unknown, không tự gửi lại. Luồng đối soát OpenClaw và xác nhận chi phí mơ hồ của queue hiện có
tiếp tục áp dụng. Pause hoặc cancel không cam kết hoàn tác tác động đã gửi ra ngoài.

## Kiểm chứng và giới hạn

`tests/test_orchestration.py` kiểm đồ thị hỏng, đảo thứ tự, chặn chuỗi phụ thuộc, race claim,
song song/cap theo dự án, Content chờ slot, budget, idempotency v16, pause/cancel, lỗi an toàn,
tiến trình thật dừng đột ngột rồi resume, checkpoint Content không replay, giới hạn attempt,
migration chạy lại và backup/restore. HTTP smoke kiểm checkpoint; browser smoke kiểm hiển thị
Content/QA `succeeded`. Bằng chứng thực chạy ở [TEST_REPORT](TEST_REPORT.md).

Đây là runtime DAG hữu hạn trên queue/SQLite hiện có, không phải planner LLM tự cấp quyền.
Provider, crawl, OAuth và connector trong test là fixture. PostgreSQL thật cần DB fixture riêng.
O06, O07 và nghiệm thu dịch vụ thật còn theo checklist; không merge/deploy từ nhiệm vụ này.

## Bước tiếp theo O06 và O07

O06 bắt đầu bằng đối chiếu claim và review permission modes của ACP chính thức; kiểm initialize,
session, timeout/cancel, giới hạn quyền và sandbox bằng fixture. Sau đó mới nối adapter với claim
theo SHA và đối soát kết quả; giữ C01, Telegram approval và Draft PR/CI hiện có.

O07 cần môi trường đích được owner duyệt, review base image/dependency, build/run container,
diễn tập backup/restore độc lập và kiểm integrity/FK. Sau đó kiểm readiness, quan sát worker/queue,
cảnh báo, recovery và runbook. Triển khai thật cần phạm vi và đích đã được cấp riêng.
