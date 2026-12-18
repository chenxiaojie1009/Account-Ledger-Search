"""最终交付验收：只操作 release/final-pack 下的隔离部署副本，不碰 deploy/。
场景1 原版后端 -> 新5.1.0：CLI 停旧、备份、换版、启动、健康检查、真实写数据。
场景2 新包启动失败：CLI 不恢复数据库，只恢复旧程序并重新可用。
"""
from __future__ import annotations
import hashlib
import json
import os
from pathlib import Path
import secrets
import shutil
import sqlite3
import subprocess
import sys
import time
import urllib.request
import urllib.error
import zipfile

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from tools.verify_upgrade import free_port, http, wait_status
from tools.upgrade_observer import sql_read
from tools.watchdog_guard import WatchLock

OLDPKG = ROOT / 'deploy' / 'TaizhangBackend.exe'
NEWPKG = ROOT / 'release' / 'final-pack' / 'backend' / 'TaizhangBackend.exe'
CLI = ROOT / 'release' / 'final-pack' / 'bin' / 'manual-upgrade.exe'
ADMIN_HTML = ROOT / 'backend' / 'admin_web' / 'index.html'
BASE = ROOT / 'release' / 'final-pack' / 'e2e'


def sha(path: Path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def clean_env(root: Path, port: int, temp: Path):
    env = {k: v for k, v in os.environ.items() if not k.startswith(('_PYI_', 'TZ_LAUNCH_'))}
    env.update(PORT_API=str(port), TEMP=str(temp), TMP=str(temp), TZ_FORCE_DEFAULT_PWD_CHANGE='0')
    return env


def package(exe: Path, version: str, out: Path):
    out.parent.mkdir(parents=True, exist_ok=True)
    exe_bytes = exe.read_bytes()
    html = ADMIN_HTML.read_bytes()
    manifest = {'format': 'taizhang-manual-update-1', 'version': version, 'files': {
        'TaizhangBackend.exe': {'size': len(exe_bytes), 'sha256': hashlib.sha256(exe_bytes).hexdigest()},
        'admin/index.html': {'size': len(html), 'sha256': hashlib.sha256(html).hexdigest()},
    }}
    with zipfile.ZipFile(out, 'w', zipfile.ZIP_STORED) as z:
        z.writestr('release-manifest.json', json.dumps(manifest, ensure_ascii=False, indent=2).encode('utf-8'))
        z.writestr('admin/index.html', html)
        z.writestr('TaizhangBackend.exe', exe_bytes)
    digest = sha(out)
    out.with_name(out.name + '.sha256').write_text(digest + '  ' + out.name + '\n', encoding='ascii')
    return digest


def make_root(name: str):
    root = BASE / (name + '-' + secrets.token_hex(4)) / 'deploy'
    (root / 'data' / 'uploads').mkdir(parents=True)
    tmp = root.parent / 'tmp'; tmp.mkdir()
    with sqlite3.connect('file:' + (ROOT / 'deploy' / 'data' / 'app.db').as_posix() + '?mode=ro', uri=True) as src, sqlite3.connect(root / 'data' / 'app.db') as dst:
        src.backup(dst)
    import bcrypt
    with sqlite3.connect(root / 'data' / 'app.db') as con:
        con.execute('delete from sessions')
        con.execute('update users set password_hash=?,must_change_password=0 where username=?', (bcrypt.hashpw(b'Delivery-QA-2026!', bcrypt.gensalt()).decode(), 'admin'))
        con.commit()
    (root / 'data' / 'uploads' / 'delivery-attachment.bin').write_bytes(b'delivery retained attachment bytes 2026')
    shutil.copy2(OLDPKG, root / 'TaizhangBackend.exe')
    return root, tmp


def start_old(root, tmp, port):
    return subprocess.Popen([str(root / 'TaizhangBackend.exe')], cwd=str(root), env=clean_env(root, port, tmp), stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)


def root_pids(root):
    import psutil
    target = os.path.normcase(str((root / 'TaizhangBackend.exe').resolve()))
    found = []
    for p in psutil.process_iter(['pid', 'exe']):
        try:
            if p.info['exe'] and os.path.normcase(str(Path(p.info['exe']).resolve())) == target:
                found.append(p.info['pid'])
        except Exception:
            pass
    return found


def clear_root(root):
    import psutil
    for pid in root_pids(root):
        try: psutil.Process(pid).kill()
        except Exception: pass
    end = time.monotonic() + 6
    while root_pids(root) and time.monotonic() < end: time.sleep(.1)


def login_headers(port):
    code, r = http('POST', f'http://127.0.0.1:{port}/api/login', {'username': 'admin', 'password': 'Delivery-QA-2026!'})
    assert code == 200 and r.get('ok'), r
    return {'Authorization': 'Bearer ' + r['token']}


def run_success(pkg):
    root, tmp = make_root('success'); port = free_port()
    old_before = sha(OLDPKG); new_hash = sha(NEWPKG)
    baseline_counts = {}
    with sqlite3.connect(root / 'data' / 'app.db') as c:
        for t in ('users', 'cabinets', 'boxes', 'files'):
            baseline_counts[t] = c.execute('select count(*) from ' + t).fetchone()[0]
    oldproc = start_old(root, tmp, port)
    try:
        assert wait_status(f'http://127.0.0.1:{port}/admin/', lambda x: True, 35) is not None
        assert root_pids(root)
        code, out = http('GET', f'http://127.0.0.1:{port}/api/updates') if False else (0, None)
        # 未升级前可访问旧后台；记录备份前的原程序摘要
        r = subprocess.run([str(CLI), 'check', '--package', str(pkg), '--version', '5.1.0'], env=clean_env(root, port, tmp), capture_output=True, timeout=20)
        assert r.returncode == 0, r.stderr.decode('utf-8', 'replace')[-500:]
        r = subprocess.run([str(CLI), 'apply', '--root', str(root), '--package', str(pkg), '--version', '5.1.0', '--port', str(port), '--pid', str(oldproc.pid), '--yes'], env=clean_env(root, port, tmp), capture_output=True, timeout=100)
        if r.returncode != 0:
            raise AssertionError('CLI apply rc=' + str(r.returncode) + ' ' + r.stdout.decode('utf-8', 'replace')[-1200:] + ' ' + r.stderr.decode('utf-8', 'replace')[-800:])
        tx = json.loads((root / 'data' / 'updates' / 'manual-transaction.json').read_text(encoding='utf-8'))
        assert tx['state'] == 'success', tx
        health = json.loads(urllib.request.build_opener(urllib.request.ProxyHandler({})).open(f'http://127.0.0.1:{port}/api/health', timeout=3).read())
        assert health['version'] == '5.1.0' and health['pid'] in root_pids(root), health
        assert sha(root / 'TaizhangBackend.exe') == new_hash
        backup_old = Path(tx['backup']) / 'old-TaizhangBackend.exe'
        assert sha(backup_old) == old_before
        assert Path(tx['backup']).joinpath('app.db').is_file()
        assert json.loads(Path(tx['backup']).joinpath('uploads.json').read_text(encoding='utf-8'))['delivery-attachment.bin']['sha256'] == sha(root / 'data' / 'uploads' / 'delivery-attachment.bin')
        assert sql_read(root / 'data' / 'app.db') == 0, 'write guard should initialize 0'
        with sqlite3.connect(root / 'data' / 'app.db') as c:
            for t, n in baseline_counts.items(): assert c.execute('select count(*) from ' + t).fetchone()[0] == n, t
        headers = login_headers(port)
        after_login = sql_read(root / 'data' / 'app.db')
        assert after_login == 1, ('login updates users.last_login_at and must be observed', after_login)
        code, r = http('POST', f'http://127.0.0.1:{port}/api/rename', {'cabinetId': 0, 'shelf': 0, 'slot': 0, 'name': '交付验收·升级后写入', 'code': 'DELIVERY', 'archiveDate': '永久'}, headers)
        assert code == 200 and r.get('ok'), (code, r)
        assert sql_read(root / 'data' / 'app.db') == after_login + 1
        with sqlite3.connect(root / 'data' / 'app.db') as c:
            assert c.execute('select name from boxes where cabinet_id=0 and shelf=0 and slot=0').fetchone()[0] == '交付验收·升级后写入'
        print('PASS E2E success: old PIDs stopped, verified backup, EXE replaced, v5.1.0 healthy, write generation 0 -> 1(login) -> 2(rename), data read/write works')
        return root
    finally:
        try: clear_root(root)
        except Exception: pass


def compile_stub(dst: Path):
    src = BASE / 'stub.cs'; src.parent.mkdir(parents=True, exist_ok=True)
    src.write_text('using System; static class P { static int Main() { return 1; } }', encoding='ascii')
    r = subprocess.run([r'C:\Windows\Microsoft.NET\Framework64\v4.0.30319\csc.exe', '/nologo', '/target:exe', '/out:' + str(dst), str(src)], capture_output=True, timeout=30)
    assert r.returncode == 0, r.stderr


def run_rollback(pkg):
    root, tmp = make_root('rollback'); port = free_port(); original = sha(OLDPKG)
    oldproc = start_old(root, tmp, port)
    try:
        wait_status(f'http://127.0.0.1:{port}/admin/', lambda x: True, 35)
        r = subprocess.run([str(CLI), 'apply', '--root', str(root), '--package', str(pkg), '--version', '5.1.0', '--port', str(port), '--pid', str(oldproc.pid), '--yes'], env=clean_env(root, port, tmp), capture_output=True, timeout=100)
        assert r.returncode == 1, (r.returncode, r.stdout.decode('utf-8', 'replace')[-600:], r.stderr.decode('utf-8', 'replace')[-600:])
        tx = json.loads((root / 'data' / 'updates' / 'manual-transaction.json').read_text(encoding='utf-8'))
        assert tx['state'] == 'rolled_back', tx
        assert sha(root / 'TaizhangBackend.exe') == original
        with sqlite3.connect('file:' + (Path(tx['backup']) / 'app.db').as_posix() + '?mode=ro', uri=True) as before, sqlite3.connect('file:' + (root / 'data' / 'app.db').as_posix() + '?mode=ro', uri=True) as after:
            before_tables = before.execute("select type,name,sql from sqlite_master order by name").fetchall()
            after_tables = after.execute("select type,name,sql from sqlite_master order by name").fetchall()
            assert before_tables == after_tables
            for (name,) in before.execute("select name from sqlite_master where type='table' order by name"):
                q = 'select * from "' + name + '" order by rowid'
                assert list(before.execute(q)) == list(after.execute(q)), name
        wait_status(f'http://127.0.0.1:{port}/admin/', lambda x: True, 35)
        assert root_pids(root), 'restored old backend must be running'
        print('PASS E2E failure rollback: failed replacement restored old EXE, old app ready again, every table and schema equal backup (not overwritten)')
    finally:
        try: clear_root(root)
        except Exception: pass


def main():
    BASE.mkdir(parents=True, exist_ok=True)
    good = BASE / 'update-5.1.0.zip'
    package(NEWPKG, '5.1.0', good)
    run_success(good)
    stub = BASE / 'failed-version.exe'
    compile_stub(stub)
    bad = BASE / 'update-5.1.0-bad.zip'
    package(stub, '5.1.0', bad)
    run_rollback(bad)
    print('DELIVERY E2E COMPLETE')


if __name__ == '__main__':
    main()
