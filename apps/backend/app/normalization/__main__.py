import argparse
from uuid import UUID
from sqlalchemy import select
from sqlalchemy.orm import Session
from app.db import engine
from app.models import IngestionRun,Source
from app.normalization.service import normalize_item,normalize_snapshot


def main():
    parser=argparse.ArgumentParser(description='Normalize evidence; never publish')
    sub=parser.add_subparsers(dest='command',required=True)
    item=sub.add_parser('item');item.add_argument('id',type=UUID)
    item.add_argument('--ai',action='store_true');item.add_argument('--revision',default='default')
    batch=sub.add_parser('batch');batch.add_argument('source')
    args=parser.parse_args()
    if args.command=='item':
        print(normalize_item(args.id,use_ai=args.ai,revision=args.revision).model_dump_json())
    else:
        with Session(engine) as db:
            snapshot_id=db.scalar(select(IngestionRun.snapshot_id).join(Source,Source.id==IngestionRun.source_id)
                .where(Source.slug==args.source,IngestionRun.status.in_(['success','unchanged']))
                .order_by(IngestionRun.finished_at.desc()).limit(1))
        if snapshot_id is None:parser.error('No successful collection for source')
        results=normalize_snapshot(snapshot_id)
        print({'processed':len(results),'passed':sum(r.passed for r in results),'reused':sum(r.reused for r in results)})


if __name__=='__main__':main()
