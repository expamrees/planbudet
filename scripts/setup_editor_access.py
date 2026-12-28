"""Generate local access keys in .env only; never print their values."""
from pathlib import Path
import secrets

def main():
    path=Path(__file__).resolve().parent.parent/'.env'
    if not path.is_file():raise SystemExit('Create .env from .env.example first')
    lines=path.read_text(encoding='utf-8-sig').splitlines()
    changed=False
    for key in ('EDITOR_ACCESS_TOKEN','PUBLISHER_ACCESS_TOKEN'):
        indexes=[i for i,line in enumerate(lines) if line.startswith(key+'=')]
        if len(indexes)>1:raise SystemExit('Duplicate key definition; resolve manually: '+key)
        if indexes and lines[indexes[0]].split('=',1)[1].strip():continue
        value=key+'='+secrets.token_urlsafe(32)
        if indexes:lines[indexes[0]]=value
        else:lines.append(value)
        changed=True
    if changed:path.write_text('\n'.join(lines)+'\n',encoding='utf-8')
    print('Local editor access configured in .env; values were not printed. Restart backend to apply.')

if __name__=='__main__':main()
