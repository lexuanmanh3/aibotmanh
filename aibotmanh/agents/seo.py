"""Analyze supplied observations and actual crawl metadata without analytics calls."""

from dataclasses import dataclass
from datetime import date
import math

from ._inputs import check_sha256, clean, source_url
from .research import CrawlPage, load_pages


_METRICS = {
    'gsc': {'clicks', 'impressions', 'ctr', 'average_position'},
    'ga4': {'sessions', 'key_events'},
    'serp': {'position'},
}


@dataclass(frozen=True)
class Metric:
    """A row supplied by the caller from a named export or measurement record."""

    project_id: int
    platform: str
    name: str
    scope: str
    series: str
    start: date
    end: date
    value: float | int
    source_ref: str
    source_sha256: str

    def __post_init__(self):
        if type(self.project_id) is not int or self.project_id < 1:
            raise ValueError('Cần định danh dự án.')
        if self.name not in _METRICS.get(self.platform, ()):
            raise ValueError('Chỉ số không thuộc nguồn đã khai báo.')
        for field in ('scope', 'series', 'source_ref'):
            object.__setattr__(self, field, clean(getattr(self, field), 500))
        if '://' in self.source_ref:
            source_url(self.source_ref)
        check_sha256(self.source_sha256)
        if type(self.start) is not date or type(self.end) is not date or self.start > self.end:
            raise ValueError('Khoảng thời gian đo không hợp lệ.')
        if type(self.value) not in (int, float) or not 0 <= self.value <= 10**15 or not math.isfinite(self.value):
            raise ValueError('Giá trị chỉ số không hợp lệ.')
        if (self.name == 'ctr' and self.value > 1 or
                self.name in {'position', 'average_position'} and self.value < 1 or
                self.name in {'clicks', 'impressions', 'sessions', 'position'} and type(self.value) is not int):
            raise ValueError('Đơn vị hoặc kiểu giá trị không hợp lệ.')


@dataclass(frozen=True)
class Comparison:
    prior: Metric
    current: Metric
    delta: float | int
    hypothesis: str
    verification: str = 'provided_not_verified'


@dataclass(frozen=True)
class PageFinding:
    page: CrawlPage
    field: str
    recommendation: str


@dataclass(frozen=True)
class SEOReport:
    status: str
    project_id: int
    pages: tuple[CrawlPage, ...]
    page_findings: tuple[PageFinding, ...]
    metrics: tuple[Metric, ...]
    comparisons: tuple[Comparison, ...]
    metric_status: tuple[tuple[str, str], ...]
    gaps: tuple[str, ...]


def analyze(connection, principal, project_id, metrics=(), *, run_ids=()):
    pages, gaps = load_pages(connection, principal, project_id, run_ids)
    if len(metrics) > 200:
        raise ValueError('Mỗi báo cáo nhận tối đa 200 phép đo.')
    groups = {}
    for metric in metrics:
        if metric.project_id != project_id:
            raise ValueError('Dữ liệu chỉ số thuộc dự án khác.')
        key = metric.platform, metric.name, metric.scope, metric.series
        groups.setdefault(key, []).append(metric)

    comparisons = []
    incomparable = False
    for records in groups.values():
        records.sort(key=lambda row: row.start)
        for prior, current in zip(records, records[1:]):
            if current.start <= prior.end:
                raise ValueError('Các kỳ đo của cùng chuỗi không được chồng lấn.')
            if (prior.end - prior.start) != (current.end - current.start):
                incomparable = True
                continue
            delta = current.value - prior.value
            hypothesis = ('Kiểm tra thay đổi trang, truy vấn và mùa vụ trước khi giải thích chênh lệch.'
                          if delta else 'Hai kỳ có cùng giá trị; cần thêm quan sát trước khi kết luận.')
            comparisons.append(Comparison(prior, current, delta, hypothesis))
    if incomparable:
        gaps += ('Bỏ qua so sánh giữa các kỳ có độ dài khác nhau.',)

    checks = {'title': 'Kiểm tra và bổ sung thẻ title phù hợp.',
              'h1': 'Kiểm tra và bổ sung tiêu đề chính phù hợp.'}
    html_pages = (page for page in pages if page.content_type in ('text/html', 'application/xhtml+xml'))
    findings = tuple(PageFinding(page, field, recommendation) for page in html_pages
                     for field, recommendation in checks.items() if not getattr(page, field))
    present = {metric.platform for metric in metrics}
    statuses = tuple((platform, 'provided_not_verified' if platform in present else 'blocked_missing_source')
                     for platform in _METRICS)
    return SEOReport('review' if pages or metrics else 'blocked', project_id, pages, findings,
                     tuple(metrics), tuple(comparisons), statuses, gaps)
