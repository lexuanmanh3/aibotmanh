"""Controller state, Telegram identities, GitHub fencing and real isolated verification."""

import json
from pathlib import Path
import os
import subprocess
import tempfile
import time
import unittest
from unittest.mock import Mock, patch

from fastapi.testclient import TestClient

from aibotmanh.api import create_app
from aibotmanh.dev_control_state import ControlError, State, controller_lock
from aibotmanh.dev_controller import reconcile, repository_sha, run
from aibotmanh.dev_telegram import deliver_notice, handle_update, paired_bot


class DevelopmentControllerTests(unittest.TestCase):
    def setUp(self):
        base = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.root = base / 'repository'
        self.root.mkdir()
        self.path = base / 'state'
        self.state = State(self.path, self.root)
        self.sha = 'a' * 40

    def test_telegram_requires_both_ids_and_approves_exact_job_once(self):
        self.state.pair(55, 77, 77, 0)
        bot = Mock()
        job = self.state.queue('verify', self.sha, {})
        deliver_notice(bot, self.state, 77)
        text = bot.send.call_args.args[1]
        self.assertIn(job['base_sha'], text)
        self.assertIn(job['fingerprint'], text)
        def tap(update_id, user=77, chat=77, chat_type='private'):
            return {'update_id': update_id, 'callback_query': {'from': {'id': user},
                    'id': 'callback', 'data': 'a:' + job['id'], 'message': {'chat': {'type': chat_type, 'id': chat}}}}
        for update in (tap(1, user=78), tap(2, chat=78), tap(3, chat_type='group')):
            handle_update(bot, self.state, update)
        self.assertEqual(self.state.status()['counts'], {'awaiting_approval': 1})
        handle_update(bot, self.state, tap(4))
        handle_update(bot, self.state, tap(4))
        handle_update(bot, self.state, tap(5))
        self.assertEqual(self.state.status()['counts'], {'approved': 1})
        self.assertEqual(bot.call.call_count, 2)
        self.assertEqual(bot.call.call_args.kwargs['text'], 'Yêu cầu hết hạn hoặc đã xử lý.')
        resumed = State(self.path, self.root)
        self.assertEqual(resumed.control()['offset'], 6)
        self.assertEqual(resumed.status()['counts'], {'approved': 1})

    def test_pairing_uses_fresh_challenge_and_local_confirmation(self):
        bot = Mock()
        bot.call.side_effect = [{'id': 123, 'is_bot': True}, {'url': ''}]
        emitted = []
        def updates(_offset):
            now = int(time.time())
            valid = {'text': emitted[-1].split(': ',1)[1], 'date': now, 'from': {'id': 43},
                     'chat': {'id': 43, 'type': 'private'}}
            return [{'update_id': 1, 'message': {**valid, 'text': '/pair wrong'}},
                    {'update_id': 2, 'message': {**valid, 'date': now - 500}},
                    {'update_id': 3, 'message': valid}]
        bot.updates.side_effect = updates
        self.assertEqual(paired_bot(bot, input_line=lambda line: 'YES', emit=emitted.append), (123, 43, 43, 4))
        bot.send.assert_called_once()

    def test_commands_do_not_turn_free_text_or_old_messages_into_actions(self):
        self.state.pair(55, 77, 77, 10)
        bot = Mock()
        def update(number, text, ago=0):
            return {'update_id': number, 'message': {'text': text, 'date': int(time.time()) - ago,
                     'from': {'id': 77}, 'chat': {'type': 'private', 'id': 77}}}
        for msg in (update(9, '/resume'), update(10, '/resume', 500), update(11, '/resume && echo untrusted')):
            handle_update(bot, self.state, msg)
        self.assertEqual(self.state.control()['mode'], 'paused')
        handle_update(bot, self.state, update(12, '/resume'))
        self.assertEqual(self.state.control()['mode'], 'running')
        handle_update(bot, self.state, update(13, '/stop'))
        self.assertEqual(self.state.control()['mode'], 'stopped')

    def test_expiry_stop_lock_retry_and_dispatch_unknown(self):
        audit = self.state.queue('verify', self.sha, {})
        self.assertFalse(self.state.decide_local(audit['id'], 'wrong', 'approved'))
        self.assertTrue(self.state.decide_local(audit['id'], audit['fingerprint'], 'approved'))
        self.state.mode('running')
        old_claim = self.state.claim()
        self.state.recover()
        new_claim = self.state.claim()
        self.assertEqual(new_claim['attempts'], 2)
        self.assertNotEqual(old_claim['run_token'], new_claim['run_token'])
        self.state.finish(old_claim, 'verified')
        self.assertEqual(self.state.status()['counts'], {'running': 1})
        self.state.recover()
        self.assertIsNone(self.state.claim())
        coding = self.state.queue('coding', self.sha, {'paths': []}, issue=4)
        self.assertTrue(self.state.decide_local(coding['id'], coding['fingerprint'], 'approved'))
        self.state.claim()
        self.state.recover()
        self.assertEqual(self.state.status()['counts'], {'dispatch_unknown': 1, 'interrupted': 1})
        with self.assertRaises(ControlError):
            self.state.queue('coding', 'b' * 40, {}, issue=4)
        expired = self.state.queue('verify', 'b' * 40, {})
        with self.state.db() as db:
            db.execute('UPDATE jobs SET expires_at=0 WHERE id=?', (expired['id'],))
        self.assertFalse(self.state.decide_local(expired['id'], expired['fingerprint'], 'approved'))
        self.state.mode('stopped')
        self.assertIsNone(self.state.claim())
        if os.name == 'posix':
            with controller_lock(self.state), self.assertRaises(ControlError):
                with controller_lock(self.state):
                    self.fail('double lock')

    @unittest.skipUnless(os.name == 'posix', 'Controller process loop is POSIX')
    def test_approved_verification_runs_isolated_real_process(self):
        def git(*args):
            subprocess.run(['git', '-C', str(self.root), *args], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, check=True)
        git('init', '-q')
        (self.root / 'audit.py').write_text("from pathlib import Path\nassert Path('audit.py').is_file()\n", encoding='utf-8')
        git('add', 'audit.py')
        git('-c', 'user.name=fixture', '-c', 'user.email=fixture@example.invalid', 'commit', '-qm', 'fixture')
        job = self.state.queue('verify', repository_sha(self.root), {})
        self.assertTrue(self.state.decide_local(job['id'], job['fingerprint'], 'approved'))
        self.state.mode('running')
        with patch('aibotmanh.dev_controller.VERIFY_STEPS', (('audit', ('audit.py',)),)), \
                patch('aibotmanh.dev_controller.github_read', return_value={'commit': {'sha': job['base_sha']}}):
            run(self.root, self.state, once=True)
        self.assertEqual(self.state.status()['counts'], {'verified': 1})
        self.assertEqual(sorted(path.name for path in self.root.iterdir()), ['.git', 'audit.py'])

    def test_ci_evidence_uses_exact_candidate_and_requires_review(self):
        candidate = 'b' * 40
        job = self.state.queue('coding', self.sha, {'project_id': 1, 'paths': ['web/app.js']}, issue=4)
        self.state.decide_local(job['id'], job['fingerprint'], 'approved')
        self.state.mode('running')
        claim = self.state.claim()
        run_id = 'a' * 32
        self.state.finish(claim, 'remote_pending', run_id)
        remote = {'id': run_id, 'base_sha': self.sha, 'status': 'draft_pr_ready',
                  'remote': {'current_pr_head_sha': candidate}}
        unrelated = {'id': 1, 'head_sha': self.sha, 'status': 'completed', 'conclusion': 'success'}
        exact = {**unrelated, 'id': 2, 'head_sha': candidate}
        with patch('aibotmanh.dev_controller._local_api', return_value=remote), \
                patch('aibotmanh.dev_controller.github_read', side_effect=[
                    {'workflow_runs': [unrelated]}, {'workflow_runs': [unrelated, exact]},
                ]):
            reconcile(self.state, 8000, self.state.remote_job())
            self.assertEqual(self.state.status()['counts'], {'waiting_ci': 1})
            reconcile(self.state, 8000, self.state.remote_job())
            self.assertEqual(self.state.status()['counts'], {'review_required': 1})

    def test_ambiguous_dispatch_recovers_only_via_existing_issue_receipt(self):
        scope = {'project_id': 1, 'instruction': 'Review fixture description', 'paths': ['web/app.js']}
        job = self.state.queue('coding', self.sha, scope, issue=4)
        self.state.decide_local(job['id'], job['fingerprint'], 'approved')
        self.state.mode('running')
        self.state.claim()
        self.state.recover()
        run_id = 'e' * 32
        receipt = {**scope, 'id': run_id, 'base_sha': self.sha, 'status': 'dispatched'}
        with patch('aibotmanh.dev_controller._local_api', return_value=receipt) as api:
            reconcile(self.state, 8000, self.state.remote_job())
        api.assert_called_once_with(8000, 'coding/controller-issues/4?project_id=1')
        self.assertEqual(self.state.remote_job()['remote_run_id'], run_id)
        self.assertEqual(self.state.status()['counts'], {'remote_pending': 1})

    def test_base_fence_prevents_coding_dispatch(self):
        token = 'owner-fixture-' + 'x' * 40
        gh = 'github_pat_' + 'b' * 40
        with patch.dict(os.environ, {'APP_TOKEN': token, 'CODING_GITHUB_TOKEN': gh}), \
                TestClient(create_app(self.path / 'runtime-fixture.db'),
                           headers={'Authorization': 'Bearer ' + token}) as client:
            client.put('/api/coding/settings?project_id=1', json={'enabled': True})
            with patch('aibotmanh.coding.GithubCoding.request', return_value={'commit': {'sha': 'b' * 40}}) as remote:
                response = client.post('/api/coding/tasks?project_id=1', json={
                    'instruction': 'Update description in fixture', 'paths': ['web/app.js'], 'expected_base': self.sha,
                }, headers={'Idempotency-Key': 'dev-controller:issue:4'})
            self.assertEqual(response.status_code, 200, response.text)
            self.assertEqual(response.json()['status'], 'blocked_ref_changed')
            remote.assert_called_once_with('GET', '/branches/main')
            other = client.post('/api/projects', json={'name': 'Second development fixture'}).json()['id']
            duplicate = client.post(f'/api/coding/tasks?project_id={other}', json={
                'instruction': 'Update description in fixture', 'paths': ['web/app.js'], 'expected_base': self.sha,
            }, headers={'Idempotency-Key': 'dev-controller:issue:4'})
            self.assertEqual(duplicate.status_code, 409)
