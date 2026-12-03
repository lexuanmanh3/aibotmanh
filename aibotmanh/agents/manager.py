"""Build a bounded, advisory plan using the existing project resolver."""

from dataclasses import dataclass
import re
import unicodedata

from aibotmanh.manager import resolve

from ._inputs import clean


@dataclass(frozen=True)
class Step:
    agent: str
    output: str
    depends_on: tuple[str, ...] = ()


@dataclass(frozen=True)
class Plan:
    status: str
    project_id: int | None
    steps: tuple[Step, ...] = ()
    blocked_actions: tuple[str, ...] = ()
    message: str = ''
    candidates: tuple[tuple[int, str], ...] = ()


_TERMS = {
    'research': ('nghiên cứu', 'tìm nguồn', 'bằng chứng', 'đối thủ', 'research'),
    'seo': ('seo', 'ranking', 'xếp hạng', 'gsc', 'ga4', 'serp', 'internal link'),
    'content': ('viết', 'bản nháp', 'nội dung', 'headline', 'soạn', 'biên tập', 'content'),
    'design': ('thiết kế', 'làm ảnh', 'tạo ảnh', 'hình ảnh', 'thumbnail', 'minh họa'),
    'qa': ('kiểm duyệt', 'rà soát', 'kiểm tra bản nháp', 'qa'),
    'learning': ('học từ phản hồi', 'rút kinh nghiệm', 'đề xuất quy tắc', 'learning'),
    'publish': ('đăng bài', 'đăng lên', 'xuất bản', 'publish'),
}


def plan_request(connection, principal, request, project_id=None, *, review_existing=False):
    request = unicodedata.normalize('NFC', clean(request, 8000))
    project = resolve(connection, principal, request, project_id)
    if project['status'] == 'needs_clarification':
        candidates = tuple((row['id'], row['name']) for row in project['candidates'])
        return Plan('needs_clarification', None, message=project['message'], candidates=candidates)

    lower = request.casefold()
    selected = {role for role, terms in _TERMS.items() if any(
        re.search(r'(?<!\w)' + re.escape(term) + r'(?!\w)', lower) for term in terms
    )}
    if review_existing:
        selected.discard('content')
        selected.add('qa')
    unavailable = {'publish': 'publish_requires_approved_artifact_and_adapter',
                   'design': 'image_generation_requires_adapter'}
    blocked = tuple(reason for role, reason in unavailable.items() if role in selected)
    steps = []

    def add(role, output, predecessors=()):
        dependencies = tuple(step.agent for step in steps if step.agent in predecessors)
        steps.append(Step(role, output, dependencies))

    if 'research' in selected or ('content' in selected and selected & {'design', 'publish'}):
        add('research', 'Báo cáo trích dẫn nguồn và nêu phần thiếu bằng chứng.')
    if 'seo' in selected:
        add('seo', 'Phân tích dữ liệu có nguồn và đề xuất giả thuyết.', ('research',))
    if 'content' in selected:
        add('content', 'Bản nháp theo dự án và nguồn cho từng claim.', ('research', 'seo'))
    if 'design' in selected:
        add('design', 'Brief ảnh và đầu ra theo hợp đồng adapter.', ('content',))
    if selected & {'qa', 'content'}:
        add('qa', 'Kiểm tra bản nháp Content theo tiêu chí độc lập trước khi owner duyệt.', ('content',))
    if 'learning' in selected:
        add('learning', 'Đề xuất từ phản hồi đã ghi nhận, đánh giá và chờ owner.', ('qa',))
    if not steps:
        return Plan('blocked' if blocked else 'needs_clarification', project['project_id'],
                    blocked_actions=blocked, message='Vui lòng xác định đầu ra cần chuẩn bị.')
    return Plan('planned', project['project_id'], tuple(steps), blocked)
