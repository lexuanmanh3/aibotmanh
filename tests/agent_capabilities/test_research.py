from unittest.mock import patch

from fastapi import HTTPException

from aibotmanh.agents.research import build_report
from aibotmanh.crawler import Response
from aibotmanh.research import ResearchService
from aibotmanh.schemas import ResearchSettings

from .fixtures import Workspace


class ResearchCapabilityTests(Workspace):
    def test_uses_persisted_crawl_excerpt_and_hash_from_labeled_transport_fixture(self):
        service = ResearchService(self.path)
        service.configure(1, ResearchSettings(hosts=['example.org'], enabled=True, attestation='TEST FIXTURE ONLY'))
        robots = Response(404, {}, b'')
        page = Response(200, {'content-type': 'text/html'}, b'<p>Changelog architecture TEST FIXTURE ONLY.</p>')
        with patch('aibotmanh.crawler.request_once', side_effect=[robots, page]), patch('aibotmanh.crawler.time.sleep'):
            run = service.run(1, ['https://example.org/'])
        with patch('aibotmanh.crawler.request_once') as transport:
            report = build_report(self.db, self.reader, 1, 'Tìm nguồn về architecture', run_ids=(run['id'],))
            transport.assert_not_called()
        self.assertEqual(report.status, 'review')
        observation, = report.observations
        self.assertEqual(observation.quote, 'Changelog architecture TEST FIXTURE ONLY.')
        self.assertEqual(observation.source.body_sha256, run['report']['pages'][0]['body_sha256'])
        self.assertEqual(observation.source.run_id, run['id'])
        self.assertEqual(report.verification, 'untrusted_fetched_not_owner_confirmed')
        self.assertEqual(build_report(self.db, self.reader, 1, 'architecture', required_quotes=2).status, 'blocked')
        self.assertEqual(build_report(self.db, self.reader, 1, 'cà phê').status, 'blocked')
        isolated = build_report(self.db, self.owner, self.other, 'architecture', run_ids=(run['id'],))
        self.assertEqual((isolated.status, isolated.observations), ('blocked', ()))

    def test_url_or_unverified_knowledge_alone_does_not_qualify(self):
        self.knowledge(confirmed=False)
        result = build_report(self.db, self.reader, 1, 'Logistics https://example.org/')
        self.assertEqual((result.status, result.observations), ('blocked', ()))
        with self.assertRaises(HTTPException) as failure:
            build_report(self.db, self.reader, self.other, 'Logistics')
        self.assertEqual(failure.exception.status_code, 404)
