"""Package source only; exclude secrets, dependencies and local runtime data."""
from pathlib import Path
import tarfile


def main():
    root=Path(__file__).resolve().parents[1]
    output=root/'outputs'/'service-cloud.tar.gz';output.parent.mkdir(exist_ok=True)
    blocked={'node_modules','.next','.venv','__pycache__','.git'}
    with tarfile.open(output,'w:gz') as archive:
        for name in ['apps','deploy','docs','compose.yaml','compose.cloud.yaml','compose.cities.yaml','.env.example','README.md','AGENTS.md']:
            base=root/name
            for path in ([base] if base.is_file() else sorted(base.rglob('*'))):
                relative=path.relative_to(root)
                if path.is_symlink() or not path.is_file() or any(p in blocked for p in relative.parts):continue
                if any(p.startswith('.env') for p in relative.parts) and relative.as_posix()!='.env.example':continue
                if path.suffix=='.pyc':continue
                archive.add(path,arcname=relative.as_posix(),recursive=False)
    with tarfile.open(output,'r:gz') as archive:
        names=archive.getnames()
        assert 'compose.cloud.yaml' in names and 'deploy/Caddyfile' in names
        assert 'compose.cities.yaml' in names and 'deploy/Caddyfile.cities' in names
        assert not any(any(p.startswith('.env') for p in Path(n).parts) and n!='.env.example' for n in names)
    print('Created outputs/service-cloud.tar.gz; source only, secrets and database excluded.')


if __name__=='__main__':main()
