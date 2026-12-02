import json
from unittest.mock import Mock, patch

from fastapi import HTTPException

from aibotmanh.agents.content import artifact_for_commit, finalize_draft, prepare_draft
from aibotmanh.policy import save_artifact
from aibotmanh.providers import DraftProvider

from .fixtures import Workspace


class ContentCapabilityTests(Workspace):
    def test_provider_contract_claims_and_revision_preserve_exact_versions(self):
        task_id = self.task()
        known = self.knowledge()
        self.knowledge(confirmed=False)
        self.knowledge(self.other)
        brief = prepare_draft(self.db, self.editor, 1, task_id)
        source, = brief.sources
        self.assertEqual(source.id, known['version_id'])
        self.assertEqual(json.loads(brief.messages()[1]['content'])['project']['id'], 1)
        claim = {'kind': 'claim', 'text': 'Giao ngày thứ Ba.', 'source_id': source.id,
                 'quote': 'Logistics fixture giao ngày thứ Ba.'}
        provider: DraftProvider = Mock(spec=DraftProvider)
        provider.generate.return_value = json.dumps({'parts': [claim]})
        v1 = finalize_draft(self.editor, brief, provider.generate(brief.messages()))
        self.assertEqual(v1.parts[0].citation.source_status, 'provided_not_fetched')
        self.assertEqual(v1.parts[0].citation.content_hash, known['content_hash'])
        self.assertEqual(v1.version, 1)
        self.assertEqual(self.db.execute('SELECT count(*) FROM artifact_versions').fetchone()[0], 0)
        with self.db:
            self.db.execute('BEGIN IMMEDIATE')
            v1_id = save_artifact(self.db, task_id, 1, artifact_for_commit(self.db, self.editor, v1))
        revision = prepare_draft(self.db, self.editor, 1, task_id, feedback='TEST FIXTURE: sửa phần mở đầu')
        payload = json.loads(revision.messages()[1]['content'])
        self.assertEqual(payload['previous_draft'], v1.artifact_text())
        self.assertIn('sửa phần mở đầu', payload['revision_feedback'])
        v2 = finalize_draft(self.editor, revision, json.dumps({'parts': [{'kind': 'copy', 'text': 'Hãy cùng xem.'}, claim]}))
        self.assertEqual((v2.version, v2.parent.id, v2.parent.content_hash), (2, v1_id, v1.content_hash))
        with self.db:
            self.db.execute('BEGIN IMMEDIATE')
            save_artifact(self.db, task_id, 1, artifact_for_commit(self.db, self.editor, v2))
        rows = self.db.execute('SELECT content, content_hash FROM artifact_versions ORDER BY version').fetchall()
        self.assertEqual([tuple(row) for row in rows], [(v1.artifact_text(), v1.content_hash),
                                                       (v2.artifact_text(), v2.content_hash)])
        with self.assertRaises(HTTPException) as stale, self.db:
            self.db.execute('BEGIN IMMEDIATE')
            artifact_for_commit(self.db, self.editor, v2)
        self.assertEqual(stale.exception.status_code, 409)

    def test_rejects_unknown_or_fabricated_citations_and_unpermitted_context(self):
        task_id = self.task()
        source = self.knowledge()['version_id']
        brief = prepare_draft(self.db, self.editor, 1, task_id)
        for source_id, quote in (('fabricated', 'Logistics fixture giao ngày thứ Ba.'),
                                 (source, 'Quote did not exist'), (source, 'fixture')):
            with self.subTest(source_id=source_id, quote=quote), self.assertRaises(ValueError):
                finalize_draft(self.editor, brief, json.dumps({'parts': [
                    {'kind': 'claim', 'text': 'TEST FIXTURE claim', 'source_id': source_id, 'quote': quote},
                ]}))
        for principal, project in ((self.reader, 1), (self.editor, self.other)):
            with self.assertRaises(HTTPException):
                prepare_draft(self.db, principal, project, task_id)
        with self.db:
            self.db.execute("INSERT INTO project_tool_permissions VALUES(1, 'draft.generate', 0)")
        with self.assertRaises(HTTPException) as denied:
            prepare_draft(self.db, self.editor, 1, task_id)
        self.assertEqual(denied.exception.status_code, 403)

    def test_blocks_raw_legacy_secret_before_json_escaping(self):
        task_id = self.task()
        value = 'sample"value\\for-fixture-only'
        with self.db:
            self.db.execute('UPDATE tasks SET result=? WHERE id=?', (value, task_id))
        with patch.dict('os.environ', {'APP_TOKEN': value}), self.assertRaises(HTTPException):
            prepare_draft(self.db, self.editor, 1, task_id)

    def test_credential_rotation_blocks_prepared_payload_and_stored_structured_version(self):
        task_id = self.task()
        value = 'sample"rotated\\value-for-fixture-only'
        brief = prepare_draft(self.db, self.editor, 1, task_id)
        draft = finalize_draft(self.editor, brief, json.dumps({'parts': [{'kind': 'copy', 'text': value}]}))
        with self.db:
            self.db.execute('BEGIN IMMEDIATE')
            save_artifact(self.db, task_id, 1, artifact_for_commit(self.db, self.editor, draft))
        revision = prepare_draft(self.db, self.editor, 1, task_id)
        with patch.dict('os.environ', {'APP_TOKEN': value}):
            with self.assertRaises(HTTPException):
                revision.messages()
            with self.assertRaises(HTTPException):
                prepare_draft(self.db, self.editor, 1, task_id)
