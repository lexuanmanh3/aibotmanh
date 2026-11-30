# Rà soát nguồn coding worker

Kiểm tra ngày 2026-11-30. Chỉ đọc tài liệu/source/metadata công khai; không cài npm package hoặc skill bên ngoài trên máy này. Kết quả là review có giới hạn, không chứng nhận bảo mật tuyệt đối. Chỉ bật workflow khi owner cấu hình provider/secret/model và chấp thuận xử lý source tại dịch vụ tương ứng.

| Thành phần | Pin / nguồn / license | Kết quả kiểm tra |
|---|---|---|
| Codex GitHub Action | [openai/codex-action](https://github.com/openai/codex-action/tree/4aac6da4b686168e147798ca841cf64ff0f027b8), commit `4aac6da4b686168e147798ca841cf64ff0f027b8`, Apache-2.0 | Đọc action.yml, package.json, security docs và privilege/config/process/output logic. Dùng drop-sudo, proxy key riêng, generator là bước cuối, publisher khác VM. Không dùng tag trôi hoặc cài action vào local. |
| CLI | [@openai/codex 0.172.0](https://registry.npmjs.org/@openai/codex/0.172.0), [source](https://github.com/openai/codex), Apache-2.0 | Metadata đúng official source; không package lifecycle scripts/dependencies được khai báo. Package platform binaries/optional dependencies chưa được full source audit. Workflow tải package trên runner, không phải local installation. |
| Responses proxy | [@openai/codex-responses-api-proxy 0.172.0](https://registry.npmjs.org/@openai/codex-responses-api-proxy/0.172.0), official openai/codex | Metadata official source, không lifecycle scripts/dependencies được khai báo; chưa full binary audit. Action tải proxy theo cùng version. |
| Skill catalog | [openai/skills](https://github.com/openai/skills/tree/49f948faa9258a0c61caceaf225e179651397431), commit `49f948faa9258a0c61caceaf225e179651397431` | Đã liệt kê curated catalog bằng skill-installer metadata-only; gh-fix-ci/gh-address-comments hỗ trợ workflow hẹp, không tự cấp coding runtime. Không cài skill từ catalog hoặc repo khác. Skill riêng của dự án có phạm vi worker, không nhận là sản phẩm OpenAI. |
| Vilao | [website](https://vilao.ai/), [docs](https://vilao.ai/docs), [Codex guide](https://vilao.ai/docs/codex) | Website công bố API `https://api.vilao.ai/v1`, Responses và Codex guide. Trang Codex render động, chưa đọc được toàn bộ cấu hình qua text fetch. Chưa live compatibility/credit/security/data retention qualification. Secret VILAO_API_KEY chỉ gửi đến endpoint Vilao cố định; OpenAI key chỉ dùng provider OpenAI. |

Npm integrity metadata quan sát được, không khẳng định đã download và đối chiếu toàn bộ tarball/platform binary:

```text
@openai/codex@0.172.0
sha512-yHf/6wbw4Zvha2M2ylDhDrU9FgfKLYgV6xSzSjlz3gxQNsiVLkXo+fPGwBqvP0A5geLtZs9wAbq+1v7+ZVWJ0g==
@openai/codex-responses-api-proxy@0.172.0
sha512-m+5Nk0DmrCTI22L4/KC40Bxw7erD3bEfzKU+vCY2bKA1VuTmGlGeHyjEgOJpb+3u7MXxOGqCLzTkfi7RCs9vCQ==
```

Đọc GitHub public security-advisories API cho openai/codex và openai/codex-action: HTTP200, lần lượt 1 và 0 advisory công khai tại thời điểm kiểm tra. Codex có [GHSA-w5fx-fh39-j5rw](https://github.com/openai/codex/security/advisories/GHSA-w5fx-fh39-j5rw), high, sandbox writable-root bypass; CLI 0.2.0–0.38.0 bị ảnh hưởng, đã vá ở 0.39.0. Pin CLI 0.172.0 nằm ngoài range công bố này. Không diễn giải thành không còn lỗ hổng: không kiểm tất cả advisory feed, mọi dependency bắc cầu hoặc binary nền tảng. GitHub connector không hỗ trợ advisory endpoint, nên đọc public GitHub HTTPS API, không credential.

Skill-creator quick_validate đã thử nhưng không chạy vì thiếu **PyYAML (`ModuleNotFoundError: yaml`)**; không tự cài dependency ngoài review. Frontmatter name/description được đọc thủ công và skill/policy được reviewer độc lập kiểm; đây không phải kết quả pass của validator đó, cũng chưa chứng minh model thực luôn tuân thủ. Controller contract/security regression là kiểm tra thực thi riêng.

Các nguồn triển khai chính thức khác: [Codex Action docs](https://developers.openai.com/codex/github-action/), [Codex non-interactive](https://learn.chatgpt.com/docs/non-interactive-mode.md). Không cần OpenAI Agents API để gọi CLI trong GitHub runner ở lát cắt này; API/SDK sandbox có thể là adapter khác sau này. Không dùng cụm “Agents API với harness” như thể chỉ thêm một skill đã cấp quyền sửa file.
