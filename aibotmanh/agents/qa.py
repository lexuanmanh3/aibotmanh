"""Review an exact draft with deterministic checks independent of its author."""

from dataclasses import dataclass
import re
import time
from unicodedata import normalize

from fastapi import HTTPException

from aibotmanh.policy import require_tool
from ._inputs import clean, reject_encoded_secrets, scoped_task, sha256


_FACTUAL_SIGNAL = re.compile(r'\d+(?:[.,]\d+)?\s*(?:%|phần trăm|kg\b|mg\b|ha\b)|'
                             r'\b(?:cam kết|bảo đảm|đảm bảo|chữa khỏi|đứng đầu|guaranteed)\b')


@dataclass(frozen=True)
class Criteria:
    required_phrases: tuple[str, ...] = ()
    prohibited_phrases: tuple[str, ...] = ()
    max_characters: int = 12000

    def __post_init__(self):
        if type(self.max_characters) is not int or not 1 <= self.max_characters <= 12000:
            raise ValueError('Giới hạn độ dài QA không hợp lệ.')
        for field in ('required_phrases', 'prohibited_phrases'):
            values = getattr(self, field)
            if isinstance(values, str) or len(values) > 40:
                raise ValueError('Mỗi nhóm tiêu chí nhận tối đa 40 cụm từ.')
            object.__setattr__(self, field, tuple(clean(value, 200) for value in values))


@dataclass(frozen=True)
class Finding:
    code: str
    fix: str
    part: int | None = None


@dataclass(frozen=True)
class Review:
    status: str
    project_id: int
    task_id: int
    draft_sha256: str
    findings: tuple[Finding, ...]
    evidence_review_parts: tuple[int, ...]
    owner_review_required: bool = True


def review_draft(connection, principal, draft, criteria):
    task = scoped_task(connection, principal, draft.project_id, draft.task_id)
    if task['agent'] != 'content':
        raise ValueError('QA cần bản nháp của nhiệm vụ Content.')
    reject_encoded_secrets(draft.artifact_text())
    sources = _current_sources(connection, draft)
    copy = '\n'.join(part.text for part in draft.parts if part.kind != 'gap')
    normalized = _normalized(copy)
    findings = []
    evidence_review = []
    if not copy.strip():
        findings.append(Finding('empty_draft', 'Bổ sung nội dung cho bản nháp.'))
    if len(copy) > criteria.max_characters:
        findings.append(Finding('too_long', f'Rút gọn bản nháp còn tối đa {criteria.max_characters} ký tự.'))
    for phrase in criteria.required_phrases:
        if _normalized(phrase) not in normalized:
            findings.append(Finding('missing_required_phrase', f'Bổ sung cụm từ “{phrase}”.'))
    for phrase in criteria.prohibited_phrases:
        if _normalized(phrase) in normalized:
            findings.append(Finding('prohibited_phrase', f'Bỏ hoặc sửa cụm từ “{phrase}”.'))
    for index, part in enumerate(draft.parts, start=1):
        if part.kind == 'gap':
            findings.append(Finding('open_evidence_gap', 'Bổ sung nguồn cho phần còn thiếu hoặc bỏ phần đó.', index))
        elif part.kind == 'copy' and _FACTUAL_SIGNAL.search(_normalized(part.text)):
            findings.append(Finding('uncited_factual_signal', 'Xác minh và dẫn nguồn cho số liệu hoặc cam kết, hoặc bỏ câu.', index))
        elif part.kind == 'claim':
            if _valid_citation(part.citation, sources):
                evidence_review.append(index)
            else:
                findings.append(Finding('unsupported_claim', 'Đối chiếu claim với phiên bản nguồn còn hiệu lực.', index))
    if findings:
        status = 'needs_revision'
    else:
        status = 'needs_evidence_review' if evidence_review else 'ready_for_owner_review'
    return Review(status, draft.project_id, draft.task_id, draft.content_hash, tuple(findings), tuple(evidence_review))


def _normalized(value):
    return ' '.join(normalize('NFC', value).casefold().split())


def _current_sources(connection, draft):
    citations = {part.citation.source_id for part in draft.parts if part.kind == 'claim' and part.citation is not None}
    if not citations:
        return {}
    try:
        require_tool(connection, draft.project_id, 'knowledge.read')
    except HTTPException as error:
        if error.status_code != 403:
            raise
        return {}
    placeholders = ','.join('?' for _ in citations)
    rows = connection.execute(f'''SELECT v.id, v.content, v.content_hash, v.source_url, v.source_label, v.source_status
        FROM knowledge_versions v JOIN knowledge_items k ON k.id=v.item_id AND k.project_id=v.project_id
        WHERE k.project_id=? AND k.status='confirmed' AND k.confirmed_by='owner'
          AND (k.expires_at IS NULL OR k.expires_at>?) AND k.current_version=v.id
          AND v.id IN ({placeholders})''', (draft.project_id, time.time(), *citations)).fetchall()
    return {row['id']: row for row in rows if sha256(row['content']) == row['content_hash']}


def _valid_citation(citation, sources):
    if citation is None:
        return False
    source = sources.get(citation.source_id)
    return (source is not None and len(citation.quote.split()) >= 3 and citation.quote in source['content']
            and (citation.content_hash, citation.url, citation.label, citation.source_status, citation.verification)
            == (source['content_hash'], source['source_url'] or None, source['source_label'],
                source['source_status'], 'owner_attestation'))
