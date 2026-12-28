"""Read-only login/session smoke check; never print credentials."""
from pathlib import Path
import httpx

def main():
    path=Path(__file__).resolve().parent.parent/'.env'
    values=dict(line.split('=',1) for line in path.read_text(encoding='utf-8-sig').splitlines() if '=' in line and not line.startswith('#'))
    token=values.get('EDITOR_ACCESS_TOKEN','').strip().strip('"\'')
    if not token:raise SystemExit('Editor access is not configured')
    base='http://127.0.0.1:3000'
    with httpx.Client(base_url=base,timeout=20,trust_env=False) as client:
        assert client.get('/editor').status_code==200
        assert client.get('/api/editor/candidates').status_code==401
        response=client.post('/api/editor/login',headers={'Origin':base},json={'token':token})
        assert response.status_code==200, 'Login failed'
        assert token not in response.text
        cookie=response.headers.get('set-cookie','').lower()
        assert 'httponly' in cookie and 'samesite=strict' in cookie and 'path=/api/editor' in cookie
        assert client.get('/api/editor/me').json()['role']=='editor'
        candidates=client.get('/api/editor/candidates')
        assert candidates.status_code==200 and isinstance(candidates.json(),list)
        pipeline=client.get('/api/editor/pipeline')
        assert pipeline.status_code==200 and 'counts' in pipeline.json()
        for origin in [None,'https://other.example','not-a-valid-origin']:
            response=client.post('/api/editor/logout',headers={'Origin':origin} if origin else {},json={})
            assert response.status_code==403
        assert client.get('/api/editor/me').status_code==200
        assert client.post('/api/editor/logout',headers={'Origin':base},json={}).status_code==200
        assert client.get('/api/editor/me').status_code==401
    print('Editor HTTP: PASS (login, HttpOnly cookie, protected reads, CSRF, logout); no candidate changes')

if __name__=='__main__':main()
