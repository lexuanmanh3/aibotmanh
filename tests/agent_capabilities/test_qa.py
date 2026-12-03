import json

from fastapi import HTTPException

from aibotmanh.agents.content import finalize_draft, prepare_draft
from aibotmanh.agents.qa import Criteria, review_draft

from .fixtures import Workspace


class QACapabilityTests(Workspace):
    def draft(self, parts):
        brief = prepare_draft(self.db, self.editor, 1, self.task())
        return finalize_draft(self.editor, brief, json.dumps({'parts': parts}))

    def test_finds_copy_policy_errors_and_open_evidence_gap(self):
        draft = self.draft([{'kind': 'copy', 'text': 'TEST FIXTURE: giảm 50% chi phí'},
                            {'kind': 'gap', 'text': 'Thiếu nguồn cho hiệu quả.'}])
        result = review_draft(self.db, self.reader, draft, Criteria(('Chào bạn',), ('chi phí',), 20))
        self.assertEqual(result.status, 'needs_revision')
        self.assertEqual({finding.code for finding in result.findings}, {'too_long', 'missing_required_phrase',
                         'prohibited_phrase', 'open_evidence_gap', 'uncited_factual_signal'})
        self.assertEqual(result.draft_sha256, draft.content_hash)
        self.assertTrue(result.owner_review_required)

    def test_rechecks_claim_source_and_does_not_claim_semantic_verification(self):
        item = self.knowledge()
        draft = self.draft([{'kind': 'claim', 'text': 'Giao thứ Ba.', 'source_id': item['version_id'],
                             'quote': 'Logistics fixture giao ngày thứ Ba.'}])
        result = review_draft(self.db, self.reader, draft, Criteria())
        self.assertEqual((result.status, result.evidence_review_parts), ('needs_evidence_review', (1,)))
        with self.db:
            self.db.execute('UPDATE knowledge_items SET expires_at=1 WHERE id=?', (item['id'],))
        result = review_draft(self.db, self.reader, draft, Criteria())
        self.assertEqual(result.status, 'needs_revision')
        self.assertEqual(result.findings[0].code, 'unsupported_claim')
        self.assertEqual(self.db.execute('SELECT count(*) FROM approvals').fetchone()[0], 0)

    def test_scope_and_clean_copy_owner_review(self):
        draft = self.draft([{'kind': 'copy', 'text': 'Mời bạn đọc tiếp.'}])
        result = review_draft(self.db, self.reader, draft, Criteria(('ĐỌC TIẾP',)))
        self.assertEqual(result.status, 'ready_for_owner_review')
        with self.assertRaises(HTTPException):
            review_draft(self.db, type(self.editor)(owner=False, project_id=self.other, role='editor'), draft, Criteria())
