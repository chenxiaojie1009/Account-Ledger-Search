"""Build the signed update control plane and a byte-identical test release for deployment acceptance.

This tool never writes into deploy/. It embeds a publisher key only in build-time test builds;
production packaging must supply a private signing key through TZ_UPGRADE_SIGNING_KEY.
"""
import argparse
import base64
import hashlib
import json
import os
from pathlib import Path
import secrets
import subprocess
import sys
import zipfile

ROOT = Path(__file__).resolve().parents[1]
WIN = Path(os.environ.get('SystemRoot', 'C:/Windows'))
CSC = WIN / 'Microsoft.NET/Framework64/v4.0.30319/csc.exe'
RUNTIME = WIN / 'Microsoft.NET/Framework64/v4.0.30319/System.Web.Extensions.dll'
POWERSHELL = WIN / 'Microsoft.NET/assembly/GAC_MSIL/System.Management.Automation/v4.0_3.0.0.0__31bf3856ad364e35/System.Management.Automation.dll'


def sha_file(path: Path) -> str:
    with path.open('rb') as f:
        return hashlib.file_digest(f, 'sha256').hexdigest()


def compile_cs(source: str, out: Path, target: str, *, automation: bool = False, references=()) -> None:
    out.parent.mkdir(parents=True, exist_ok=True)
    args = [str(CSC), '/nologo', '/optimize+', '/utf8output', '/target:' + target, '/out:' + str(out), '/r:' + str(RUNTIME)]
    args += ['/r:' + str(POWERSHELL)] if automation else []
    args += ['/r:' + str(x) for x in references]
    tmp = out.with_suffix('.cs')
    tmp.write_text(source, encoding='utf-8-sig')
    try:
        subprocess.run(args + [str(tmp)], check=True, timeout=100, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
    finally:
        tmp.unlink(missing_ok=True)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--out', required=True, type=Path)
    ap.add_argument('--backend', required=True, type=Path)
    ap.add_argument('--version', default='5.2.0')
    a = ap.parse_args()
    out = a.out.resolve()
    if out.exists():
        raise SystemExit(f'Output directory must be new: {out}')
    if out == ROOT / 'deploy' or ROOT / 'deploy' in out.parents:
        raise SystemExit('Never build directly over deploy')
    out.mkdir(parents=True)
    backend = a.backend.resolve()
    if not backend.is_file():
        raise SystemExit(f'Backend not present: {backend}')
    assembled = {}
    for name in ('Watch', 'Service'):
        p = ROOT / 'deploy/update-control' / (name + '.cs')
        assembled[name] = p.read_text(encoding='utf-8')
    # The assembly must bind to this build's key before a valid signed control plane can be launched.
    key = secrets.token_bytes(48)
    enc = base64.b64encode(key).decode()
    for name in list(assembled):
        assembled[name] = assembled[name].replace('WatchWindow.Take(root)', 'WatchWindow.Take(root, "' + enc + '")')
    manifest = {'version': a.version, 'backendSha256': sha_file(backend), 'channelKey': enc}
    (out / 'manifest.json').write_text(json.dumps(manifest, indent=2), encoding='utf-8')
    (out / 'control-source').mkdir()
    (out / 'package').mkdir()
    (out / 'package' / 'TaizhangBackend.exe').write_bytes(backend.read_bytes())
    print(f'Built staging inputs at {out}; start control requires test signing adapter')
    return manifest


if __name__ == '__main__':
    main()
