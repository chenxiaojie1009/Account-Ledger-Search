"""Test CLI 的 archive check only，在独立 runtime 目录生成和处理夹具，不进入生产。"""
from pathlib import Path
import hashlib,json,subprocess,sys,zipfile
root=Path('release/manual-runtime-draft').resolve()
b=Path('release/manual-backend/payload/TaizhangBackend.exe').read_bytes()
html=b'<!doctype html><title>fixture</title>'
m={'format':'taizhang-manual-update-1','version':'5.2.0','files':{'TaizhangBackend.exe':{'size':len(b),'sha256':hashlib.sha256(b).hexdigest()},'admin/index.html':{'size':len(html),'sha256':hashlib.sha256(html).hexdigest()}}}
p=root/'preview-upgrade.zip'
with zipfile.ZipFile(p,'w',zipfile.ZIP_STORED) as z:
    z.writestr('release-manifest.json',json.dumps(m));z.writestr('admin/index.html',html);z.writestr('TaizhangBackend.exe',b)
cmd=[str(root/'python.exe'),'-I',str(root/'update_manual.py'),'--workdir',str(root),'check',str(p),'5.2.0']
r=subprocess.run(cmd,capture_output=True,timeout=15)
print('check only exit',r.returncode,ascii(r.stdout),ascii(r.stderr[:400]))
assert r.returncode==0
print('runtime independent python is',root/'python.exe')
