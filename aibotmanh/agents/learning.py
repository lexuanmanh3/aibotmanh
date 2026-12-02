"""Prepare, evaluate and owner-review a narrowly scoped feedback proposal."""

from dataclasses import asdict, dataclass
from unicodedata import normalize

from fastapi import HTTPException

from aibotmanh.auth import authorize, owner_only

from ._inputs import ArtifactRef, clean, json_text, read_artifact, scoped_task, sha256


@dataclass(frozen=True)
class Proposal:
    project_id: int
    task_id: int
    artifact: ArtifactRef
    feedback_id: int
    feedback_created_at: str
    feedback_sha256: str
    rule: str
    phrase: str
    status: str = 'candidate'
    feedback_link: str = 'owner_linked'

    @property
    def sha256(self):
        return sha256(json_text(asdict(self)))


@dataclass(frozen=True)
class Example:
    id: str
    applies: bool
    baseline: str
    candidate: str


@dataclass(frozen=True)
class CaseResult:
    id: str
    applies: bool
    baseline_passed: bool
    candidate_passed: bool
    input_sha256: str


@dataclass(frozen=True)
class Evaluation:
    proposal_sha256: str
    cases: tuple[CaseResult, ...]
    passed: bool

    @property
    def sha256(self):
        return sha256(json_text(asdict(self)))


@dataclass(frozen=True)
class Decision:
    status: str
    project_id: int
    proposal_sha256: str
    evaluation_sha256: str
    owner_attestation: str


def propose(connection, principal, project_id, task_id, *, artifact_id, feedback_id, rule, phrase):
    """The owner identifies which immutable draft elicited the stored feedback.

    Task review records currently lack a foreign key to the artifact version.
    Keep the explicit owner linkage visible in the result.
    """
    scoped_task(connection, principal, project_id, task_id, write=True)
    owner_only(principal)
    if rule not in ('include_phrase', 'exclude_phrase'):
        raise ValueError('Chỉ đề xuất quy tắc biên tập về cụm từ.')
    phrase = clean(phrase, 200)
    artifact, _ = read_artifact(connection, project_id, task_id, clean(artifact_id, 128))
    feedback = connection.execute('''SELECT feedback, created_at FROM task_reviews
        WHERE id=? AND task_id=?''', (feedback_id, task_id)).fetchone()
    if feedback is None:
        raise HTTPException(404, 'Không tìm thấy phản hồi của nhiệm vụ.')
    if artifact.created_at > feedback['created_at']:
        raise ValueError('Phiên bản xuất hiện sau thời điểm ghi phản hồi.')
    note = feedback['feedback']
    clean(note, 4000)
    if _normalized(phrase) not in _normalized(note):
        raise ValueError('Cụm từ đề xuất cần xuất hiện trong phản hồi đã lưu.')
    return Proposal(project_id, task_id, artifact, feedback_id, feedback['created_at'], sha256(note), rule, phrase)


def evaluate(principal, proposal, examples):
    authorize(principal, proposal.project_id, write=True)
    if not 2 <= len(examples) <= 40:
        raise ValueError('Cần từ 2 đến 40 ca đánh giá.')
    phrase = _normalized(proposal.phrase)
    results = []
    ids = set()
    for example in examples:
        case_id = clean(example.id, 128)
        if case_id in ids or type(example.applies) is not bool:
            raise ValueError('Mỗi ca cần ID duy nhất và phạm vi áp dụng rõ ràng.')
        ids.add(case_id)
        before, after = example.baseline, example.candidate
        clean(before, 12000)
        clean(after, 12000)
        if example.applies:
            required = proposal.rule == 'include_phrase'
            baseline_passed = (phrase in _normalized(before)) == required
            candidate_passed = (phrase in _normalized(after)) == required
        else:
            # Out-of-scope examples must keep the original text.
            baseline_passed = True
            candidate_passed = before == after
        digest = sha256(json_text([case_id, example.applies, before, after]))
        results.append(CaseResult(case_id, example.applies, baseline_passed, candidate_passed, digest))
    if not any(result.applies for result in results) or all(result.applies for result in results):
        raise ValueError('Cần ca áp dụng quy tắc và ca kiểm tra nội dung ngoài phạm vi.')
    passed = any(not result.baseline_passed for result in results) and all(result.candidate_passed for result in results)
    return Evaluation(proposal.sha256, tuple(results), passed)


def owner_decide(connection, principal, proposal, examples, *, proposal_sha256, evaluation_sha256, approve, attestation):
    owner_only(principal)
    current = propose(connection, principal, proposal.project_id, proposal.task_id, artifact_id=proposal.artifact.id,
                      feedback_id=proposal.feedback_id, rule=proposal.rule, phrase=proposal.phrase)
    evaluation = evaluate(principal, current, examples)
    if proposal.sha256 != proposal_sha256 or current.sha256 != proposal_sha256 or evaluation.sha256 != evaluation_sha256:
        raise HTTPException(409, 'Phiên bản đề xuất hoặc đánh giá đã thay đổi.')
    if type(approve) is not bool:
        raise ValueError('Cần quyết định duyệt hoặc từ chối rõ ràng.')
    if approve and not evaluation.passed:
        raise HTTPException(409, 'Đề xuất phải đạt đánh giá trước khi duyệt.')
    return Decision('approved_candidate' if approve else 'rejected', proposal.project_id,
                    proposal_sha256, evaluation_sha256, clean(attestation, 2000))


def _normalized(value):
    return ' '.join(normalize('NFC', value).casefold().split())
