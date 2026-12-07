"""Hourly scoped monitor records only safe status codes and deduplicates alerts."""

from pathlib import Path
import http.client
import os
import tempfile
import unittest
from unittest.mock import Mock, patch

from aibotmanh import dev_monitor
from aibotmanh.dev_control_state import ControlError, State
from aibotmanh.dev_controller import APP_TOKEN_ENV, system_summary
from aibotmanh.dev_telegram import report as telegram_report


SHA = 'a' * 40
NOW = 1_000_000
WORKER = ('expired_worker_leases', 'worker_task_fence_mismatch', 'stalled_synchronous_runs')


class MonitorTests(unittest.TestCase):
    def setUp(self):
        folder = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.root, self.directory = folder / 'repo', folder / 'state'
        self.state = State(self.directory, self.root)
        self.state.pair(44, 55, 55, 0)
        self.state.mode('stopped')
        self.responses = {
            'system-checks?project_id=1&limit=1&current_runtime=true': [{
                'created_at': NOW, 'status': 'ok', 'report': {'checks': [
                    {'code': code, 'status': 'passed', 'count': 0} for code in (*WORKER, 'blocked_jobs')],
                    'private': 'never forward fixture detail'}}],
            'jobs?project_id=1&limit=10': [],
            'openclaw/settings?project_id=1': {'enabled': False, 'token_configured': False},
            'mcp/settings?project_id=1': {'permission_enabled': True, 'configured': False},
        }
        self.local = Mock(side_effect=lambda port, path, timeout: self.responses[path])
        self.ci = {'id': 77, 'head_sha': SHA, 'head_branch': 'main', 'event': 'push',
                   'path': '.github/workflows/ci.yml@main',
                   'status': 'completed', 'conclusion': 'success'}

    def test_hourly_controller_snapshot_survives_restart_without_duplicate_alert(self):
        gh = Mock(return_value={'workflow_runs': [self.ci]})
        with patch.object(dev_monitor, 'ready', return_value=True), patch('time.time', return_value=NOW):
            self.state.telegram_diagnostic(phase='polling', polled=True)
            dev_monitor.tick(self.state, 1, 8000, self.local, lambda: SHA, gh)
            restarted = State(self.directory, self.root)
            dev_monitor.tick(restarted, 1, 8000, self.local, lambda: SHA, gh)
        first = restarted.status()['ops_watch']
        self.assertEqual(first['checks'], {'api_db_readiness':'PASS', 'security_auditor':'PASS', 'worker_leases':'PASS',
                                          'queue':'PASS', 'mcp_configuration':'BLOCKED', 'openclaw_configuration':'SKIP',
                                          'telegram':'PASS','main_ci':'PASS'})
        self.assertEqual((first['sha'], first['ci_run']), (SHA, 77))
        self.assertEqual(gh.call_count, 1)
        self.assertEqual(self.local.call_count, 4)
        self.assertNotIn('private', str(first))
        with patch.object(dev_monitor, 'ready', return_value=True), patch('time.time', return_value=NOW+3600):
            restarted.telegram_diagnostic(phase='polling', polled=True)
            dev_monitor.tick(restarted, 1, 8000, self.local, lambda: SHA, gh)
        with restarted.db() as db:
            self.assertEqual(db.execute('SELECT outcome, count(*) FROM progress_reports GROUP BY outcome').fetchall()[0][:], ('blocked', 1))
        self.assertIn('Cấu hình MCP BLOCKED', telegram_report(restarted, '/report'))
        self.assertEqual(restarted.control()['mode'], 'stopped')

    def test_api_github_outage_and_incomplete_evidence_are_not_pass(self):
        def offline(*_args, **_kwargs):
            raise ControlError('credential-like fixture detail')

        with patch.object(dev_monitor, 'ready', return_value=False):
            result = dev_monitor.sample(self.state, 1, 8000, offline, offline, offline, NOW)
        self.assertEqual(result['checks']['api_db_readiness'], 'FAIL')
        self.assertEqual(result['checks']['main_ci'], 'BLOCKED')
        self.assertEqual(result['checks']['security_auditor'], 'BLOCKED')
        self.assertEqual(result['checks']['mcp_configuration'], 'BLOCKED')
        self.assertNotIn('fixture detail', str(result))
        self.assertEqual(dev_monitor.github_ci(lambda _: {'workflow_runs': [{**self.ci, 'head_sha': 'b'*40}]}, SHA), ('SKIP', None))
        self.assertEqual(dev_monitor.github_ci(lambda _: {'workflow_runs': [{**self.ci, 'conclusion':'failure'}]}, SHA), ('FAIL', 77))
        self.assertEqual(dev_monitor.github_ci(lambda _: {'workflow_runs': [{**self.ci, 'path': 'other.yml'}]}, SHA), ('BLOCKED', 77))
        self.assertEqual(dev_monitor.github_ci(lambda _: {'workflow_runs': [{**self.ci, 'conclusion': None}]}, SHA), ('BLOCKED', 77))
        with patch.object(dev_monitor, 'ready', return_value=False):
            truncated = Mock(side_effect=http.client.IncompleteRead(b''))
            result = dev_monitor.sample(self.state, 1, 8000, truncated, lambda: SHA, lambda _: {}, NOW)
        self.assertEqual(result['checks']['queue'], 'BLOCKED')

    def test_existing_auditor_refresh_survives_truncated_runtime_api(self):
        with patch.dict(os.environ, {APP_TOKEN_ENV: 'auditor-owner-fixture-' + 'x' * 32}), \
                patch('aibotmanh.dev_controller.build_opener') as opener:
            opener.return_value.open.side_effect = http.client.IncompleteRead(b'private fixture')
            result = system_summary(8000, 1, refresh=True)
        self.assertNotIn('private fixture', result)
        self.assertEqual(result, 'System Auditor: chưa truy cập được runtime local.')
