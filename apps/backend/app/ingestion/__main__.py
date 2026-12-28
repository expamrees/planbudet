import argparse
import hashlib
import json
from datetime import datetime,timedelta,timezone
from pathlib import Path
from urllib.parse import urlsplit

from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from app.db import engine
from app.ingestion.adapters import ADAPTERS
from app.ingestion.collector import collect
from app.ingestion.robots import evaluate_robots
from app.models import AuditEntry, RawSnapshot, Source, SourcePolicyReview


def approve_local_review(slug, directory, reviewer, note, *, permanent=False):
    adapter=ADAPTERS[slug]
    directory=Path(directory)
    manifest=json.loads((directory/'manifest.json').read_text(encoding='utf-8'))
    if manifest['source_url']!=adapter.url or not manifest.get('official_identity_reviewed'):
        raise ValueError('Source identity must be reviewed explicitly')
    if not manifest.get('terms_reviewed') or not note.strip() or not reviewer.strip():
        raise ValueError('Terms note and reviewer are required')
    evidence={}
    documents=[]
    robots=None
    robots_absent=False
    for entry in manifest['documents']:
        filename=directory/entry['file']
        # Policy files must remain inside the explicitly selected review directory.
        if not filename.resolve().is_relative_to(directory.resolve()):raise ValueError('Invalid evidence path')
        body=filename.read_text(encoding='utf-8')
        is_robots=entry['url']==f'https://{urlsplit(adapter.url).netloc}/robots.txt'
        absent=(is_robots and entry['status'] in {404,410} and getattr(adapter,'allow_missing_robots',False)
                and manifest.get('robots_absence_reviewed') is True)
        if (entry['status']!=200 and not absent) or urlsplit(entry['url']).netloc!=urlsplit(adapter.url).netloc:
            raise ValueError('Only successful same-origin documents may support this review')
        evidence[entry['url']]={'sha256':hashlib.sha256(body.encode()).hexdigest(),
                                'observed_at':entry['observed_at'], 'file':entry['file']}
        documents.append((entry,body))
        observed=datetime.fromisoformat(entry['observed_at'])
        if observed.tzinfo is None or not timedelta(0)<=datetime.now(timezone.utc)-observed<=timedelta(hours=24):
            raise ValueError('Policy evidence must be timezone-aware and no older than 24 hours')
        if is_robots:robots=body;robots_absent=absent
    if robots is None or not evaluate_robots('' if robots_absent else robots,adapter.url).allowed:
        raise ValueError('Robots does not allow the listing')
    if len(evidence)<2:raise ValueError('Review needs robots plus public terms/identity evidence')
    with Session(engine) as db,db.begin():
        source=db.scalar(select(Source).where(Source.slug==slug).with_for_update())
        if source is None or source.scope=='excluded' or not (
            source.kind=='primary_candidate' or source.kind=='secondary' and getattr(adapter,'discovery_only',False)
        ):
            raise ValueError('Source is not eligible')
        for entry,body in documents:
            digest=hashlib.sha256(body.encode()).hexdigest()
            snapshot_id=db.scalar(insert(RawSnapshot).values(source_id=source.id,
                requested_url=entry['url'],final_url=entry['url'],fetched_at=datetime.fromisoformat(entry['observed_at']),
                http_status=entry['status'],content_type=entry.get('content_type') or ('text/plain' if entry['url'].endswith('/robots.txt') else 'text/html'),
                body=body,sha256=digest,response_metadata={'purpose':'source_policy_review'})
                .on_conflict_do_nothing(constraint='uq_snapshot_content').returning(RawSnapshot.id))
            if snapshot_id is None:
                snapshot_id=db.scalar(select(RawSnapshot.id).where(RawSnapshot.source_id==source.id,
                    RawSnapshot.final_url==entry['url'],RawSnapshot.sha256==digest))
            evidence[entry['url']]['snapshot_id']=str(snapshot_id)
        review=SourcePolicyReview(source_id=source.id,reviewer=reviewer,
                                  expires_at=None if permanent else datetime.now(timezone.utc)+timedelta(hours=24),
                                  allowed_urls=[adapter.url,*getattr(adapter,'additional_allowed_urls',[])],evidence=evidence,terms_note=note)
        db.add(review);db.flush()
        source.robots_status='allowed';source.terms_status='allowed'
        source.access_status='reviewed';source.enabled=True
        db.add(AuditEntry(entity_type='source',entity_id=source.id,action='policy_review',actor=reviewer,
                          details={'review_id':str(review.id),'allowed_urls':review.allowed_urls,'note':note}))
        return str(review.id)


def main():
    parser=argparse.ArgumentParser(description='Explicit local collection; no publication')
    parser.add_argument('command',choices=['collect','queue','review'])
    parser.add_argument('slug',choices=sorted(ADAPTERS))
    parser.add_argument('--evidence-dir')
    parser.add_argument('--reviewer')
    parser.add_argument('--note')
    parser.add_argument('--permanent',action='store_true',help='Operator approval until revoked; robots is still checked on every collection')
    args=parser.parse_args()
    if args.command=='collect':print(collect(args.slug).model_dump_json())
    elif args.command=='queue':
        from app.ingestion.tasks import collect_source
        print(collect_source.delay(args.slug).id)
    else:
        if not all([args.evidence_dir,args.reviewer,args.note]):parser.error('review needs evidence-dir, reviewer and note')
        print(approve_local_review(args.slug,args.evidence_dir,args.reviewer,args.note,permanent=args.permanent))


if __name__=='__main__':main()
