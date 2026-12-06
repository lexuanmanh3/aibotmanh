# Coding agent — triển khai và nghiệm thu

Trạng thái: đã triển khai API, giao diện, hợp đồng và workflow; **chưa nghiệm thu suy luận Vilao/OpenAI, tool loop, workflow coding hoặc tạo PR thật**. Kiểm thử bằng fixture không thay thế các cổng live này. Coding là yêu cầu bổ sung C01 của owner, không thay đổi trạng thái chưa hoàn thành của L02/U01.

## Cách chạy thử

1. Mở `start-test.cmd`, chọn tab **Lập trình** sau khi đăng nhập bằng owner token. Không cấu hình credential vẫn xem được trạng thái tắt và danh sách thật; không sinh nhiệm vụ giả. Reader/editor không được dùng API coding.
2. Trong GitHub repository chính thức, Settings → Secrets and variables → Actions: đặt secret **VILAO_API_KEY** và variable **AIBOTMANH_CODING_MODEL** bằng Model ID thực có trong tài khoản Vilao và hỗ trợ Codex/Responses. Variable **AIBOTMANH_CODING_PROVIDER=vilao** là lựa chọn mặc định. Không gửi key trong chat, yêu cầu coding hoặc file repo. Không đoán Model ID hoặc coi dùng thử là miễn phí.
3. Nếu dùng OpenAI trực tiếp, đặt provider variable thành `openai`, secret **OPENAI_API_KEY** và Model ID tương ứng. Hai provider dùng secret và endpoint riêng; không fallback key chéo. [Vilao](https://vilao.ai/) công bố Responses `/v1/responses` và [hướng dẫn Codex](https://vilao.ai/docs/codex); tính tương thích tool/structured output phải kiểm bằng lần chạy thật. Đây là dịch vụ bên thứ ba, không phải OpenAI trực tiếp.
4. Tạo GitHub fine-grained token chỉ cho `lexuanmanh3/aibotmanh`, chủ thể owner `lexuanmanh3`: Actions read/write để dispatch/đối soát, Contents read để đọc base và Pull requests read để tìm PR. Nhập vào ô GitHub coding token có che ký tự trong launcher, hoặc biến môi trường **CODING_GITHUB_TOKEN** của process server. Không dùng key AI/APP_TOKEN thay thế. Token ứng dụng không cần Contents write; bước publisher dùng GITHUB_TOKEN riêng. Launcher chỉ giữ credential trong bộ nhớ/process con, không ghi file hoặc argv.
5. Repository cần cho phép Actions chạy và tạo pull request bằng GITHUB_TOKEN. Tôn trọng branch protection. Owner cấu hình quota/credit ở nhà cung cấp trước khi bật. Quyền create PR có thể bị repository/organization policy chặn; lỗi đó cần owner xử lý, không tự vượt policy.
6. Bật coding riêng cho project; giới hạn mặc định **3 yêu cầu trong 24 giờ liên tục**, chỉnh 1–10. Nhập yêu cầu không nhạy cảm và **1–8 đường dẫn file chính xác**, mỗi dòng một file, ví dụ `web/app.js` và `tests/test_manager.py`. Không chấp nhận glob/thư mục. Bắt đầu bằng một thay đổi nhỏ, có tiêu chí kiểm thử cụ thể.
7. Gửi một lần, dùng nút đối soát GitHub để lấy run/PR thật. Không tự gửi lại khi timeout hoặc trạng thái chưa rõ. Mở Actions log/PR trên GitHub để review. Hủy run đang chạy tại GitHub; tắt coding/pause project chỉ chặn dispatch mới, không thu hồi run đã gửi. Không có tự merge/deploy.

Key Chat trong launcher chỉ cấu hình Chat Completions trên máy local. Coding chạy qua Responses trên GitHub và cần secret/model cấu hình riêng ở bước 2. Không gửi PAT GitHub sang model endpoint. Người dùng quyết định việc gửi source không nhạy cảm sang Vilao/OpenAI; bộ lọc mẫu không bảo đảm phát hiện mọi bí mật hay PII.

## Kiến trúc và ranh giới

`owner UI → scoped coding API/SQLite → workflow_dispatch → generate → validate → publish → Draft PR`

- `aibotmanh/coding.py`: adapter GitHub cố định repository/workflow/main, HTTPS không redirect/proxy kế thừa, lỗi tĩnh không raw body. Migration v8→v9 thêm `coding_settings`/`coding_runs`, không sửa Chat/Memory cũ. Idempotency gắn project + payload hash; quota giữ transaction ngắn, không giữ DB transaction khi gọi mạng. Kiểm enable/pause trước dispatch.
- `.github/workflows/coding-agent.yml`: workflow thủ công, actor và triggering_actor đều phải là repository owner. Base SHA phải khớp SHA checkout/dispatch; main đổi trước publication thì dừng. Không trigger từ issue/comment/PR không tin cậy. Không có self-hosted runner.
- **Generate**: Linux VM mới, official Codex Action pin commit, CLI/proxy pin phiên bản. Snapshot đọc Git blobs; không Git metadata, data/backups, cấu hình `.codex`/`.agents`/`.github`, instruction AGENTS lồng nhau, `.env` ở mọi cấp/biến thể hoa thường, DB/log/key/binary/symlink/submodule. Giới hạn 500 KB/file và 5 MB tổng; text được quét mẫu secret. Skill đã review được đặt thành AGENTS trong snapshot và prompt yêu cầu đọc. `project_doc_max_bytes=0` tắt auto discovery instruction khác. Codex dùng `:workspace`, `drop-sudo`, shell environment không kế thừa, Responses proxy chính thức giữ key riêng. Action là bước cuối generator; không chạy postprocess custom từ candidate.
- **Validate**: Windows VM mới, checkout controller đúng base, không key model hoặc write token. Cài đúng dependency lock gốc đã review. Chỉ áp dụng JSON đã kiểm schema/scope/hash; không lấy workspace/artifact do generator sửa. Chạy baseline tests gốc riêng, regression candidate, HTTP và browser. Environment process test là allowlist không chứa GitHub/action/AI secrets. Giới hạn 180 giây/lệnh, output 1 MB, job 15 phút. Kiểm manifest source sau từng lệnh, chặn test sửa/xóa/thêm source để vượt kiểm tra; chỉ cho phát sinh `.venv`, `data`, `__pycache__` và ba JSON report kiểm thử. Job timeout là cổng cuối khi tiến trình con không dừng; chưa có containment process/network tuyệt đối trong validator.
- **Sửa một lượt nếu đã bật**: Actions variable `AIBOTMANH_CODING_REPAIR_ONCE=true` cho phép một lần tạo bản sửa trong cùng workflow khi base vượt qua bộ regression gốc và ứng viên lỗi chính bộ test này. Lượt sửa có thể tốn thêm credit. Runner mới dùng cùng SHA và đường dẫn, đọc bản sửa cũ dưới dạng dữ liệu và chạy lại kiểm định đầy đủ. Lỗi phạm vi, secret, sửa source trong lúc test, timeout và lỗi dispatch thiếu receipt cần kiểm tra riêng.
- **Publish**: Linux VM mới, đọc lại JSON gốc và kiểm nội dung/base/path/fingerprint mà không thực thi candidate. Tạo tree/commit/branch mới `bot/coding-<request_id>`, kiểm SHA ref, mở Draft PR vào main và gọi CI cho đúng ref. Quá trình chỉ có thao tác tạo mới. Khi tạo PR xong nhưng gọi CI lỗi, controller vẫn tìm Draft PR qua branch, đối chiếu run theo SHA và báo phần đang chờ. Quyết định merge thuộc owner theo quy tắc GitHub.

Generated JSON tối đa 24000 UTF-8 byte: summary và tối đa 8 changes. Mỗi change có path, before_sha256, content, edits. File có sẵn dùng content=null và exact old/new snippets; anchor phải duy nhất và hash base đúng. File mới dùng before_sha256=null, full content và edits rỗng. File cuối tối đa 500 KB, full content tối đa 20 KB; không binary/delete/link. Chỉ cho `.py/.js/.css/.html/.md` trong các scope hợp lệ. Controller, scripts, workflow, skill, AGENTS và config credential không được bot sửa. Alias hoa/thường, đường dẫn Windows đặc biệt/trailing-dot và traversal bị chặn.

Skill [aibotmanh-coding](../.agents/skills/aibotmanh-coding/SKILL.md) là skill **do dự án phát triển**, không gắn nhãn skill chính thức của OpenAI. Official Codex CLI/Action là harness được tận dụng. Skill hướng dẫn, controller thực thi giới hạn; không skill hay harness nào bảo đảm đúng 100%. Không cài third-party skill trên máy người dùng. Chi tiết nguồn/license/advisory tại [CODING_UPSTREAM_REVIEW](CODING_UPSTREAM_REVIEW.md).

## Hợp đồng vận hành

Owner-only, mọi route cần `project_id`:

| Route | Hành vi |
|---|---|
| GET/PUT `/api/coding/settings` | Đọc/bật/tắt và daily_limit; không trả credential |
| GET/POST `/api/coding/tasks` | Danh sách thật/gửi một yêu cầu, POST bắt buộc Idempotency-Key |
| POST `/api/coding/tasks/{run_id}/refresh` | Đọc GitHub, không tự dispatch lại |

State bắt đầu `preparing`; GET base lỗi → `blocked`; POST có kết quả không chắc → `dispatch_unknown`; dispatch trả thành công → `dispatched`, chưa đồng nghĩa model đã chạy. Refresh khớp run-name/request/base: queued/in_progress/failure hoặc `blocked_ref_changed`; success có PR thật → `draft_pr_ready`/`pr_open`/`pr_closed`/`pr_merged`, không có PR → `completed_without_pr` (có thể không có thay đổi). Chỉ tìm 30 run gần nhất; run cũ có thể cần owner tra GitHub. Receipt workflow là lịch sử; head PR thay đổi sau đó chưa được adapter nghiệm thu lại. System Auditor phát hiện preparing quá hạn và dispatch_unknown, không tự sửa hoặc replay.

Coding quota là số lượt, **chưa là giới hạn tiền hoặc token**. Model/tool loop có thể tiêu credit dù run fail/cancel. Usage ngoài runner chưa có ledger xác thực, hiển thị unknown và không cộng 0 vào Chat budget; `/api/usage` có external_coding_runs/external_coding_usage để nêu rõ phạm vi. Workflow job timeout không phải hard spending cap. Không gửi instruction nhạy cảm: GitHub workflow inputs và metadata không phải secret store.

Validator chạy untrusted tests trong VM dùng một lần, không phải sandbox mạng tuyệt đối. Kiểm manifest chặn sửa source lưu lại sau lệnh, chưa chống mã độc kiểm soát runner, thay source rồi hoàn nguyên trong một lệnh, hoặc giả exit/report. Publisher độc lập giữ write credential khỏi candidate, nhưng người review vẫn phải đọc diff và đánh giá chức năng/bảo mật trước merge. Cần isolated supervisor/network policy mạnh hơn trước xử lý tác vụ đối kháng hoặc nhiều tenant.

## Cổng nghiệm thu

| Cổng | Bằng chứng / trạng thái |
|---|---|
| Owner/project/default-off/pause/quota/idempotency | API regression với DB riêng; không request thật |
| Scope/hash/Windows aliases/secret/snapshot isolation | Contract tests + Git fixture tạm; không giả dữ liệu vận hành |
| Test sửa source, publication hash đổi, create-only Draft PR | Controller-flow/REST fixture được gắn nhãn; không có PR thật |
| Giao diện trạng thái thật và sửa input sau 422 | Edge/Uvicorn thật; coding submit 422/retry là interception fixture |
| Migration v8→v9/integrity/FK/giữ Chat | Regression trên DB fixture |
| Harness Responses/tool execution bằng Model ID owner | **BLOCKED: chưa key/model cấu hình và chưa chạy** |
| Baseline/candidate checks + Draft PR thật | **BLOCKED: chưa dispatch workflow live** |
| Review người dùng trước merge/deploy | Bắt buộc; không tự thực hiện |

Không đánh dấu C01 đầy đủ cho đến khi một yêu cầu thật đi hết các cổng, diff đúng phạm vi, checks pass, PR tồn tại và owner đã đọc kết quả. L02 promotion/rollback skill tổng quát và provider/cost routing vẫn là công việc riêng.
