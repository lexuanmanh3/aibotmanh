from dataclasses import replace
from datetime import date
from hashlib import sha256
from unittest.mock import patch

from aibotmanh.agents.seo import Metric, analyze
from aibotmanh.crawler import Response
from aibotmanh.research import ResearchService
from aibotmanh.schemas import ResearchSettings

from .fixtures import Workspace


class SEOCapabilityTests(Workspace):
    def metric(self):
        return Metric(1, 'gsc', 'clicks', 'PROPERTY FIXTURE', 'all pages', date(2025, 2, 1),
                      date(2025, 2, 28), 0, 'TEST EXPORT FIXTURE', sha256(b'TEST EXPORT FIXTURE').hexdigest())

    def test_missing_sources_are_blocked_without_default_metrics(self):
        result = analyze(self.db, self.reader, 1)
        self.assertEqual(result.status, 'blocked')
        self.assertEqual(result.metrics, ())
        self.assertEqual(set(dict(result.metric_status).values()), {'blocked_missing_source'})

    def test_compares_same_scoped_series_and_preserves_zero_and_provenance(self):
        prior = self.metric()
        current = replace(prior, start=date(2025, 3, 1), end=date(2025, 3, 28), value=5)
        unrelated = replace(current, series='one page', value=500)
        report = analyze(self.db, self.reader, 1, (current, prior, unrelated))
        comparison, = report.comparisons
        self.assertEqual((comparison.prior.value, comparison.current.value, comparison.delta), (0, 5, 5))
        self.assertEqual(comparison.prior.source_sha256, prior.source_sha256)
        self.assertEqual(dict(report.metric_status)['gsc'], 'provided_not_verified')
        self.assertEqual(dict(report.metric_status)['ga4'], 'blocked_missing_source')

    def test_rejects_unprovenanced_out_of_scope_overlapping_and_nonfinite_data(self):
        metric = self.metric()
        for changes in ({'source_ref': ''}, {'source_sha256': ''}, {'value': float('nan')},
                        {'value': True}, {'platform': 'serp'}):
            with self.subTest(changes=changes), self.assertRaises(ValueError):
                replace(metric, **changes)
        with self.assertRaises(ValueError):
            analyze(self.db, self.reader, 1, (replace(metric, project_id=self.other),))
        with self.assertRaises(ValueError):
            analyze(self.db, self.reader, 1, (metric, metric))

    def test_html_findings_are_grounded_in_persisted_markup_and_skip_plain_text(self):
        service = ResearchService(self.path)
        service.configure(1, ResearchSettings(hosts=['example.org'], enabled=True, attestation='TEST FIXTURE ONLY'))
        responses = [Response(404, {}, b''),
                     Response(200, {'content-type': 'text/plain'}, b'PLAIN TEXT FIXTURE ONLY'),
                     Response(200, {'content-type': 'text/html'}, b'<p>HTML FIXTURE ONLY</p>')]
        with patch('aibotmanh.crawler.request_once', side_effect=responses), patch('aibotmanh.crawler.time.sleep'):
            run = service.run(1, ['https://example.org/fixture.txt', 'https://example.org/fixture.html'])
        result = analyze(self.db, self.reader, 1, run_ids=(run['id'],))
        self.assertEqual(result.status, 'review')
        self.assertEqual({page.content_type for page in result.pages}, {'text/plain', 'text/html'})
        self.assertEqual({finding.field for finding in result.page_findings}, {'title', 'h1'})
        self.assertTrue(all(finding.page.url.endswith('.html') for finding in result.page_findings))
