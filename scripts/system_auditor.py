"""Run persisted deterministic checks once or periodically; no external calls."""

import argparse
import json
import os
from pathlib import Path
import sys
import time

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))

from fastapi import HTTPException
from aibotmanh.system_checks import SystemCheckService


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--project-id',type=int,required=True)
    parser.add_argument('--once',action='store_true')
    parser.add_argument('--interval',type=int,default=300)
    args=parser.parse_args()
    if not 1<=args.project_id<=2**63-1 or not 30<=args.interval<=86400:
        parser.error('project-id must be positive signed64; interval must be 30..86400 seconds')
    path=Path(os.getenv('DB_PATH','data/workspace.db'))
    path=path if path.is_absolute() else ROOT/path
    # No initialize: operator must use a migrated existing DB; never bootstrap or
    # create directories/empty databases as a side effect of diagnostics.
    if not path.is_file():
        print(json.dumps({'status':'blocked','reason':'database_missing'}));return 1
    try:
        while True:
            try:
                report=SystemCheckService(path).run(args.project_id)
                print(json.dumps(report,ensure_ascii=True),flush=True)
                code=0 if report['status']=='ok' else 2
            except HTTPException as error:
                print(json.dumps({'status':'blocked','http_status':error.status_code,'reason':'system_check_unavailable'}),flush=True)
                code=1
            if args.once:
                return code
            time.sleep(args.interval)
    except KeyboardInterrupt:
        return 0


if __name__=='__main__':
    sys.exit(main())
