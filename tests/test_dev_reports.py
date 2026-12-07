"""Progress notices use only the existing owner Telegram channel and survive restart."""

import io
import json
from pathlib import Path
import tempfile
import unittest
from urllib.error import HTTPError
from unittest.mock import Mock, patch

from aibotmanh import dev_reports
from aibotmanh.dev_control_state import ControlError, State
from aibotmanh.dev_controller import _telegram_tick
from aibotmanh.dev_telegram import Telegram, TelegramError


SHA = 'c' * 40
OWNER = {'owner_user': 73001, 'owner_chat': 73001, 'bot_id': 73002}


class DevelopmentReportsTests(unittest.TestCase):
    def setUp(self):
        self.folder = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.state = State(self.folder / 'state', self.folder / 'repository')
        self.state.pair(OWNER['bot_id'], OWNER['owner_user'], OWNER['owner_chat'], 0)
        self.state.mode('stopped')

    def enqueue(self, outcome='completed', detail='verified', ci_run=451):
        return dev_reports.enqueue(self.state, 'T02', SHA, outcome, detail, ci_run)

    def test_exact_main_ci_for_completed_receipts(self):
        run = {'id': 451, 'head_sha': SHA, 'head_branch': 'main', 'event': 'push',
               'path': '.github/workflows/ci.yml@main', 'status': 'completed', 'conclusion': 'success'}
        github = Mock(return_value=run)
        dev_reports.verify_ci(github, SHA, 451)
        github.assert_called_once_with('/actions/runs/451')
        for changed in ({'head_sha': 'd' * 40}, {'head_branch': 'other'}, {'event': 'pull_request'},
                        {'path': '.github/workflows/ci.yml@other'}, {'conclusion': 'failure'}):
            with self.assertRaises(ControlError):
                dev_reports.verify_ci(lambda _: {**run, **changed}, SHA, 451)
        with self.assertRaises(ControlError):
            self.enqueue(ci_run=None)

    def test_stopped_controller_confirms_one_message_across_restart_without_touching_approvals(self):
        first = self.enqueue()
        self.assertEqual(self.enqueue(detail='fixture_only')['id'], first['id'])
        bot = Telegram('12345678:' + 'p' * 35)
        sent = {'chat': {'id': OWNER['owner_chat']}, 'message_id': 997}
        with patch.object(bot, 'updates', return_value=[]), patch.object(bot, 'call', return_value=sent) as call:
            self.assertTrue(_telegram_tick(bot, self.state, OWNER, None, None))
            self.state.recover()
            self.assertTrue(_telegram_tick(bot, self.state, OWNER, None, None))
        call.assert_called_once()
        self.assertEqual(call.call_args.kwargs['chat_id'], OWNER['owner_chat'])
        self.assertIn('/actions/runs/451', call.call_args.kwargs['text'])
        receipt = dev_reports.receipt(self.state, first['id'])
        self.assertEqual((receipt['delivery'], receipt['attempts']), ('confirmed', 1))
        self.assertIsNotNone(receipt['confirmed_at'])
        self.assertNotIn('pairing', receipt)
        self.assertNotIn('message_id', receipt)
        self.assertEqual(self.state.control()['mode'], 'stopped')
        self.assertEqual(self.state.status()['counts'], {})

    def test_only_explicit_rate_limit_retries_after_telegram_delay_and_stops_after_three(self):
        with patch('time.time', return_value=1000):
            report = self.enqueue()
        bot = Telegram('12345678:' + 'p' * 35)
        telegram_error = {'ok': False, 'error_code': 429, 'parameters': {'retry_after': 93}}

        def rate_limited(_url, timeout):
            raise HTTPError('https://api.telegram.org/safe-fixture', 429, 'Too many requests', {},
                            io.BytesIO(json.dumps(telegram_error).encode()))

        with patch('urllib.request.OpenerDirector.open', side_effect=rate_limited):
            for attempt in range(1, 4):
                with patch('time.time', return_value=1000 + 93 * attempt):
                    with self.assertRaises(TelegramError):
                        dev_reports.deliver(bot, self.state, OWNER)
                    if attempt < 3:
                        self.assertIsNone(dev_reports.claim(self.state, OWNER))
        receipt = dev_reports.receipt(self.state, report['id'])
        self.assertEqual((receipt['attempts'], receipt['delivery']), (3, 'failed'))

    def test_ambiguous_transport_and_interrupted_claim_do_not_replay(self):
        report = self.enqueue()
        bot = Telegram('12345678:' + 'p' * 35)
        envelope = {'ok': True, 'error_code': 429, 'parameters': {'retry_after': 1}}
        with patch('aibotmanh.dev_telegram.json_response', return_value=envelope) as reply:
            with self.assertRaises(TelegramError):
                dev_reports.deliver(bot, self.state, OWNER)
            dev_reports.deliver(bot, self.state, OWNER)
        reply.assert_called_once()
        self.assertEqual(dev_reports.receipt(self.state, report['id'])['delivery'], 'unknown')
        blocked = self.enqueue('blocked', 'credential_missing', None)
        self.assertIsNotNone(dev_reports.claim(self.state, OWNER))
        State(self.state.directory, self.folder / 'repository').recover()
        self.assertEqual(dev_reports.receipt(self.state, blocked['id'])['error'], 'interrupted_after_claim')
        self.assertIsNone(dev_reports.claim(self.state, OWNER))

    def test_repairing_does_not_send_to_a_changed_owner(self):
        report = self.enqueue()
        self.state.pair(88000, 89000, 89000, 0)
        bot = Mock()
        dev_reports.deliver(bot, self.state, self.state.control())
        bot.send.assert_not_called()
        self.assertEqual(dev_reports.receipt(self.state, report['id'])['error'], 'pairing_changed')
