# R03 — public crawl có nguồn thật

Phần này đã chạy: owner cấu hình domain chính xác theo project, đọc 1–5 seed URL HTTPS và lưu crawl report. Đây là lát cắt R03, chưa nghiệm thu autonomous research, discovery/search hoặc GSC/GA4/SERP.

## Sử dụng và dữ liệu

Dashboard → Research / SEO → nhập domain không scheme/path/port/wildcard, xác nhận quyền đọc công khai, bật nguồn → nhập URL mỗi dòng → crawl. Chỉ owner configure/run; credential project chỉ đọc settings/reports trong scope. API GET/PUT `/api/research/settings` và GET/POST `/api/research/runs`, đều cần project_id và auth.

Schema v7 thêm research_settings/version, runs/lease và request ledger. Mỗi run giữ policy version, một active run/project, cooldown 30 giây, tối đa 40 HTTP attempts/giờ/project (gồm robots, redirect và lần lỗi DNS). Không reset quota từ UI. DNS/timeout không tự retry. Lease hết hạn cần lần chạy mới do owner yêu cầu; completion cũ bị fence và trạng thái blocked được commit trước trả 409. Đổi policy/disable/pause ngăn lần dispatch tiếp và loại completion; không đảo ngược request đã gửi.

Report lưu source URL, fetched_at, HTTP status, raw-body SHA256/bytes, title/description/H1/excerpt tối đa 12000 ký tự và robots metadata. Nội dung là untrusted_fetched_not_owner_confirmed, không tự nhập/confirm Knowledge hoặc gửi model. GSC/GA4/SERP ghi blocked vì chưa có adapter/property/credential được xác minh; không tạo traffic/ranking giả.

## Ranh giới mạng và parser

- Chỉ HTTPS:443, không userinfo/query/fragment, literal IP, control characters, backslash hoặc dot traversal. Quét secret ở cả raw và decoded URL/content trước persistence.
- Kiểm toàn bộ DNS answers: public, không multicast/reserved/site-local/loopback/private/link-local/mapped/6to4/Teredo/NAT64. Socket nối numeric IP đã duyệt; TLS vẫn xác minh hostname/SNI gốc. Không dùng proxy môi trường, cookie, Authorization hoặc JavaScript.
- Mỗi redirect kiểm lại allowlist, DNS và robots. Tối đa 3 redirect; tối đa 1 MiB/body, identity encoding, charset allowlist, kiểm Content-Length thiếu dữ liệu. Socket/DNS timeout 5 giây; DNS tối đa 2 daemon lookup chờ, response đọc khoảng 10 giây; deadline 60 giây được kiểm trước request tiếp. Đây không phải hard wall-clock/RSS sandbox: request đang diễn ra có thể vượt soft deadline, vẫn bị lease fence trước persistence.
- Robots đọc trước page, 404/410 là missing được ghi rõ; 401/403/429/5xx hoặc type không phải text/plain không cho đọc page. Hỗ trợ wildcard `*`/end `$` và encoded literal `$`; tối đa 200 Disallow rules, 2000 chars/rule. Dùng chính sách bảo thủ: mọi Disallow của mọi UA đều được áp dụng, Allow không nới Disallow. Có thể chặn nhiều hơn server yêu cầu; **không tuyên bố đầy đủ RFC9309**. Crawl-delay/request-rate áp dụng qua redirect, tối thiểu 1 giây từ lúc response trước hoàn tất; delay >5 giây thì blocked trong slice này.

Thiết kế tham chiếu chính thức: [OWASP SSRF](https://cheatsheetseries.owasp.org/cheatsheets/Server_Side_Request_Forgery_Prevention_Cheat_Sheet.html), [RFC9309](https://www.rfc-editor.org/rfc/rfc9309.html), [Python3.14 HTTP](https://docs.python.org/3.14/library/http.client.html), [robotparser](https://docs.python.org/3.14/library/urllib.robotparser.html), [fnmatch](https://docs.python.org/3.14/library/fnmatch.html). Không cài framework ngoài hoặc browser crawler trong slice này. Quy tắc runtime cụ thể là lựa chọn triển khai được kiểm thử, không phải chứng nhận bảo mật từ các nguồn trên.

## Bằng chứng VIMICRO và nghiệm thu

Owner đã cung cấp `https://vimicro.vn/` trong phiên phát triển. Lần thử đầu dừng tại wildcard robots; sau bổ sung parser, [live probe](reports/vimicro-public-crawl.json) ghi homepage HTTP200, 370040 bytes, timestamp/title/hash và robots hash thật, không snapshot/excerpt/contacts trong Git. Đây là quan sát một trang tại một thời điểm, không inventory toàn site hoặc xác minh claim sản phẩm.

82 regression, 23 HTTP, 23 Edge checks được dùng cho release slice; model/browser fixtures ghi rõ, live crawl là probe riêng. Reviewer độc lập tái hiện/kiểm lại SSRF special IPv6, percent-secret/robots anchor, incomplete HTTP, HTML malformed, delay và completion rollback. R03 vẫn unchecked: còn discovery/search, analytics adapters, report claim/evidence tổng hợp và pilot SEO đầy đủ.

Chạy lại live probe chỉ khi được owner cho phép:

```powershell
.\.venv\Scripts\python.exe scripts/probe_public_crawl.py --domain vimicro.vn --summary-file docs/reports/vimicro-public-crawl.json
```

Probe dùng database tạm và dọn sau chạy, không cấu hình database nghiệp vụ hoặc giả số liệu analytics. Report runtime ở DB riêng không đưa lên Git. Không coi probe thành quyền tự động crawl domain khác.
