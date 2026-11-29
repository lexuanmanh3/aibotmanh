# R01 — hợp đồng adapter và kết quả review nguồn

Các hợp đồng dưới đây định nghĩa ranh giới để triển khai R03/R06/R07, không phải tuyên bố đã có integration chạy. Backend hiện có authorization, queue, budget, artifacts, approvals; không thêm orchestration database thứ hai. [Bằng chứng pin/manifest/license](reports/upstream-review.json) ghi commit chính chủ được đọc trong phiên, không dùng tên latest để tái lập.

## Review theo pin

| Nền tảng | Pin source đã đọc | Kết quả và quyết định |
|---|---|---|
| OpenClaw | [0ebe414](https://github.com/openclaw/openclaw/tree/0ebe414929fce9995c2a70f767913b12eda6c4f3) | Manifest 2026.11.11, MIT; adapter kênh/agent tùy chọn, không thay backend task state. Runtime requirements có trong report, chưa compatibility test hoặc cài |
| GPT Researcher | [38bfe68](https://github.com/assafelovic/gpt-researcher/tree/38bfe6814ef48dd9b8787b5f851a3c18236848ef) | Manifest 0.17.0; LICENSE Apache-2.0 và pyproject metadata MIT vẫn khác ngay trên cùng pin. Giữ integration gate cho đến khi giải quyết license/notices; research engine qua service riêng, không nhập toàn dependency graph vào API |
| Crawl4AI | [4e4bab5](https://github.com/unclecode/crawl4ai/tree/4e4bab5d44a7557eb403f137ec589833368a3e38) | Manifest version dynamic (chưa suy đoán số release), Apache-2.0 với phần attribution trong LICENSE. Browser/extraction adapter cách ly; chưa cài Playwright/Chromium/deps |
| n8n | [48a8cc1](https://github.com/n8n-io/n8n/tree/48a8cc1b17fd8c2c6f7349089c430b830d2e9500) | Manifest monorepo 2.50.0; Sustainable Use License/EE exceptions. Chỉ connector/trigger cho nhu cầu nội bộ đã review license, không tạo task/approval domain riêng |

Nguồn cấu trúc, security và license còn ở [RESEARCH](RESEARCH.md). Pin nguồn không chứng minh đó là bản phát hành nên cài, không thay SBOM/advisory/source-hook review hoặc sandbox test. Không thực thi install/build script của bốn repo. Lựa chọn trước mắt là giữ adapter layer nhẹ; chỉ thêm engine khi cần và đủ security/config gate.

## Contract chung

Input bắt buộc: contract_version, authenticated project scope/capabilities, task_id/run_id/attempt fence, input artifact/version refs, deadline, budget reservation, allowed sources/destinations và idempotency key khi cần. Backend giải secret_ref trong môi trường riêng của adapter; không đưa secret vào model input/artifact/log. Model/website không tự sửa project_id hoặc grant capabilities.

Output bắt buộc: status, observed_at UTC, provider/adapter pin, artifact/evidence refs, usage actual hoặc unknown, sanitized error code, checkpoint/reconciliation metadata. Chỉ succeeded khi có bằng chứng đúng contract; missing config=blocked, không success với fixture. Test fixtures phải có nhãn và dùng DB/profile/destination test riêng.

Error taxonomy: configuration_missing, permission_denied, budget_exhausted, source_blocked, source_unavailable, timeout_before_dispatch, ambiguous_after_dispatch, invalid_output, cancelled, dependency_not_ready. Retry chỉ khi chứng minh chưa external dispatch hoặc provider có idempotency/reconcile đã kiểm; unknown external outcome phải blocked/reconcile. Cancellation ngừng ở safe checkpoint và fence output, không hứa đảo ngược side effect.

## Research / Search / Crawl

Search(query, project_scope, allowed_domains, limit, deadline) trả URLs/snippets cùng query/location/language/time/provider metadata; snippet không được gán fetched snapshot. Crawl(url, policy, deadline, byte/page limits) kiểm DNS và redirect, chặn private/loopback/link-local/metadata, robots/rate limit, không cookie cá nhân hoặc code hook; trả fetch_status, canonical URL, retrieved_at, published_at nếu có, content hash, extraction method và bounded snapshot.

Research(question, evidence_requirements, search/crawl adapters, budget) trả questions, claims, supporting/contradicting evidence refs, citations mapping và gaps/limitations. URL do model sinh chưa fetch phải unverified; không dùng nguồn trích lẫn nhau làm nhiều bằng chứng độc lập. Thành công network fetch không tự chứng minh claim đúng. GPT Researcher/Crawl4AI nếu được dùng phải chuyển output về chính evidence store này.

## Analytics / SEO

ReadMetrics(property, verified_connection_ref, date_range, dimensions) trả observed metric values, source/property/query/date/timezone/retrieved_at, API response/snapshot hash và limitations. Missing GSC/GA4/SERP credential hoặc property authorization → blocked; public crawl nếu có không thay thế private analytics. Strategy/experiment giữ riêng observation, hypothesis, expected direction, risk/effort, metric/baseline/comparison và rollback, không guarantee ranking.

## Publishing / Drive / Zalo / n8n / OpenClaw

ExternalWrite(approval_id, exact artifact version/hash, project, action, destination, schedule, idempotency_key) bắt buộc authorization/tool/budget/current approval validation ngay trước dispatch. Approve text mới không được dùng approval ảnh/page/schedule cũ. Receipt cần actual remote ID/URL/status; timeout sau dispatch tạo reconciliation record, không blind retry.

Webhook/Event input xác thực service identity, HMAC/timestamp/nonce khi từ nguồn ngoài; dedup theo project/source/event ID trước tạo task. n8n/OpenClaw gọi API scope phù hợp, không giữ state domain cạnh tranh. Zalo message/project mapping phải hỏi lại khi mơ hồ; không dùng nhóm chat như bằng chứng mọi người được quyền project. Không tự bật connector khi người dùng chỉ thêm tài liệu hoặc cấp token cho dịch vụ khác.

## Nghiệm thu adapter

Contract + authorization/isolation + timeout/dedup/cancel/budget + adversarial input + secret redaction tests; sau đó ≥1 live call/read hoặc sandbox write thực được phép, kiểm output refs/actual usage/receipt. R01 hoàn thành review/quyết định/contracts; không vì vậy đánh dấu R03/R06 integration hoàn thành. Nếu chưa credential, tiếp tục module độc lập nhưng giữ integration blocked.
