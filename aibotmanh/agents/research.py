"""Compile evidence from existing, project-scoped public crawl reports."""

from dataclasses import dataclass
import math
import re

from aibotmanh.research import reports

from ._inputs import check_sha256, clean, scoped_project, source_url


@dataclass(frozen=True)
class CrawlPage:
    project_id: int
    run_id: str
    url: str
    fetched_at: float
    body_sha256: str
    content_type: str
    title: str
    h1: str
    excerpt: str
    description: str | None = None


@dataclass(frozen=True)
class Observation:
    source: CrawlPage
    quote: str


@dataclass(frozen=True)
class ResearchReport:
    status: str
    project_id: int
    question: str
    observations: tuple[Observation, ...]
    gaps: tuple[str, ...]
    verification: str = 'untrusted_fetched_not_owner_confirmed'


def _page(project_id, run_id, record):
    if record['http_status'] != 200 or record['source_status'] != 'fetched_public_https':
        return None
    observed = record['fetched_at']
    if type(observed) not in (float, int) or not math.isfinite(observed) or observed <= 0:
        return None
    url = source_url(record['url'])
    if not url.startswith('https://'):
        return None
    check_sha256(record['body_sha256'])
    fields = [clean(record[key], limit) if record[key] else '' for key, limit in
              (('title', 300), ('h1_text', 1000), ('excerpt', 12000))]
    content_type = clean(record['content_type'], 100)
    description = record.get('description')
    if isinstance(description, str):
        description = clean(description, 1000) if description.strip() else ''
    else:
        description = None
    return CrawlPage(project_id, run_id, url, observed, record['body_sha256'], content_type, *fields, description)


def load_pages(connection, principal, project_id, run_ids=()):
    """Return successful pages and gaps from up to 20 selected or recent runs."""
    scoped_project(connection, principal, project_id)
    if len(run_ids) > 20 or isinstance(run_ids, str):
        raise ValueError('Chọn tối đa 20 lượt crawl.')
    selected = {clean(run_id, 100) for run_id in run_ids}
    runs = reports(connection, project_id, limit=100 if selected else 20)
    if selected:
        runs = [run for run in runs if run['id'] in selected]
    gaps = []
    if selected - {run['id'] for run in runs}:
        gaps.append('Một số lượt crawl đã chọn không có trong lịch sử gần đây của dự án.')
    pages = {}
    for run in runs:
        report = run['report']
        if run['status'] != 'completed':
            gaps.append('Có lượt crawl bị chặn, đang chạy hoặc thiếu một phần dữ liệu.')
        if run['status'] not in ('completed', 'partial') or report.get('kind') != 'public_crawl_evidence':
            continue
        for record in report['pages']:
            page = _page(project_id, run['id'], record)
            if page is not None:
                pages.setdefault(page.url, page)
    return tuple(pages.values()), tuple(dict.fromkeys(gaps))


def build_report(connection, principal, project_id, question, *, run_ids=(), required_quotes=1):
    question = clean(question, 4000)
    if type(required_quotes) is not int or not 1 <= required_quotes <= 20:
        raise ValueError('Cần từ 1 đến 20 nguồn có trích đoạn.')
    pages, gaps = load_pages(connection, principal, project_id, run_ids)
    terms = _terms(question) - {'cho', 'của', 'trong', 'nghiên', 'cứu', 'tìm', 'nguồn', 'research', 'what', 'the', 'for'}
    ranked = []
    for page in pages:
        sentences = re.split(r'(?<=[.!?])\s+', page.excerpt)
        candidates = (part.strip() for sentence in sentences for part in _quote_windows(sentence))
        quote = max(candidates, key=lambda value: len(terms & _terms(value)), default='')
        score = len(terms & _terms(quote))
        if score:
            ranked.append((score, Observation(page, quote)))
    # Syndicated copies of a fetched body do not improve coverage.
    quotes = {}
    seen_quotes = set()
    for _, observation in sorted(ranked, key=lambda item: item[0], reverse=True):
        identity = observation.quote.casefold()
        if identity not in seen_quotes:
            quotes.setdefault(observation.source.body_sha256, observation)
            seen_quotes.add(identity)
    observations = tuple(quotes.values())[:20]
    if len(observations) < required_quotes:
        return ResearchReport('blocked', project_id, question, observations,
                              gaps + ('Thiếu nguồn public đã fetch có trích đoạn liên quan.',))
    return ResearchReport('review', project_id, question, observations, gaps)


def _terms(value):
    return set(re.findall(r'[^\W_]{2,}', value.casefold()))


def _quote_windows(sentence):
    # Keep quoted text verbatim and search beyond the first part of a long excerpt.
    for start in range(0, len(sentence), 500):
        yield sentence[start:start + 650]
