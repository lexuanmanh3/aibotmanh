from dataclasses import replace

from fastapi import HTTPException

from aibotmanh.agents.learning import Example, evaluate, owner_decide, propose
from aibotmanh.policy import save_artifact

from .fixtures import Workspace


class LearningCapabilityTests(Workspace):
    def setUp(self):
        super().setUp()
        self.task_id = self.task()
        with self.db:
            self.artifact_id = save_artifact(self.db, self.task_id, 1, 'Cách mở đầu TEST FIXTURE')
            self.feedback_id = self.db.execute('INSERT INTO task_reviews(task_id,action,feedback) VALUES (?,?,?)',
                                               (self.task_id, 'revise', 'TEST FIXTURE: thêm Chào bạn vào bài mới')).lastrowid
        self.examples = (Example('in-scope', True, 'Mời đọc tiếp.', 'Chào bạn. Mời đọc tiếp.'),
                         Example('out-of-scope', False, 'Bản thông báo.', 'Bản thông báo.'))

    def proposal(self, principal, **overrides):
        params = {'artifact_id': self.artifact_id, 'feedback_id': self.feedback_id,
                  'rule': 'include_phrase', 'phrase': 'Chào bạn', **overrides}
        return propose(self.db, principal, 1, self.task_id, **params)

    def decide(self, principal, proposal, examples, evaluation, **overrides):
        params = {'proposal_sha256': proposal.sha256, 'evaluation_sha256': evaluation.sha256,
                  'approve': True, 'attestation': 'Owner TEST FIXTURE reviewed proposal and case hashes', **overrides}
        return owner_decide(self.db, principal, proposal, examples, **params)

    def test_owner_bound_evaluation_and_decision_have_no_apply_side_effect(self):
        initial_changes = self.db.total_changes
        proposal = self.proposal(self.owner)
        evaluation = evaluate(self.editor, proposal, self.examples)
        self.assertEqual((proposal.status, proposal.feedback_link), ('candidate', 'owner_linked'))
        self.assertTrue(evaluation.passed)
        with self.assertRaises(HTTPException) as error:
            self.decide(self.editor, proposal, self.examples, evaluation)
        self.assertEqual(error.exception.status_code, 403)
        result = self.decide(self.owner, proposal, self.examples, evaluation)
        self.assertEqual((result.status, result.evaluation_sha256), ('approved_candidate', evaluation.sha256))
        self.assertEqual(self.db.total_changes, initial_changes)

    def test_rejects_unknown_feedback_stale_examples_and_regressions(self):
        with self.assertRaises(ValueError):
            self.proposal(self.owner, phrase='Unrelated instruction')
        with self.assertRaises(HTTPException):
            self.proposal(self.owner, feedback_id=self.feedback_id + 100)
        proposal = self.proposal(self.owner)
        evaluation = evaluate(self.editor, proposal, self.examples)
        changed = (self.examples[0], replace(self.examples[1], candidate='  Bản thông báo.'))
        failed = evaluate(self.editor, proposal, changed)
        self.assertFalse(failed.passed)
        for case, result in ((changed, evaluation), (changed, failed)):
            with self.assertRaises(HTTPException) as error:
                self.decide(self.owner, proposal, case, result)
            self.assertEqual(error.exception.status_code, 409)
        self.assertEqual(self.decide(self.owner, proposal, changed, failed, approve=False).status, 'rejected')

    def test_project_artifact_and_feedback_binding_rechecked_at_decision(self):
        proposal = self.proposal(self.owner)
        evaluation = evaluate(self.editor, proposal, self.examples)
        with self.db:
            self.db.execute('UPDATE task_reviews SET feedback=? WHERE id=?', ('TEST FIXTURE sửa: thêm Chào bạn.', self.feedback_id))
        with self.assertRaises(HTTPException) as error:
            self.decide(self.owner, proposal, self.examples, evaluation)
        self.assertEqual(error.exception.status_code, 409)
        other_task = self.task(self.other)
        with self.db:
            other_artifact = save_artifact(self.db, other_task, self.other, 'Other project TEST FIXTURE')
        with self.assertRaises(HTTPException) as error:
            self.proposal(self.owner, artifact_id=other_artifact)
        self.assertEqual(error.exception.status_code, 404)
