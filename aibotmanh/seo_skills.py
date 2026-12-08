"""Reviewed SEO workflows. Upstream skill text is reference material only."""

from collections import Counter
from itertools import islice

from aibotmanh.agents._inputs import json_text, sha256
from aibotmanh.agents.research import load_pages


_UPSTREAM = 'https://github.com/coreyhaines31/marketingskills/blob/b985a4d730746020a35e0cc5b40b41ce09b296d4'
_CHECKS = {
    'title': ('Nội dung title trống trong bản trích xuất.', 'Cao', 'Kiểm tra thẻ title và mô tả đúng nội dung trang.'),
    'h1': ('Nội dung H1 trống trong bản trích xuất.', 'Vừa', 'Kiểm tra tiêu đề chính hiển thị của trang.'),
    'description': ('Meta description trống trong bản trích xuất.', 'Thấp', 'Viết mô tả riêng cho trang nếu phù hợp.'),
}
_DUPLICATE_TITLE = ('Cùng title với URL khác trong mẫu đã lưu.', 'Vừa',
                    'Đối chiếu nội dung và canonical trước khi đề xuất title riêng.')
_AUDIT = {
    'id': 'seo-audit',
    'label': 'Kiểm tra SEO kỹ thuật',
    'version': '1.0.0',
    'upstream_version': '2.2.13',
    'source': f'{_UPSTREAM}/skills/seo-audit/SKILL.md',
    'license': 'MIT',
    'scope': 'Đọc metadata đã crawl của dự án. Kiểm title, H1, meta description và title trùng.',
    'page_limit': 25,
    'checks': _CHECKS,
    'duplicate_title': _DUPLICATE_TITLE,
}
AUDIT_SHA256 = sha256(json_text(_AUDIT))
_CANDIDATES = (
    ('site-architecture', 'Cấu trúc và liên kết nội bộ', '2.1.3', 'Cần danh mục trang và dữ liệu liên kết nội bộ.'),
    ('schema', 'Dữ liệu có cấu trúc', '2.0.5', 'Cần trích xuất và kiểm chứng dữ liệu có cấu trúc của trang.'),
    ('content-strategy', 'Chiến lược nội dung', '2.1.8', 'Cần dữ liệu truy vấn và nguồn nội dung đã xác nhận.'),
    ('analytics', 'Đo lường SEO', '2.3.0', 'Cần nguồn Search Console hoặc GA4 đã xác minh.'),
)


def catalog():
    fields = ('id', 'label', 'version', 'upstream_version', 'source', 'license', 'scope')
    audit = {field: _AUDIT[field] for field in fields}
    return [
        {**audit, 'status': 'available', 'sha256': AUDIT_SHA256},
        *({'id': name, 'label': label, 'upstream_version': version, 'status': 'candidate',
           'source': f'{_UPSTREAM}/skills/{name}/SKILL.md', 'scope': scope, 'license': 'MIT'}
          for name, label, version, scope in _CANDIDATES),
    ]


def _finding(field, code, check):
    observation, priority, recommendation = check
    return {'field': field, 'code': code, 'observation': observation,
            'priority': priority, 'recommendation': recommendation}


def audit(connection, principal, project_id, expected_sha256):
    if expected_sha256 != AUDIT_SHA256:
        return {'status': 'blocked', 'reason': 'Phiên bản Skill đã đổi. Tạo lượt kiểm tra mới.'}

    pages, gaps = load_pages(connection, principal, project_id)
    limit = _AUDIT['page_limit']
    html = tuple(islice((page for page in pages if page.content_type in ('text/html', 'application/xhtml+xml')), limit + 1))
    if len(html) > limit:
        gaps += (f'Báo cáo giới hạn ở {limit} trang HTML từ lịch sử crawl gần đây.',)
    html = html[:limit]
    # The crawler clips titles at 300 characters. A shared prefix is not a duplicate title.
    titles = {page.url: ' '.join(page.title.casefold().split()) for page in html if 0 < len(page.title) < 300}
    title_counts = Counter(titles.values())
    results = []
    for page in html:
        findings = [_finding(field, 'missing', check) for field, check in _CHECKS.items()
                    if getattr(page, field) == '']
        if title_counts[titles.get(page.url)] > 1:
            findings.append(_finding('title', 'duplicate_in_sample', _DUPLICATE_TITLE))
        results.append({'url': page.url, 'run_id': page.run_id, 'fetched_at': page.fetched_at,
                        'body_sha256': page.body_sha256, 'findings': findings,
                        'unobserved_fields': ['description'] if page.description is None else []})
    if not results:
        gaps += ('Chưa có trang HTML crawl thành công trong dự án. Xem Research / SEO để thu thập nguồn.',)
    return {
        'status': 'review' if results else 'blocked',
        'skill': {'id': _AUDIT['id'], 'version': _AUDIT['version'], 'sha256': expected_sha256},
        'pages_checked': len(results),
        'pages': results,
        'gaps': gaps + ('Phạm vi là HTML đã lưu. Chưa kiểm kết quả sau khi chạy JavaScript, canonical, index hoặc thứ hạng.',
                        'Chưa có dữ liệu Search Console, GA4 hoặc SERP trong lượt kiểm tra này.'),
    }
