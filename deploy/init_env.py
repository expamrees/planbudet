"""Create a fresh cloud .env; never overwrite existing secrets or print them."""
import argparse
from pathlib import Path
import re
import secrets
import os


def main():
    parser=argparse.ArgumentParser()
    parser.add_argument('--domain',required=True)
    args=parser.parse_args()
    domain=args.domain.strip().encode('idna').decode('ascii').lower()
    if not re.fullmatch(r'[a-z0-9](?:[a-z0-9-]*[a-z0-9])?(?:\.[a-z0-9](?:[a-z0-9-]*[a-z0-9])?)+',domain):
        parser.error('Use a domain name without scheme, port or path')
    root=Path(__file__).resolve().parents[1]
    target=root/'.env'
    password=secrets.token_hex(32)
    values={'POSTGRES_USER':'culture','POSTGRES_DB':'culture','POSTGRES_PASSWORD':password,
            'DATABASE_URL':f'postgresql+psycopg://culture:{password}@postgres:5432/culture',
            'REDIS_URL':'redis://redis:6379/0','EDITOR_ACCESS_TOKEN':secrets.token_hex(32),
            'PUBLISHER_ACCESS_TOKEN':secrets.token_hex(32),'SITE_DOMAIN':domain,'OPENAI_ENABLED':'false'}
    lines=[]
    for line in (root/'.env.example').read_text(encoding='utf-8-sig').splitlines():
        key=line.split('=',1)[0]
        lines.append(key+'='+values.pop(key) if key in values else line)
    lines.extend(key+'='+value for key,value in values.items())
    fd=os.open(target,os.O_WRONLY|os.O_CREAT|os.O_EXCL,0o600)
    with os.fdopen(fd,'w',encoding='utf-8',newline='\n') as stream:stream.write('\n'.join(lines)+'\n')
    print('Created .env with new secrets. Keep it private; existing files are never overwritten.')


if __name__=='__main__':main()
