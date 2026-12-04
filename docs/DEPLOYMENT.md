# DEPLOYMENT — AIBotManh + OpenClaw trên Linux VPS

Trạng thái: **tài liệu thiết kế; chưa triển khai.** Không có VPS, Docker hoặc production nào được
dựng trong phiên này. Các dữ kiện OpenClaw lấy từ docs chính thức và PoC local
([OPENCLAW_RESEARCH](OPENCLAW_RESEARCH.md)); phần AIBotManh dựa trên `Dockerfile`/`compose.yaml`
hiện có nhưng container chưa được build/chạy (F05 vẫn BLOCKED).

## 1. Kiến trúc mục tiêu

- Một VPS Linux (x86_64 hoặc arm64) chạy Docker Engine + Compose.
- Hai service AIBotManh: `api` (uvicorn) và `worker` (queue), dùng chung volume SQLite.
- Một service OpenClaw Gateway chỉ bind `127.0.0.1:18789` hoặc network nội bộ Docker.
- Reverse proxy (Caddy/Nginx) chỉ expose HTTPS cho AIBotManh dashboard; **không** expose Gateway.
- Backup: volume SQLite của AIBotManh và volume state OpenClaw (`/home/node/.openclaw`).

## 2. Phiên bản và image

| Thành phần | Quy tắc |
|---|---|
| OpenClaw | Pin tag version cụ thể (`ghcr.io/openclaw/openclaw:<version>`), ghi digest; không dùng `latest` |
| Node (nếu chạy bare) | ≥ 24.22.1 trên dòng 24.x hoặc ≥ 26.12.1 — bản 24.19.0 đã cảnh báo TLS eMudhra |
| AIBotManh base image | Pin digest trong `Dockerfile` build arg; review trước khi build |
| Python | 3.14 theo lock hiện có |

## 3. Cấu hình OpenClaw tối thiểu

```json5
{
  gateway: {
    mode: "local",
    bind: "loopback",          // hoặc private network nội bộ Docker
    port: 18789,
    auth: { mode: "token", token: "${OPENCLAW_GATEWAY_TOKEN}" }
  },
  models: {
    providers: {
      vilao: {
        api: "openai-completions",
        baseUrl: "${VILAO_BASE_URL}",
        apiKey: "${VILAO_API_KEY}",
        models: [{ id: "${VILAO_MODEL_ID}", name: "Vilao" }]
      }
    }
  }
}
```

- Token ≥ 24 ký tự, sinh bằng `openclaw doctor --generate-gateway-token`; lưu trong secret store
  của VPS, không commit, không log.
- `openclaw security audit` phải sạch cảnh báo trước khi mở service.
- Không bật channel công khai (Telegram/Zalo/WhatsApp) nếu chưa có allowlist/pairing.

## 4. Docker

```bash
export OPENCLAW_IMAGE="ghcr.io/openclaw/openclaw:<pinned-version>"
docker compose up -d openclaw-gateway
```

- Container chạy user `node` (không root); mount state vào `/home/node/.openclaw` với UID/GID đúng.
- Hỗ trợ read-only root theo mount table chính thức (`/state`, workspace, `/tmp` tmpfs).
- Một Gateway replica cho mỗi state volume; thay container theo kiểu stop-first.
- Exit code `78` = migration không an toàn: dừng, không xóa state/lock để "sửa".
- Nếu VPS public: cấu hình firewall `DOCKER-USER`, chỉ mở 443 cho reverse proxy.

## 5. Bảo mật bắt buộc

1. Gateway không public; kiểm tra `ss -ltnp` chỉ thấy 127.0.0.1/private IP.
2. `APP_TOKEN` owner và credential project chỉ trong env/secret store.
3. Agent có tool exec: bật `sandbox.mode` và giới hạn `tools.allow/deny`; workspace không phải
   hard sandbox.
4. Không cấp Docker socket hoặc full filesystem cho agent.
5. Approval/publish vẫn do AIBotManh quyết định; OpenClaw không tự gửi/publish.
6. Log OpenClaw có thể chứa nội dung hội thoại: giới hạn quyền đọc, không đưa vào Git.
7. `.env`, DB, token, transcript không commit; kiểm tra `scripts/check_repository.py` trước push.

## 6. Backup / restore

- AIBotManh: dùng `scripts/backup_database.py` sẵn có; kiểm restore trên máy tách biệt.
- OpenClaw: snapshot volume state (SQLite session + config + credentials) khi Gateway dừng hoặc
  dùng backup nhất quán; không copy khi đang ghi.
- Diễn tập restore định kỳ; ghi kết quả thật, không tuyên bố đã kiểm khi chưa chạy.

## 7. Monitoring

- AIBotManh: `/ready`, System Auditor (`scripts/system_auditor.py`), queue/budget checks.
- OpenClaw: `/healthz`, `/startupz`, `/readyz`; Prometheus `/api/diagnostics/prometheus` (có auth)
  cùng cổng 18789 — scrape nội bộ, không mở public.
- Cảnh báo khi Gateway mất kết nối, khi run `ambiguous_after_dispatch`, khi budget gần cạn.

## 8. Chưa kiểm chứng

- Chưa build/chạy container AIBotManh trên VPS.
- Chưa chạy OpenClaw bằng Docker (máy phát triển không có Docker daemon).
- Chưa có reverse proxy/TLS/firewall thật, chưa diễn tập backup/restore.
- Chưa test tải, chưa test nhiều project đồng thời.
