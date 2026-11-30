"""Explicit operator-requested live public crawl in a temporary DB; summary excludes snapshots."""

import argparse
import json
from pathlib import Path
import sys
import tempfile

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))

from aibotmanh.crawler import host_name
from aibotmanh.research import ResearchService
from aibotmanh.schemas import ResearchSettings
from aibotmanh.storage import initialize


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--domain',required=True)
    parser.add_argument('--url')
    parser.add_argument('--summary-file',type=Path,required=True)
    args=parser.parse_args()
    domain=host_name(args.domain)
    (ROOT/'data').mkdir(exist_ok=True)
    with tempfile.TemporaryDirectory(dir=ROOT/'data',prefix='live-public-probe-') as folder:
        db=Path(folder)/'probe.db';initialize(db)
        service=ResearchService(db)
        service.configure(1,ResearchSettings(hosts=[domain],enabled=True,attestation='Operator explicitly requested a public crawl of this domain; no analytics credentials used'))
        result=service.run(1,[args.url or 'https://'+domain+'/'])
        report=result['report']
        summary={'scope':'Actual public HTTPS crawl via project policy in temporary database; no AI, GSC, GA4 or SERP metrics. Raw snapshots and page excerpt are excluded.',
            'domain':domain,'status':result['status'],'started_at':result['started_at'],
            'pages':[{key:page[key] for key in ('url','fetched_at','http_status','bytes','body_sha256','content_type','title','source_status','verification','robots_checks')} for page in report['pages']],
            'errors':report['errors'],'metrics':report['metrics']}
        args.summary_file.parent.mkdir(parents=True,exist_ok=True)
        args.summary_file.write_text(json.dumps(summary,ensure_ascii=False,indent=2)+'\n',encoding='utf-8')
        print(json.dumps(summary,ensure_ascii=True))
        return 0 if result['status']=='completed' else 2


if __name__=='__main__':sys.exit(main())
