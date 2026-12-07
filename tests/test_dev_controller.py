"""Controller state, Telegram identities, GitHub fencing and real isolated verification."""

import base64
import json
from pathlib import Path
import os
import plistlib
import subprocess
import tempfile
import time
import unittest
from types import SimpleNamespace
from unittest.mock import Mock, patch

from fastapi.testclient import TestClient

from aibotmanh.api import create_app
from aibotmanh.dev_control_state import ControlError, State, controller_lock
from aibotmanh.dev_campaign import available_tasks, read_checklist
from aibotmanh.dev_controller import (
    _telegram_tick, advance_campaign, discover_issue, propose_campaign, reconcile, repository_sha, run, system_summary,
)
from aibotmanh.dev_local_codex import CodexQuota, _check_events
from aibotmanh.dev_telegram import COMMANDS, Telegram, TelegramError, deliver_notice, handle_update, paired_bot, verify_connection
from aibotmanh.providers import ProviderError
from scripts.dev_controller import launch_config, use_telegram


class DevelopmentControllerTests(unittest.TestCase):
    def setUp(self):
        base = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.root = base / 'repository'
        self.root.mkdir()
        self.path = base / 'state'
        self.state = State(self.path, self.root)
        self.sha = 'a' * 40

    def test_paired_run_defaults_to_telegram_but_once_and_local_only_do_not(self):
        args = SimpleNamespace(once=False, local_only=False, telegram=False, keychain=False)
        self.assertFalse(use_telegram(args, self.state))
        self.state.pair(55, 77, 77, 0)
        self.assertTrue(use_telegram(args, self.state))
        args.local_only = True
        self.assertFalse(use_telegram(args, self.state))
        args.local_only = False
        args.once = True
        self.assertFalse(use_telegram(args, self.state))

    def test_paused_polling_replies_to_owner_status_after_an_inbound_send_failure(self):
        self.state.pair(55, 77, 77, 5)
        bot = Mock()
        now = int(time.time())
        message = {'date': now - 600, 'text': '/status@TestBot', 'from': {'id': 77},
                   'chat': {'id': 77, 'type': 'private'}}
        bot.updates.return_value = [
            {'update_id': 5, 'message': {**message, 'text': '/status@DifferentBot'}},
            {'update_id': 6, 'message': {**message, 'text': '/resume'}},
            {'update_id': 7, 'message': message},
            {'update_id': 8, 'message': message},
        ]
        bot.send.side_effect = [TelegramError('sendMessage', 'http_429'), {'message_id': 1}]
        self.assertTrue(_telegram_tick(bot, self.state, self.state.control(), 'TestBot', None))
        bot.updates.assert_called_once_with(5)
        self.assertEqual(bot.send.call_count, 2)
        self.assertIn('tạm dừng', bot.send.call_args.args[1])
        status = self.state.status()
        self.assertEqual(status['mode'], 'paused')
        self.assertEqual(status['telegram']['offset'], 9)
        self.assertEqual(status['telegram']['outcome'], 'replied')
        self.assertEqual(status['telegram']['error_code'], 'http_429')
        self.assertIsNotNone(status['telegram']['last_reply_at'])

    def test_polling_conflict_rechecks_webhook_and_never_exposes_provider_detail(self):
        self.state.pair(55, 77, 77, 5)
        bot = Mock()
        bot.updates.side_effect = TelegramError('getUpdates', 'http_409')
        bot.call.side_effect = [{'id': 55}, {'url': ''}]
        self.assertFalse(_telegram_tick(bot, self.state, self.state.control(), None, None))
        status = self.state.status()['telegram']
        self.assertEqual((status['state'],status['error_operation'],status['error_code']),
                         ('blocked','getUpdates','http_409'))
        bot.call.side_effect = [{'id': 55}, {'url': 'https://example.invalid/do-not-expose'}]
        self.assertFalse(_telegram_tick(bot, self.state, self.state.control(), None, None))
        self.assertEqual(self.state.status()['telegram']['error_code'], 'webhook_enabled')
        self.assertNotIn('do-not-expose', str(self.state.status()))
        with patch('aibotmanh.dev_telegram.json_response', side_effect=ProviderError('secret fixture body', 'http_409')):
            with self.assertRaisesRegex(TelegramError, r'^Telegram getUpdates: http_409$'):
                Telegram('12345678:' + 'b' * 35).updates(0)

    def test_wrong_bot_identity_is_detected_without_changing_pairing(self):
        self.state.pair(55, 77, 77, 15)
        bot = Mock()
        bot.call.return_value = {'id': 56}
        with self.assertRaisesRegex(TelegramError, 'bot_mismatch'):
            verify_connection(bot, self.state.control()['bot_id'])
        bot.call.assert_called_once_with('getMe')
        self.assertEqual(self.state.status()['telegram']['offset'], 15)

    def test_telegram_reply_needs_a_real_receipt_for_the_expected_chat(self):
        bot = Telegram('12345678:' + 'b' * 35)
        with patch.object(bot, 'call', side_effect=[{'chat': {'id': 78}, 'message_id': 1},
                                                   {'chat': {'id': 77}, 'message_id': 2}]):
            with self.assertRaisesRegex(TelegramError, 'invalid_response'):
                bot.send(77, 'test status')
            self.assertEqual(bot.send(77, 'test status')['message_id'], 2)

    def test_offset_resets_only_after_idle_window(self):
        self.state.pair(55, 77, 77, 420)
        self.assertEqual(self.state.telegram_offset(), 420)
        with self.state.db() as db:
            db.execute('UPDATE telegram_health SET last_update_at=?', (time.time() - 8 * 86400,))
        self.assertEqual(self.state.telegram_offset(), 0)
        self.assertEqual(self.state.telegram(5, 77, 77), 'accepted')
        self.assertEqual(self.state.telegram_offset(), 6)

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

    def test_paired_bot_supports_all_commands_and_vietnamese_while_stopped(self):
        self.state.pair(55, 77, 77, 0)
        job = self.state.queue('verify', self.sha, {})
        self.state.mark_announced(job['id'])
        bot = Mock()
        now = int(time.time())
        phrases = {'Hệ thống làm đến đâu rồi?': '/progress', 'Con bao nhieu nhiem vu?': '/tasks',
                   'Đang gặp lỗi gì?': '/report', 'Tiếp tục hoàn thiện hệ thống.': '/resume',
                   'Gửi báo cáo bảo mật.': '/security'}
        messages = [(command, command) for command in COMMANDS] + list(phrases.items())
        for index, (text, expected) in enumerate(messages, 1):
            with self.subTest(text=text):
                message = {'text': text, 'date': now, 'from': {'id': 77}, 'chat': {'id': 77, 'type': 'private'}}
                bot.updates.return_value = [{'update_id': index, 'message': message}]
                _telegram_tick(bot, self.state, self.state.control(), 'TestBot', None)
                self.assertEqual(self.state.status()['telegram']['command'], expected)
                if expected == '/help':
                    self.assertTrue(all(command in bot.send.call_args.args[1] for command in COMMANDS))
                elif expected == '/tasks' and text == '/tasks':
                    self.assertIn('còn 1 việc', bot.send.call_args.args[1])
        self.assertEqual(self.state.control()['mode'], 'running')
        self.assertFalse(self.state.decide_local(job['id'], job['fingerprint'], 'approved'))

    def test_forwarded_and_unpaired_natural_commands_cannot_resume(self):
        self.state.pair(55, 77, 77, 0)
        bot = Mock()
        message = {'text': 'Tiếp tục hoàn thiện hệ thống.', 'date': int(time.time()), 'from': {'id': 77},
                   'chat': {'id': 77, 'type': 'private'}}
        for index, changes in enumerate(({'forward_origin': {'type': 'user'}}, {'from': {'id': 78}},
                                         {'text': 'Không tiếp tục hoàn thiện hệ thống.'}), 1):
            handle_update(bot, self.state, {'update_id': index, 'message': {**message, **changes}})
        self.assertEqual(self.state.control()['mode'], 'paused')
        bot.send.assert_called_once()
        self.assertIn('/help', bot.send.call_args.args[1])

    def test_quick_resume_cannot_reenable_stopped_verification(self):
        job = self.state.queue('verify', self.sha, {})
        self.state.decide_local(job['id'], job['fingerprint'], 'approved')
        self.state.mode('running')
        claim = self.state.claim()
        self.state.mode('stopped')
        self.state.mode('running')
        self.assertTrue(self.state.stop_requested(claim))
        self.state.finish(claim, 'verified')
        self.assertEqual(self.state.status()['counts'], {'interrupted': 1})

    def test_intake_only_persists_qualified_issue_once_with_exact_remote_sha(self):
        body = {'project_id': 1, 'instruction': 'Improve fixture text', 'paths': ['web/app.js']}
        issue = {'number': 4, 'user': {'id': 121114933}, 'state': 'open', 'comments': 0,
                 'labels': [{'name': 'aibotmanh-controller-ready'}], 'body': json.dumps(body)}
        protected = {**issue, 'number': 3, 'body': json.dumps({**body, 'paths': ['aibotmanh/dev_telegram.py']})}
        other = {**issue, 'number': 2, 'body': json.dumps({**body, 'project_id': 2})}
        external = {**issue, 'number': 1, 'user': {'id': 121}}
        self.assertIsNone(self.state.intake_slot())
        self.state.mode('running')
        self.assertEqual(self.state.intake_slot(), 1)
        with patch('aibotmanh.dev_controller.issue_page', return_value=([external, other, protected, issue], False)), \
                patch('aibotmanh.dev_controller.github_read', return_value={'commit': {'sha': self.sha}}) as github:
            discover_issue(self.state, 1, 1)
            self.assertIsNone(self.state.intake_slot())
            job = self.state.pending_notice()
            self.assertEqual((job['issue'], job['base_sha'], job['state']), (4, self.sha, 'awaiting_approval'))
            self.assertEqual(json.loads(job['scope'])['project_id'], 1)
            self.state.decide_local(job['id'], job['fingerprint'], 'rejected')
            discover_issue(self.state, 1, 1)
        github.assert_called_once_with('/branches/main')
        self.assertEqual(self.state.status()['counts'], {'rejected': 1})

    def test_upgraded_controller_skips_landed_issue_in_previously_approved_campaign(self):
        official = {'commit': {'sha': self.sha}}
        checklist = '- [ ] F05 Parent item still has Docker work\n'
        source = {'type': 'file', 'path': 'docs/MASTER_TASKS.md', 'encoding': 'base64',
                  'content': base64.b64encode(checklist.encode()).decode()}
        self.state.mode('running')
        job = self.state.queue('campaign', self.sha, {'project_id': 1, 'issues': [
            {'number': 5, 'scope': {'task_id': 'F05', 'github_intake': True}},
        ]})
        self.state.decide_local(job['id'], job['fingerprint'], 'approved')
        with patch('aibotmanh.dev_controller.github_read', side_effect=[official, source]) as read:
            advance_campaign(self.state, 8000, self.state.campaign())
        self.assertEqual(read.call_count, 2)
        self.assertEqual(self.state.campaign()['state'], 'campaign_exhausted')
        self.assertFalse(self.state.known_issue(5))

    def test_campaign_needs_one_approval_and_selects_checklist_order_and_dependencies(self):
        def item(number, task, dependencies=(), title='Campaign fixture'):
            return {'number': number, 'title': title, 'user': {'id': 121114933}, 'state': 'open', 'comments': 0,
                    'labels': [{'name': 'aibotmanh-controller-ready'}], 'body': json.dumps({
                        'project_id': 1, 'instruction': 'Change fixture label', 'paths': ['web/app.js'],
                        'task_id': task, 'depends_on': list(dependencies),
                    })}

        def fixture_checklist(text):
            return {'type': 'file', 'path': 'docs/MASTER_TASKS.md', 'encoding': 'base64',
                    'content': base64.b64encode(text.encode()).decode()}

        initial = '- [ ] F05 Base fixture\n- [ ] R03 Next fixture\n- [ ] O01 Ambiguous\n- [x] O01 Another completed row\n'
        self.assertEqual(list(available_tasks(read_checklist(lambda _: fixture_checklist(initial), self.sha))), ['F05', 'R03'])
        official = {'commit': {'sha': self.sha}}
        next_base = {'commit': {'sha': 'c' * 40}}
        first, second, assigned = item(106, 'F05'), item(107, 'R03', ('F05',)), item(108, 'F05', title='[Codex] Already owned')
        excluded = [item(5, 'F05'), item(6, 'R03'), item(7, 'F05'), item(109, 'F05', title='[MASTER] Supervision')]
        self.state.pair(55, 77, 77, 0)
        with patch('aibotmanh.dev_controller.github_read', side_effect=[official, fixture_checklist(initial)]), \
                patch('aibotmanh.dev_controller.issue_page', return_value=([assigned, second, first, *excluded], False)):
            campaign = propose_campaign(self.state, 1)
        self.assertEqual([row['number'] for row in json.loads(campaign['scope'])['issues']], [106, 107])
        self.state.mode('running')
        scope = json.loads(campaign['scope'])['issues'][0]['scope']
        with self.assertRaises(ControlError):
            self.state.queue('coding', self.sha, scope, issue=106, intake=True, campaign_id=campaign['id'])
        self.state.mark_announced(campaign['id'])
        bot = Mock()
        handle_update(bot, self.state, {'update_id': 1, 'callback_query': {
            'from': {'id': 77}, 'id': 'fixture', 'data': 'a:' + campaign['id'],
            'message': {'chat': {'id': 77, 'type': 'private'}},
        }})
        configured = {'enabled': True, 'credential_configured': True}
        with patch('aibotmanh.dev_controller.github_read', side_effect=[official, fixture_checklist(initial), first]), \
                patch('aibotmanh.dev_controller._local_api', return_value=configured):
            advance_campaign(self.state, 8000, self.state.campaign())
        claim = self.state.claim()
        self.assertEqual(claim['issue'], 106)
        self.state.finish(claim, 'reviewed')
        restarted = State(self.path, self.root)
        with patch('aibotmanh.dev_controller.github_read', side_effect=[official, fixture_checklist(initial)]):
            advance_campaign(restarted, 8000, restarted.campaign())
        self.assertIsNone(restarted.claim())
        merged = initial.replace('[ ] F05', '[x] F05')
        with patch('aibotmanh.dev_controller.github_read', side_effect=[next_base, fixture_checklist(merged), second]), \
                patch('aibotmanh.dev_controller._local_api', return_value=configured):
            advance_campaign(restarted, 8000, restarted.campaign())
        claim = restarted.claim()
        self.assertEqual((claim['issue'], claim['base_sha']), (107, 'c' * 40))
        restarted.finish(claim, 'reviewed')
        accepted = merged.replace('[ ]', '[x]')
        passed = {'id': 3, 'event': 'push', 'head_branch': 'main', 'head_sha': 'c' * 40,
                  'status': 'completed', 'conclusion': 'success'}
        with patch('aibotmanh.dev_controller.github_read', side_effect=[next_base, fixture_checklist(accepted),
                   {'workflow_runs': [{**passed, 'head_branch': 'unrelated'}]}]):
            advance_campaign(restarted, 8000, restarted.campaign())
        self.assertEqual(restarted.control()['mode'], 'running')
        with patch('aibotmanh.dev_controller.github_read', side_effect=[next_base, fixture_checklist(accepted),
                   {'workflow_runs': [passed]}, next_base]):
            advance_campaign(restarted, 8000, restarted.campaign())
        self.assertEqual(restarted.control()['mode'], 'stopped')
        self.assertEqual(restarted.pending_report(stopped=True)['state'], 'system_accepted')

    def test_launch_config_round_trips_existing_state_and_private_credential_names(self):
        config = plistlib.loads(plistlib.dumps(launch_config(self.state, 8000, True, 1, 1)))
        args = config['ProgramArguments']
        self.assertIn(str(self.state.directory), args)
        self.assertIn('--keychain', args)
        self.assertIn('--coding-keychain', args)
        self.assertEqual(args[args.index('--github-project') + 1], '1')
        self.assertNotIn('EnvironmentVariables', config)

    def test_state_upgrade_preserves_pairing_offset_and_jobs(self):
        self.state.pair(55, 77, 77, 19)
        job = self.state.queue('verify', self.sha, {})
        with self.state.db() as db:
            db.execute('DROP TABLE intake')
            db.execute('DROP TABLE reconciliation')
        upgraded = State(self.path, self.root)
        with upgraded.db() as db:
            self.assertEqual(db.execute('PRAGMA integrity_check').fetchone()[0], 'ok')
        self.assertEqual(upgraded.control()['bot_id'], 55)
        self.assertEqual(upgraded.control()['owner_chat'], 77)
        self.assertEqual(upgraded.telegram_offset(), 19)
        self.assertEqual(upgraded.pending_notice()['fingerprint'], job['fingerprint'])

    def test_security_summary_includes_only_known_findings_from_selected_project(self):
        reports = [{'status': 'attention', 'report': {'checks': [
            {'code': 'stored_sensitive_content', 'status': 'error', 'count': 2, 'details': 'fixture private'},
            {'code': 'fixture private', 'status': 'error', 'count': 1},
        ]}}]
        with patch('aibotmanh.dev_controller._local_api', return_value=reports) as api:
            summary = system_summary(8000, 1)
        api.assert_called_once_with(8000, 'system-checks?project_id=1&limit=1&current_runtime=true', timeout=3)
        self.assertIn('Bản ghi có dấu hiệu chứa dữ liệu nhạy cảm · 2', summary)
        self.assertNotIn('fixture private', summary)
        with patch('aibotmanh.dev_controller._local_api', return_value=[{'status': []}]):
            self.assertIn('chưa có báo cáo đã xác minh', system_summary(8000, 1))

    def test_auditor_refreshes_stale_report_but_reuses_a_recent_one(self):
        old = {'status': 'incomplete', 'created_at': time.time() - 900, 'report': {}}
        with patch('aibotmanh.dev_controller._local_api', side_effect=[[old], {'status': 'ok'}]) as api:
            self.assertIn('ổn trong phạm vi đã kiểm', system_summary(8000, 1, refresh=True))
        self.assertEqual(api.call_args.kwargs, {'payload': {}, 'timeout': 8})
        with patch('aibotmanh.dev_controller._local_api', return_value=[{**old, 'created_at': time.time()}]) as api:
            self.assertIn('chưa đủ dữ liệu', system_summary(8000, 1, refresh=True))
        api.assert_called_once()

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
        unrelated = {'id': 1, 'head_sha': self.sha, 'event': 'pull_request', 'status': 'completed', 'conclusion': 'success'}
        exact = {**unrelated, 'id': 2, 'head_sha': candidate}
        action_required = {**exact, 'status': 'action_required', 'conclusion': None}
        with patch('aibotmanh.dev_controller._local_api', return_value=remote), \
                patch('aibotmanh.dev_controller.github_read', side_effect=[
                    {'workflow_runs': [unrelated]}, {'workflow_runs': [action_required]},
                    {'workflow_runs': [action_required]}, {'workflow_runs': [unrelated, exact]},
                ]):
            reconcile(self.state, 8000, self.state.remote_job())
            self.assertEqual(self.state.status()['counts'], {'waiting_ci': 1})
            self.assertIsNone(self.state.pending_report())
            reconcile(self.state, 8000, self.state.remote_job())
            notice = self.state.pending_report()
            self.assertIn('github_ci_requires_approval:', notice['evidence'])
            self.state.mark_reported(notice)
            reconcile(self.state, 8000, self.state.remote_job())
            self.assertIsNone(self.state.pending_report())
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

    def test_local_quota_pauses_and_recovery_preserves_dispatch_fence(self):
        self.state.enable_local_coding()
        scope = {'project_id': 1, 'instruction': 'A local fixture', 'paths': ['web/app.js']}
        job = self.state.queue('coding', self.sha, scope, issue=5)
        self.state.decide_local(job['id'], job['fingerprint'], 'approved')
        self.state.mode('running')
        first = self.state.claim()
        self.assertEqual(first['runner'], 'chatgpt')
        self.state.pause_for_quota(first)
        self.assertEqual(self.state.control()['mode'], 'paused')
        self.assertEqual(self.state.pending_report()['evidence'], 'chatgpt_usage_limit')
        self.assertIsNone(self.state.claim())
        self.state.mode('running')
        self.assertEqual(self.state.claim()['expires_at'], first['expires_at'])
        self.state.recover()
        self.assertEqual(self.state.status()['counts'], {'approved': 1})
        self.assertEqual(self.state.control()['mode'], 'paused')
        self.state.mode('running')
        self.assertTrue(self.state.mark_local_dispatch(self.state.claim()))
        self.state.recover()
        self.assertEqual(self.state.remote_job()['state'], 'dispatch_unknown')
        with patch('aibotmanh.dev_controller._local_api', return_value={'status': 'dispatching'}) as api:
            reconcile(self.state, 8000, self.state.remote_job())
        api.assert_called_once_with(8000, 'coding/controller-issues/5?project_id=1&local=true')

    def test_local_retry_preserves_cloud_failure_and_requires_approval_after_campaign_ends(self):
        scope = {'project_id': 1, 'issue_version': 'original-version', 'instruction': 'Local fixture',
                 'paths': ['web/app.js'], 'task_id': 'F05'}
        self.state.pair(55, 77, 77, 0)
        campaign = self.state.queue('campaign', self.sha, {'issues': [{'number': 5, 'scope': scope}]})
        self.state.decide_local(campaign['id'], campaign['fingerprint'], 'approved')
        self.state.mode('running')
        previous = self.state.queue('coding', self.sha, scope, issue=5, intake=True, campaign_id=campaign['id'])
        self.state.finish(self.state.claim(), 'blocked', 'coding_workflow_failed')
        self.state.seal_campaign(self.state.campaign(), False, 'campaign_exhausted_checklist_open')
        self.state.mode('paused')
        with self.assertRaises(ControlError):
            self.state.enable_local_coding(5, 'c' * 40, 'changed-version')
        self.state.enable_local_coding(5, 'c' * 40, 'original-version')
        notice = self.state.pending_notice()
        self.assertEqual(notice['state'], 'awaiting_approval')
        self.assertEqual(notice['base_sha'], 'c' * 40)
        self.assertNotEqual(notice['id'], previous['id'])
        self.assertEqual(self.state.status()['counts'], {'campaign_exhausted': 1, 'blocked': 1, 'awaiting_approval': 1})
        self.state.mode('running')
        self.assertIsNone(self.state.claim())
        self.state.decide_local(notice['id'], notice['fingerprint'], 'approved')
        local = self.state.claim()
        self.assertEqual(local['runner'], 'chatgpt')
        self.state.finish(local, 'blocked', 'coding_workflow_failed')
        self.state.mode('paused')
        with self.assertRaises(ControlError):
            self.state.enable_local_coding(5, notice['base_sha'], 'original-version')
        self.state.enable_local_coding(5, 'd' * 40, 'original-version')
        retry = self.state.pending_notice()
        self.assertEqual(retry['runner'], 'chatgpt-retry')
        self.assertEqual(retry['state'], 'awaiting_approval')
        self.state.mode('running')
        self.assertIsNone(self.state.claim())
        with patch('aibotmanh.dev_control_state.time.time', return_value=retry['expires_at'] + 1):
            self.assertIsNone(self.state.claim())
            self.state.mode('paused')
            self.state.enable_local_coding(5, 'd' * 40, 'original-version')
            renewed = self.state.pending_notice()
            with self.assertRaises(ControlError):
                self.state.enable_local_coding(5, 'd' * 40, 'original-version')
        self.assertEqual(renewed['runner'], 'chatgpt-retry')
        self.assertEqual(renewed['state'], 'awaiting_approval')
        self.assertNotEqual(renewed['id'], retry['id'])
        self.state.mark_announced(renewed['id'])
        self.assertEqual(self.state.telegram(1, 77, 77, decision=(retry['id'], 'approved')), 'expired_or_used')
        self.state.mode('running')
        self.assertIsNone(self.state.claim())
        self.assertEqual(self.state.telegram(2, 77, 77, decision=(renewed['id'], 'approved')), 'accepted')
        claimed = self.state.claim()
        self.assertEqual(claimed['id'], renewed['id'])
        self.assertTrue(self.state.mark_local_dispatch(claimed))
        self.state.recover()
        with patch('aibotmanh.dev_controller._local_api', return_value={'status': 'dispatching'}) as api:
            reconcile(self.state, 8000, self.state.remote_job())
        api.assert_called_once_with(8000, 'coding/controller-issues/5?project_id=1&local=true&retry=true')

    def test_local_recovery_cannot_revive_a_stopped_run(self):
        self.state.enable_local_coding()
        job = self.state.queue('coding', self.sha, {}, issue=5)
        self.state.decide_local(job['id'], job['fingerprint'], 'approved')
        self.state.mode('running')
        claimed = self.state.claim()
        self.state.mode('stopped')
        self.state.mode('running')
        self.assertFalse(self.state.mark_local_dispatch(claimed))
        self.state.recover()
        self.assertEqual(self.state.status()['counts'], {'interrupted': 1})

    def test_local_codex_classifies_quota_and_rejects_tool_activity(self):
        events = self.path / 'events.jsonl'
        for event, error in [({'type': 'turn.failed', 'error': {'message': 'usage_limit_reached'}}, CodexQuota),
                             ({'type': 'item.started', 'item': {'type': 'command_execution'}}, ControlError)]:
            events.write_text(json.dumps(event) + '\n', encoding='utf-8')
            with self.assertRaises(error):
                _check_events(events)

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
