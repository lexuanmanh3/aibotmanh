"""Workflow and bridge entry points with isolated SQLite and labeled fixtures."""

from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
import io
import json
import os
from pathlib import Path
import secrets
from tempfile import TemporaryDirectory
import time
from unittest import TestCase
from unittest.mock import patch
from urllib.parse import parse_qs, urlsplit

from fastapi.testclient import TestClient

from aibotmanh.api import create_app
from aibotmanh.issue_bridge import API, LABEL
from aibotmanh.queue import Worker
from aibotmanh.storage import SCHEMA_VERSION, connect, initialize
from scripts.backup_database import backup


class SystemIntegrationTests(TestCase):
    def setUp(self):
        self.path = Path(self.enterContext(TemporaryDirectory())) / 'fixture.db'
        self.owner = secrets.token_urlsafe(32)
        self.bridge_token = 'bridge_fixture_' + secrets.token_hex(20)
        self.enterContext(patch.dict(os.environ, {
            'APP_TOKEN': self.owner, 'LLM_MAX_TOKENS': '400',
            'AIBOTMANH_OPENAI_API_KEY': 'model-fixture-' + 'f' * 32,
            'AIBOTMANH_BRIDGE_GITHUB_TOKEN': self.bridge_token, 'AIBOTMANH_BRIDGE_AUTHOR_ID': '7654321',
        }, clear=True))
        self.client = self.enterContext(TestClient(create_app(self.path)))
        self.client.headers['Authorization'] = 'Bearer ' + self.owner
        self.project = self.client.get('/api/projects').json()[0]['id']
        self.other = self.client.post('/api/projects', json={'name': 'OTHER INTEGRATION FIXTURE'}).json()['id']
        self.query = f'?project_id={self.project}'
        self.route = '/api/manager/workflows'

    def credential(self, role):
        result = self.client.post(f'/api/projects/{self.project}/credentials', json={'label': 'FIXTURE', 'role': role})
        return {'Authorization': 'Bearer ' + result.json()['token']}

    def plan(self, instruction, *, key=None, headers=None, **options):
        response = self.client.post(self.route, json={'request': instruction, 'project_id': self.project, **options},
                                    headers={'Idempotency-Key': key or secrets.token_hex(12), **(headers or {})})
        self.assertEqual(response.status_code, 202, response.text)
        return response.json()

    def detail(self, task_id):
        response = self.client.get(f'/api/tasks/{task_id}' + self.query)
        self.assertEqual(response.status_code, 200)
        return response.json()

    def review(self, task_id, artifact_id, **values):
        return self.client.post(f'/api/tasks/{task_id}/review' + self.query,
                                json={'action': 'approve', 'artifact_version_id': artifact_id, **values})

    def knowledge(self, project_id, label, *, confirm=True):
        result = self.client.post(f'/api/knowledge?project_id={project_id}', json={
            'title': 'Logistics fixture', 'content': 'Logistics fixture giao thứ Ba. ' + label, 'source_label': label})
        record = result.json()
        if confirm:
            response = self.client.post(f'/api/knowledge/{record["id"]}/review?project_id={project_id}', json={
                'version_id': record['version_id'], 'decision': 'confirm', 'attestation': 'Owner fixture reviewed source'})
            self.assertEqual(response.status_code, 200, response.text)
        return record

    def fixture_crawl(self, project_id, marker, **metadata):
        report = {'kind': 'public_crawl_evidence', 'pages': [{
            'http_status': 200, 'source_status': 'fetched_public_https', 'body_sha256': 'a' * 64,
            'url': f'https://example.org/{marker}', 'fetched_at': time.time(), 'content_type': 'text/html',
            'title': '', 'h1_text': '', 'excerpt': 'Logistics fixture công bố lịch giao hàng.', **metadata,
        }]}
        with connect(self.path) as db:
            db.execute("INSERT INTO research_runs VALUES(?,?,?,'completed',?,0,?)",
                       (marker, project_id, 'policy-fixture', time.time(), json.dumps(report)))

    def provider_selection(self):
        for project, model in ((self.project, 'workflow-fixture'), (self.other, 'other-fixture')):
            selection = self.client.put(f'/api/ai-connections?project_id={project}',
                                        json={'mode': 'openai_key', 'model': model})
            self.assertEqual(selection.status_code, 200, selection.text)

    def test_manager_worker_qa_revision_approval_and_shared_sources(self):
        self.provider_selection()
        source = self.knowledge(self.project, 'SCOPED SOURCE FIXTURE')
        self.knowledge(self.project, 'UNCONFIRMED FIXTURE', confirm=False)
        self.knowledge(self.other, 'OTHER PROJECT KNOWLEDGE FIXTURE')
        for project, marker in ((self.project, 'SCOPED MEMORY FIXTURE'), (self.other, 'OTHER PROJECT MEMORY FIXTURE')):
            self.client.post('/api/memory', json={'project_id': project, 'content': marker})
        self.fixture_crawl(self.project, 'local-crawl-fixture')
        self.fixture_crawl(self.other, 'other-crawl-fixture')
        editor = self.credential('editor')
        planned = self.plan('Nghiên cứu logistics và SEO, viết nội dung và làm ảnh, đăng bài.', headers=editor, key='fixture')
        task_id = planned['task_id']
        self.assertEqual(planned['task_status'], 'queued')
        self.assertEqual(self.plan('Nghiên cứu logistics và SEO, viết nội dung và làm ảnh, đăng bài.',
                                   headers=editor, key='fixture')['task_id'], task_id)
        self.assertEqual(self.client.get(f'/api/tasks/{task_id}?project_id={self.other}').status_code, 404)
        self.assertEqual(self.client.post(f'/api/tasks/{task_id}/run' + self.query).status_code, 409)
        with patch('aibotmanh.tasks.create_provider') as adapter:
            adapter.return_value.last_usage = {'prompt_tokens': 30, 'completion_tokens': 10}
            adapter.return_value.generate.return_value = json.dumps({'parts': [{'kind': 'copy', 'text': 'Cam kết 99%.'}]})
            self.assertEqual(Worker(self.path).run_once(self.project)['status'], 'review')
            self.assertEqual(adapter.call_args.args[0].model, 'workflow-fixture')
            messages = adapter.return_value.generate.call_args.args[0]
            prompt = messages[1]['content']
            self.assertIn('SCOPED MEMORY FIXTURE', prompt)
            self.assertIn('SCOPED SOURCE FIXTURE', prompt)
            self.assertIn('local-crawl-fixture', prompt)
            self.assertNotIn('OTHER PROJECT', prompt)
            self.assertNotIn('other-crawl-fixture', prompt)
            self.assertNotIn('UNCONFIRMED FIXTURE', prompt)
            row = self.detail(task_id)['workflow']
            self.assertEqual(row['results']['research']['status'], 'review')
            self.assertEqual(row['results']['seo']['status'], 'review')
            self.assertEqual(row['results']['design']['reason'], 'image_adapter_unavailable')
            self.assertEqual(row['results']['qa']['status'], 'needs_revision')
            old = row['artifact_version_id']
            self.assertEqual(self.review(task_id, old).status_code, 409)
            self.assertEqual(self.review(task_id, old, action='revise',
                                         feedback='FIXTURE: bỏ cam kết, nêu lịch logistics.').status_code, 200)
            enqueued = self.client.post(f'/api/tasks/{task_id}/enqueue' + self.query, json={},
                                        headers={'Idempotency-Key': 'fixture-revision'})
            self.assertEqual(enqueued.status_code, 202)
            adapter.return_value.generate.return_value = json.dumps({'parts': [
                {'kind': 'claim', 'text': 'Giao thứ Ba.', 'source_id': source['version_id'],
                 'quote': 'Logistics fixture giao thứ Ba.'}]})
            self.assertEqual(Worker(self.path).run_once(self.project)['status'], 'review')
            self.assertIn('bỏ cam kết', adapter.return_value.generate.call_args.args[0][1]['content'])
        workflow = self.detail(task_id)['workflow']
        exact = workflow['artifact_version_id']
        self.assertNotEqual(old, exact)
        self.assertEqual(workflow['results']['qa']['status'], 'needs_evidence_review')
        self.assertEqual(self.review(task_id, old).status_code, 409)
        self.assertEqual(self.review(task_id, exact).status_code, 422)
        deny = self.client.post(f'/api/tasks/{task_id}/review' + self.query, headers=editor,
                                json={'action': 'approve', 'artifact_version_id': exact, 'feedback': 'FIXTURE'})
        self.assertEqual(deny.status_code, 403)
        denied_publish = self.review(task_id, exact, approval_action='publish', destination='example.org', feedback='FIXTURE')
        self.assertEqual(denied_publish.status_code, 422)
        # Confirmation can expire after QA and before approval.
        with connect(self.path) as db:
            db.execute('UPDATE knowledge_items SET expires_at=? WHERE id=?', (time.time() - 60, source['id']))
        self.assertEqual(self.review(task_id, exact, feedback='FIXTURE').status_code, 409)
        with connect(self.path) as db:
            db.execute('UPDATE knowledge_items SET expires_at=NULL WHERE id=?', (source['id'],))
        approved = self.review(task_id, exact, feedback='FIXTURE: read the source and assessed the quote')
        self.assertEqual(approved.status_code, 200, approved.text)
        self.assertEqual(self.detail(task_id)['status'], 'approved')
        with connect(self.path) as db:
            self.assertEqual(db.execute('SELECT count(*) FROM usage_reservations WHERE project_id=?',
                                        (self.project,)).fetchone()[0], 2)

    def test_project_permissions_atomic_create_cancel_and_missing_route(self):
        reader = self.credential('reader')
        editor = self.credential('editor')
        for project, identity, status in ((self.project, reader, 403), (self.other, editor, 404)):
            response = self.client.post(self.route, json={'request': 'Viết nội dung', 'project_id': project},
                                        headers={'Idempotency-Key': 'fixture-permissions', **identity})
            self.assertEqual(response.status_code, status)
        self.assertEqual(self.client.post(self.route, json={'request': 'Viết nội dung'},
                                         headers={'Idempotency-Key': 'fixture-ambiguous'}).json()['status'], 'needs_clarification')
        paused = f'/api/projects/{self.project}/pause'
        self.client.put(paused, json={'paused': True})
        response = self.client.post(self.route, json={'request': 'Viết nội dung', 'project_id': self.project},
                                    headers={'Idempotency-Key': 'fixture-paused'})
        self.assertEqual(response.status_code, 409)
        self.assertEqual(self.client.get('/api/tasks' + self.query).json(), [])
        self.client.put(paused, json={'paused': False})
        plan = self.plan('Viết nội dung', key='fixture-paused')
        conflict = self.client.post(self.route, json={'request': 'Viết bản nháp mới', 'project_id': self.project},
                                    headers={'Idempotency-Key': 'fixture-paused'})
        self.assertEqual(conflict.status_code, 409)
        with patch('aibotmanh.tasks.create_provider') as provider:
            self.assertEqual(Worker(self.path).run_once(self.project)['reason'], 'provider_configuration_missing')
            provider.assert_not_called()
        self.provider_selection()
        task_id = plan['task_id']
        self.client.post(f'/api/tasks/{task_id}/enqueue' + self.query, headers={'Idempotency-Key': 'cancel-test'}, json={})
        with patch('aibotmanh.tasks.create_provider') as provider:
            def cancel(_):
                response = self.client.post(f'/api/tasks/{task_id}/cancel' + self.query, json={})
                self.assertEqual(response.json()['status'], 'cancelled')
                return '{"parts":[{"kind":"copy","text":"LATE FIXTURE"}]}'

            provider.return_value.generate.side_effect = cancel
            Worker(self.path).run_once(self.project)
        self.assertEqual(self.detail(task_id)['status'], 'cancelled')
        self.assertEqual(self.client.get(f'/api/tasks/{task_id}/artifacts' + self.query).json(), [])

    def test_local_steps_are_saved_when_project_ai_is_unavailable(self):
        self.fixture_crawl(self.project, 'checkpoint-fixture')
        task_id = self.plan('Nghiên cứu logistics, SEO và viết nội dung')['task_id']
        with patch('aibotmanh.tasks.create_provider') as adapter:
            self.assertEqual(Worker(self.path).run_once(self.project)['reason'], 'provider_configuration_missing')
            adapter.assert_not_called()
        row = self.detail(task_id)['workflow']
        self.assertEqual(row['job_error'], 'provider_configuration_missing')
        self.assertIsNone(row['artifact_version_id'])
        self.assertEqual(row['results']['research']['status'], 'review')
        self.assertEqual(row['results']['seo']['status'], 'review')
        self.assertNotIn('qa', row['results'])

    def test_seo_skill_uses_only_scoped_stored_crawl_and_preserves_unknown_metadata(self):
        audit, *candidates = self.client.get('/api/settings' + self.query).json()['seo_skills']
        self.assertEqual((audit['id'], audit['status']), ('seo-audit', 'available'))
        self.assertEqual(len(candidates), 4)
        self.assertTrue(all(skill['status'] == 'candidate' for skill in candidates))
        self.fixture_crawl(self.project, 'legacy-audit-fixture', title='Page title')
        self.fixture_crawl(self.project, 'audit-fixture', title='PAGE TITLE', description='')
        self.fixture_crawl(self.project, 'plain-audit-fixture', content_type='text/plain')
        self.fixture_crawl(self.other, 'other-audit-fixture', title='Page title', description='')
        options = {'seo_audit_sha256': audit['sha256']}
        task = self.plan('Kiểm tra SEO kỹ thuật', key='audit-fixture', **options)
        self.assertEqual(self.plan('Kiểm tra SEO kỹ thuật', key='audit-fixture', **options)['task_id'],
                         task['task_id'])
        with patch('aibotmanh.tasks.create_provider') as model, patch('aibotmanh.crawler.request_once') as crawl:
            self.assertEqual(Worker(self.path).run_once(self.project)['status'], 'review')
            model.assert_not_called()
            crawl.assert_not_called()
        workflow = self.detail(task['task_id'])['workflow']
        self.assertEqual(set(workflow['results']), {'seo'})
        report = workflow['results']['seo']
        self.assertEqual(report['skill']['sha256'], audit['sha256'])
        self.assertEqual(report['pages_checked'], 2)
        pages = {row['run_id']: row for row in report['pages']}
        old = pages['legacy-audit-fixture']
        self.assertEqual(old['unobserved_fields'], ['description'])
        self.assertEqual({item['field'] for item in old['findings']}, {'title', 'h1'})
        current = pages['audit-fixture']
        self.assertEqual(current['body_sha256'], 'a' * 64)
        self.assertEqual(current['url'], 'https://example.org/audit-fixture')
        self.assertEqual(current['unobserved_fields'], [])
        self.assertEqual({(item['field'], item['code']) for item in current['findings']},
                         {('title', 'duplicate_in_sample'), ('description', 'missing'), ('h1', 'missing')})
        self.assertNotIn('excerpt', json.dumps(report))
        self.assertTrue(workflow['artifact_version_id'])

    def test_seo_skill_submission_and_worker_enforce_exact_version_owner_and_pause(self):
        audit = self.client.get('/api/settings' + self.query).json()['seo_skills'][0]['sha256']
        payload = {'project_id': self.project, 'request': 'Kiểm tra SEO kỹ thuật', 'seo_audit_sha256': audit}
        headers = {'Idempotency-Key': 'audit-permissions-fixture'}
        editor = self.credential('editor')
        unauthorized = self.client.post(self.route, json=payload, headers={**headers, **editor})
        self.assertEqual(unauthorized.status_code, 403)
        stale = self.client.post(self.route, json={**payload, 'seo_audit_sha256': '0' * 64}, headers=headers)
        self.assertEqual(stale.status_code, 409)
        expanded = self.client.post(self.route, json={**payload, 'request': 'Viết bản nháp SEO'}, headers=headers)
        self.assertEqual(expanded.status_code, 422)
        pause = f'/api/projects/{self.project}/pause'
        self.assertEqual(self.client.put(pause, json={'paused': True}).status_code, 200)
        self.assertEqual(self.client.post(self.route, json=payload, headers=headers).status_code, 409)
        self.assertEqual(self.client.put(pause, json={'paused': False}).status_code, 200)
        task = self.plan(payload['request'], key='exact-audit-fixture', seo_audit_sha256=audit)['task_id']
        self.fixture_crawl(self.project, 'stale-audit-fixture')
        with patch('aibotmanh.seo_skills.AUDIT_SHA256', '1' * 64):
            replay = self.plan(payload['request'], key='exact-audit-fixture', seo_audit_sha256=audit)
            self.assertEqual(replay['task_id'], task)
            self.assertTrue(replay['deduplicated'])
            self.assertEqual(Worker(self.path).run_once(self.project)['status'], 'blocked')
        report = self.detail(task)['workflow']['results']['seo']
        self.assertEqual(report['status'], 'blocked')
        self.assertIn('Phiên bản Skill đã đổi', report['reason'])
        enqueue = self.client.post(f'/api/tasks/{task}/enqueue' + self.query, json={},
                                   headers={**headers, **editor})
        self.assertEqual(enqueue.status_code, 403)

    def test_deterministic_work_retains_blocked_reason_without_model(self):
        cases = [('Thiết kế hình ảnh', 'design', 'unavailable'),
                 ('SEO và nghiên cứu logistics', 'research', 'blocked'),
                 ('Kiểm duyệt', 'qa', 'blocked'),
                 ('Học từ phản hồi', 'learning', 'blocked')]
        with patch('aibotmanh.tasks.create_provider') as provider:
            for prompt, role, status in cases:
                task_id = self.plan(prompt)['task_id']
                self.assertEqual(Worker(self.path).run_once(self.project)['status'], 'blocked')
                row = self.detail(task_id)
                self.assertEqual(row['workflow']['results'][role]['status'], status)
                self.assertEqual(row['status'], 'blocked')
            provider.assert_not_called()

    def test_learning_owner_links_existing_feedback_and_reviews_exact_candidate(self):
        self.provider_selection()
        task_id = self.plan('Viết bản nháp logistics')['task_id']
        with patch('aibotmanh.tasks.create_provider') as provider:
            provider.return_value.generate.return_value = '{"parts":[{"kind":"copy","text":"TEST FIXTURE."}]}'
            self.assertEqual(Worker(self.path).run_once(self.project)['status'], 'review')
        artifact = self.detail(task_id)['workflow']['artifact_version_id']
        qa_task = self.plan('Kiểm tra bản nháp', qa_artifact_id=artifact)['task_id']
        self.assertEqual(Worker(self.path).run_once(self.project)['status'], 'review')
        self.assertEqual(self.detail(qa_task)['workflow']['results']['qa']['draft_sha256'],
                         self.detail(task_id)['workflow']['results']['content']['draft_sha256'])
        self.assertEqual(self.review(task_id, artifact, action='revise', feedback='FIXTURE: ghi lịch giao').status_code, 200)
        with connect(self.path) as db:
            feedback_id = db.execute('SELECT id FROM task_reviews WHERE task_id=?', (task_id,)).fetchone()[0]
            before = db.execute('SELECT count(*) FROM memory WHERE project_id=?', (self.project,)).fetchone()[0]
        options = {'task_id': task_id, 'artifact_id': artifact, 'feedback_id': feedback_id, 'rule': 'include_phrase',
                   'phrase': 'lịch giao', 'examples': [
                       {'id': 'in-scope', 'applies': True, 'baseline': 'FIXTURE', 'candidate': 'Lịch giao FIXTURE'},
                       {'id': 'out-of-scope', 'applies': False, 'baseline': 'FIXTURE', 'candidate': 'FIXTURE'}]}
        denied = self.client.post(self.route, headers={'Idempotency-Key': 'denied', **self.credential('editor')},
                                  json={'request': 'Học từ phản hồi', 'project_id': self.project, 'learning': options})
        self.assertEqual(denied.status_code, 403)
        invalid_refs = {**options, 'task_id': task_id + 50000}
        with patch('aibotmanh.tasks.create_provider') as provider:
            rejected = self.client.post(self.route, headers={'Idempotency-Key': 'invalid-learning-fixture'},
                json={'request': 'Viết nội dung và học từ phản hồi', 'project_id': self.project, 'learning': invalid_refs})
            self.assertEqual(rejected.status_code, 404)
            self.assertEqual(Worker(self.path).run_once(self.project)['status'], 'idle')
            provider.assert_not_called()
        learn_task = self.plan('Học từ phản hồi', learning=options)['task_id']
        with patch('aibotmanh.tasks.create_provider') as provider:
            self.assertEqual(Worker(self.path).run_once(self.project)['status'], 'review')
            provider.assert_not_called()
        row = self.detail(learn_task)['workflow']
        self.assertEqual(row['results']['learning']['status'], 'candidate')
        self.assertEqual(self.review(learn_task, row['artifact_version_id']).status_code, 422)
        self.assertEqual(self.review(learn_task, row['artifact_version_id'],
                                     feedback='Đã đọc ca đánh giá FIXTURE').status_code, 200)
        self.assertEqual(self.detail(learn_task)['workflow']['learning_decision']['status'], 'approved_candidate')
        with connect(self.path) as db:
            self.assertEqual(db.execute('SELECT count(*) FROM memory WHERE project_id=?',
                                        (self.project,)).fetchone()[0], before)

    def issue(self, number, **changes):
        return {'number': number, 'body': f'/aibotmanh project={self.project}\nNghiên cứu logistics FIXTURE',
                'user': {'id': 7654321, 'type': 'User'}, 'author_association': 'OWNER',
                'url': f'{API}/{number}', 'state': 'open', 'labels': [{'name': LABEL}], **changes}

    def test_bridge_authenticated_bounded_pull_deduplicates_and_tracks_real_task_status(self):
        endpoint = '/api/local-bridge' + self.query
        poll = '/api/local-bridge/poll' + self.query
        self.assertEqual(self.client.post(poll, json={}).status_code, 409)
        self.assertEqual(self.client.put(endpoint, json={'mode': 'running'}).status_code, 200)
        self.assertEqual(self.client.post(poll, json={}, headers=self.credential('editor')).status_code, 403)
        payload = [self.issue(101), self.issue(102, pull_request={}), self.issue(103, author_association='NONE'),
                   self.issue(104, body=f'/aibotmanh project={self.other}\nNghiên cứu logistics'),
                   self.issue(105, body=f'/aibotmanh project={self.project}\nNghiên cứu {self.bridge_token}'),
                   self.issue(106, body=f'/aibotmanh project={self.project}\nNghiên cứu \ud800')]

        @contextmanager
        def transport(url, headers, **kwargs):
            self.assertEqual(url.split('?')[0], API)
            self.assertEqual(parse_qs(urlsplit(url).query)['labels'], [LABEL])
            self.assertEqual(headers['Authorization'], 'Bearer ' + self.bridge_token)
            yield io.BytesIO(json.dumps(payload).encode())

        with patch('aibotmanh.issue_bridge.github_request', side_effect=transport) as gateway:
            with ThreadPoolExecutor(max_workers=2) as workers:
                results = list(workers.map(lambda _: self.client.post(poll, json={}).json(), range(2)))
            self.assertEqual(sum(row['imported'] for row in results), 1)
            self.assertEqual(sum(row['duplicates'] for row in results), 1)
            self.assertEqual(sum(row['ignored'] for row in results), 10)
            self.assertEqual(gateway.call_count, 2)
        receipt = self.client.get(endpoint).json()['receipts'][0]
        self.assertEqual(receipt['status'], 'pending')
        self.assertEqual(self.client.get('/api/jobs' + self.query).json(), [])
        self.assertEqual(self.client.get(f'/api/local-bridge?project_id={self.other}').json()['receipts'], [])
        task_id = receipt['task_id']
        self.client.post(f'/api/tasks/{task_id}/enqueue' + self.query, json={}, headers={'Idempotency-Key': 'bridge-fixture'})
        Worker(self.path).run_once(self.project)
        receipt = self.client.get(endpoint).json()['receipts'][0]
        self.assertEqual(receipt['status'], 'blocked')
        self.assertTrue(receipt['artifact_version_id'])

    def test_bridge_pause_and_resume_fence_inflight_poll_and_stop(self):
        endpoint = '/api/local-bridge' + self.query
        poll = '/api/local-bridge/poll' + self.query
        self.client.put(endpoint, json={'mode': 'running'})

        def pause_and_resume(_):
            self.client.put(endpoint, json={'mode': 'paused'})
            self.client.put(endpoint, json={'mode': 'running'})
            return [self.issue(110)]

        with patch('aibotmanh.issue_bridge._github_issues', side_effect=pause_and_resume):
            self.assertEqual(self.client.post(poll, json={}).status_code, 409)
        self.client.put(endpoint, json={'mode': 'stopped'})
        with patch('aibotmanh.issue_bridge._github_issues') as gateway:
            self.assertEqual(self.client.post(poll, json={}).status_code, 409)
            gateway.assert_not_called()
        self.assertEqual(self.client.get(endpoint).json()['receipts'], [])

    def test_bridge_and_coding_share_exclusive_issue_claim_in_both_orders(self):
        endpoint = '/api/local-bridge' + self.query
        poll_path = '/api/local-bridge/poll' + self.query
        self.client.put(endpoint, json={'mode': 'running'})
        self.client.put('/api/coding/settings' + self.query, json={'enabled': True})

        def coding(issue):
            return self.client.post('/api/coding/tasks' + self.query,
                                    headers={'Idempotency-Key': f'dev-controller:issue:{issue}'},
                                    json={'instruction': 'FIXTURE ordinary code change', 'paths': ['web/app.js'],
                                          'expected_base': 'a' * 40})

        with patch.dict('os.environ', {'CODING_GITHUB_TOKEN': 'Fixture only'}), \
                patch('aibotmanh.coding.GithubCoding.request', return_value={'commit': {'sha': 'a' * 40}}):
            with patch('aibotmanh.issue_bridge._github_issues', return_value=[self.issue(201)]):
                self.assertEqual(self.client.post(poll_path, json={}).json()['imported'], 1)
            self.assertEqual(coding(201).status_code, 409)
            self.assertEqual(coding(202).json()['status'], 'dispatched')
            dual = self.issue(203, labels=[{'name': LABEL}, {'name': 'AIBotManh-Controller-Ready'}])
            with patch('aibotmanh.issue_bridge._github_issues', return_value=[self.issue(202), dual]):
                result = self.client.post(poll_path, json={}).json()
                self.assertEqual((result['imported'], result['duplicates'], result['ignored']), (0, 1, 1))

    def test_v10_upgrade_is_idempotent_and_backup_preserves_plan_data(self):
        with connect(self.path) as db:
            for table in ('agent_workflows', 'agent_workflow_results', 'issue_bridge_controls', 'issue_bridge_receipts'):
                db.execute('DROP TABLE ' + table)
            db.execute('PRAGMA user_version=10')
            db.execute("INSERT INTO ai_project_settings(project_id,mode,model) VALUES(?,'disabled','')", (self.project,))
        initialize(self.path)
        task_id = self.plan('Thiết kế ảnh thumbnail')['task_id']
        Worker(self.path).run_once(self.project)
        initialize(self.path)
        saved, restored = self.path.with_name('backup.db'), self.path.with_name('restore.db')
        backup(self.path, saved)
        backup(saved, restored)
        with connect(restored) as db:
            self.assertEqual(db.execute('PRAGMA user_version').fetchone()[0], SCHEMA_VERSION)
            self.assertEqual(db.execute('PRAGMA integrity_check').fetchone()[0], 'ok')
            self.assertEqual(db.execute('PRAGMA foreign_key_check').fetchall(), [])
            self.assertEqual(db.execute('SELECT mode FROM ai_project_settings').fetchone()[0], 'disabled')
            self.assertEqual(db.execute('SELECT task_id FROM agent_workflows').fetchone()[0], task_id)
            self.assertEqual(db.execute('SELECT count(*) FROM agent_workflow_results').fetchone()[0], 1)

    def test_v11_workflow_database_gains_default_off_openclaw(self):
        self.provider_selection()
        task_id = self.plan('Thiết kế ảnh thumbnail')['task_id']
        Worker(self.path).run_once(self.project)
        before = self.detail(task_id)['workflow']
        with connect(self.path) as db:
            for table in ('openclaw_runs', 'openclaw_settings', 'openclaw_agent_owners'):
                db.execute('DROP TABLE ' + table)
            db.execute('PRAGMA user_version=11')
        initialize(self.path)
        initialize(self.path)
        self.assertEqual(self.detail(task_id)['workflow'], before)
        self.assertEqual(self.client.get('/api/ai-connections' + self.query).json()['model'], 'workflow-fixture')
        self.assertFalse(self.client.get('/api/openclaw/settings' + self.query).json()['enabled'])
        with connect(self.path) as db:
            self.assertEqual(db.execute('PRAGMA user_version').fetchone()[0], SCHEMA_VERSION)
            self.assertEqual(db.execute('PRAGMA integrity_check').fetchone()[0], 'ok')
            self.assertEqual(db.execute('PRAGMA foreign_key_check').fetchall(), [])
