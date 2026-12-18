"""台账后端 · 人工确认的升级/失败恢复 CLI（无看门狗）。

用法：manual-upgrade.exe apply --root <deploy> --package <更新包.zip> --pid <旧后端PID>
      --port 10600 --yes
确认 --yes 后才停止指定旧进程、备份并换版。不能自动重启或自动发现进程。
失败时只在数据库字节未变化时恢复旧程序，不恢复/覆盖数据库。
"""
from __future__ import annotations
import argparse
import ctypes
from ctypes import wintypes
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
import urllib.error
import urllib.request
import zipfile

NAMES = ('TaizhangBackend.exe', 'admin/index.html')
FORMAT = 'taizhang-manual-update-1'


def sha_bytes(data):
    return hashlib.sha256(data).hexdigest()


def sha_file(path):
    h = hashlib.sha256()
    with path.open('rb') as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b''):
            h.update(block)
    return h.hexdigest()


def atomic_json(path, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + '.tmp-' + secrets.token_hex(4))
    tmp.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding='utf-8')
    os.replace(tmp, path)


def inspect_package(package, expected_version):
    with zipfile.ZipFile(package) as z:
        if z.testzip() is not None:
            raise ValueError('升级包损坏')
        names = z.namelist()
        if len(set(names)) != len(names):
            raise ValueError('升级包含重复条目')
        for name in names:
            if name not in set(NAMES) | {'release-manifest.json'}:
                raise ValueError('升级包含清单外文件：' + name)
        manifest = json.loads(z.read('release-manifest.json'))
        if manifest.get('format') != FORMAT:
            raise ValueError('不是人工升级包格式')
        if manifest.get('version') != expected_version:
            raise ValueError('包版本与预期不一致')
        files = manifest.get('files', {})
        if set(files) != set(NAMES):
            raise ValueError('更新清单不完整')
        for name in NAMES:
            data = z.read(name)
            meta = files[name]
            if len(data) != meta.get('size') or sha_bytes(data) != meta.get('sha256'):
                raise ValueError('文件校验不符：' + name)
    digest_file = package.with_name(package.name + '.sha256')
    if digest_file.is_file():
        expected = digest_file.read_text(encoding='ascii').split()[0].strip().lower()
        if sha_file(package) != expected:
            raise ValueError('更新包 SHA-256 不符')
    return manifest


def process_path(pid):
    k = ctypes.WinDLL('kernel32', use_last_error=True)
    k.OpenProcess.argtypes = [wintypes.DWORD, wintypes.BOOL, wintypes.DWORD]
    k.OpenProcess.restype = wintypes.HANDLE
    k.QueryFullProcessImageNameW.argtypes = [wintypes.HANDLE, wintypes.DWORD, wintypes.LPWSTR, ctypes.POINTER(wintypes.DWORD)]
    h = k.OpenProcess(0x1000, False, int(pid))
    if not h:
        return ''
    try:
        buf = ctypes.create_unicode_buffer(32768)
        size = wintypes.DWORD(len(buf))
        return buf.value if k.QueryFullProcessImageNameW(h, 0, buf, ctypes.byref(size)) else ''
    finally:
        k.CloseHandle(h)


def process_alive(pid):
    k = ctypes.WinDLL('kernel32', use_last_error=True)
    k.OpenProcess.argtypes = [wintypes.DWORD, wintypes.BOOL, wintypes.DWORD]
    k.OpenProcess.restype = wintypes.HANDLE
    k.GetExitCodeProcess.argtypes = [wintypes.HANDLE, ctypes.POINTER(wintypes.DWORD)]
    h = k.OpenProcess(0x1000, False, int(pid))
    if not h:
        return False
    try:
        code = wintypes.DWORD()
        return bool(k.GetExitCodeProcess(h, ctypes.byref(code)) and code.value == 259)
    finally:
        k.CloseHandle(h)


def process_ids_for_image(root):
    """列出此部署根目录的 TaizhangBackend.exe 进程（含 PyInstaller 引导父子进程）。"""
    target = os.path.normcase(os.path.abspath(str(root / 'TaizhangBackend.exe')))
    k = ctypes.WinDLL('kernel32', use_last_error=True)
    class Entry(ctypes.Structure):
        _fields_ = [('size', wintypes.DWORD), ('usage', wintypes.DWORD), ('pid', wintypes.DWORD),
                    ('heap', ctypes.c_void_p), ('module', wintypes.DWORD), ('threads', wintypes.DWORD),
                    ('parent', wintypes.DWORD), ('basepri', wintypes.LONG), ('flags', wintypes.DWORD),
                    ('exe', wintypes.WCHAR * 260)]
    k.CreateToolhelp32Snapshot.argtypes = [wintypes.DWORD, wintypes.DWORD]
    k.CreateToolhelp32Snapshot.restype = wintypes.HANDLE
    k.Process32FirstW.argtypes = [wintypes.HANDLE, ctypes.POINTER(Entry)]
    k.Process32NextW.argtypes = [wintypes.HANDLE, ctypes.POINTER(Entry)]
    snapshot = k.CreateToolhelp32Snapshot(2, 0)
    if snapshot == wintypes.HANDLE(-1).value:
        raise OSError('无法枚举部署进程')
    result = []
    try:
        item = Entry(); item.size = ctypes.sizeof(Entry)
        ok = k.Process32FirstW(snapshot, ctypes.byref(item))
        while ok:
            path = process_path(item.pid)
            if path and os.path.normcase(os.path.normpath(path)) == target:
                result.append(int(item.pid))
            ok = k.Process32NextW(snapshot, ctypes.byref(item))
    finally:
        k.CloseHandle(snapshot)
    return result


def stop_image_processes(root, timeout=10):
    expected = root / 'TaizhangBackend.exe'
    for pid in process_ids_for_image(root):
        if pid == os.getpid():
            continue
        try:
            stop_verified_pid(pid, expected)
        except Exception:
            if process_alive(pid):
                raise
    end = time.monotonic() + timeout
    while time.monotonic() < end:
        if not process_ids_for_image(root):
            return
        time.sleep(.15)
    raise TimeoutError('仍有此部署的后端进程未退出')


def stop_verified_pid(pid, expected):
    path = Path(process_path(pid))
    expected = expected.resolve()
    if not path.is_file() or path.resolve() != expected or int(pid) == os.getpid():
        raise ValueError('进程路径不匹配，拒绝终止')
    k = ctypes.WinDLL('kernel32', use_last_error=True)
    k.OpenProcess.argtypes = [wintypes.DWORD, wintypes.BOOL, wintypes.DWORD]
    k.OpenProcess.restype = wintypes.HANDLE
    k.TerminateProcess.argtypes = [wintypes.HANDLE, wintypes.UINT]
    h = k.OpenProcess(0x0001 | 0x100000, False, int(pid))
    if not h:
        raise OSError('无法打开目标进程')
    try:
        if not k.TerminateProcess(h, 1):
            raise OSError('终止旧进程失败')
        if k.WaitForSingleObject(h, 8000) not in (0, 0x80):
            raise TimeoutError('旧进程未退出')
    finally:
        k.CloseHandle(h)


def health(port, path='/api/health'):
    try:
        opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
        with opener.open(f'http://127.0.0.1:{port}{path}', timeout=2.5) as r:
            body = r.read()
            if r.status != 200:
                return None
            if path == '/api/health':
                data = json.loads(body)
                return data if isinstance(data, dict) else None
            return {'ok': True}
    except Exception:
        return None


def wait_health(port, version, root, timeout=45):
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if not process_ids_for_image(root):
            return None
        data = health(port)
        if data and data.get('ok') and data.get('service') == 'taizhang-backend' and data.get('version') == version:
            # 旧版正常服务没有 /api/health；目标必须有目标版本健康响应。
            pid = data.get('pid')
            return data if pid in process_ids_for_image(root) else None
        time.sleep(.25)
    return None


def wait_old_ready(port, root=None, timeout=35):
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if health(port, '/admin/') and (root is None or bool(process_ids_for_image(root))):
            return True
        time.sleep(.25)
    return False


def launch(root, port, guard=False):
    env = dict(os.environ)
    for key in list(env):
        if key.startswith('_PYI_') or key.startswith('TZ_LAUNCH_'):
            env.pop(key, None)
    tmp = root / 'data' / 'tmp'
    tmp.mkdir(parents=True, exist_ok=True)
    env['TEMP'] = str(tmp)
    env['TMP'] = str(tmp)
    env['PORT_API'] = str(port)
    env['TZ_FORCE_DEFAULT_PWD_CHANGE'] = '0'
    if guard:
        env['TZ_LEDGER_WRITE_GUARD'] = '1'
    flags = getattr(subprocess, 'CREATE_NEW_PROCESS_GROUP', 0)
    return subprocess.Popen([str(root / 'TaizhangBackend.exe')], cwd=str(root), env=env,
                            stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                            creationflags=flags)


def backup_sqlite(source, target):
    with sqlite3.connect(str(source), timeout=10) as src, sqlite3.connect(str(target), timeout=10) as dst:
        src.backup(dst)
        if dst.execute('pragma quick_check').fetchone()[0] != 'ok':
            raise ValueError('数据库备份一致性检查未通过')


def uploads_manifest(root):
    uploads = root / 'data' / 'uploads'
    result = {}
    if uploads.is_dir():
        for file in sorted(uploads.rglob('*')):
            if file.is_file():
                result[file.relative_to(uploads).as_posix()] = {'size': file.stat().st_size, 'sha256': sha_file(file)}
    return result


def apply(args):
    root = args.root.resolve(strict=True)
    if not (root / 'TaizhangBackend.exe').is_file():
        raise ValueError('部署目录缺少 TaizhangBackend.exe')
    package = args.package.resolve(strict=True)
    manifest = inspect_package(package, args.version)
    print('升级包内容校验通过：', args.version, flush=True)
    if not args.yes:
        print('当前只完成预检；未停止服务，未换版。增加 --yes 才执行。')
        return 2
    if not process_alive(args.pid):
        raise ValueError('指定旧后端进程不存在')
    if Path(process_path(args.pid)).resolve() != (root / 'TaizhangBackend.exe').resolve():
        raise ValueError('PID 不是此部署的后端，拒绝停止')
    if not wait_old_ready(args.port, None, 3):
        raise ValueError('该端口没有确认在线，不执行无人值守停服')
    txfile = root / 'data' / 'updates' / 'manual-transaction.json'
    if txfile.exists():
        raise ValueError('已有未结升级记录，请先人工检查状态，不重复执行')
    txid = time.strftime('%Y%m%d-%H%M%S') + '-' + secrets.token_hex(4)
    backup = root / 'data' / 'updates' / 'manual-backups' / txid
    backup.mkdir(parents=True, exist_ok=False)
    record = {'id': txid, 'state': 'preparing', 'target': args.version, 'port': args.port,
              'oldPid': args.pid, 'oldExeSha256': sha_file(root / 'TaizhangBackend.exe'),
              'package': str(package), 'backup': str(backup)}
    atomic_json(txfile, record)
    shutil.copy2(root / 'TaizhangBackend.exe', backup / 'old-TaizhangBackend.exe')
    if (root / 'admin' / 'index.html').is_file():
        shutil.copy2(root / 'admin' / 'index.html', backup / 'old-admin-index.html')
    # 停服后做 SQLite 一致性备份。记录原始文件字节，用于证明失败恢复没有覆盖任何新写入。
    stop_image_processes(root)
    record['state'] = 'backed_up'; atomic_json(txfile, record)
    dbfile = root / 'data' / 'app.db'
    dbsha_before = sha_file(dbfile) if dbfile.is_file() else None
    if dbfile.is_file():
        backup_sqlite(dbfile, backup / 'app.db')
        dbsha_before = sha_file(dbfile)
    atomic_json(backup / 'uploads.json', uploads_manifest(root))
    success = False
    newproc = None
    try:
        temp = root / ('TaizhangBackend.exe.new-' + txid)
        with zipfile.ZipFile(package) as z:
            data = z.read('TaizhangBackend.exe')
        temp.write_bytes(data)
        if sha_file(temp) != manifest['files']['TaizhangBackend.exe']['sha256']:
            raise ValueError('解包后的文件哈希不一致')
        os.replace(temp, root / 'TaizhangBackend.exe')
        record['state'] = 'starting'; atomic_json(txfile, record)
        newproc = launch(root, args.port, guard=True)
        info = wait_health(args.port, args.version, root)
        if not info:
            raise RuntimeError('新版未在时限内通过版本/健康检查')
        record.update(state='success', newPid=newproc.pid, backendVersion=info.get('version'),
                      completedAt=time.strftime('%Y-%m-%d %H:%M:%S'))
        atomic_json(txfile, record)
        success = True
        print('升级成功：', args.version, 'PID', newproc.pid, '备份', backup)
        return 0
    except Exception as exc:
        print('新版启动/握手未通过：', exc, flush=True)
        if newproc is not None:
            try:
                stop_image_processes(root)
            except Exception:
                pass
        current_sha = sha_file(dbfile) if dbfile.is_file() else None
        # 只有当业务数据库与停服备份逐字节一致时，才换回旧程序。其它情况保留现场供人工处理。
        safe = current_sha == dbsha_before
        if not safe:
            record.update(state='rollback_blocked', error=str(exc), reason='数据库在失败尝试期间有变化，不恢复旧程序也不覆盖数据库')
            atomic_json(txfile, record)
            print(record['reason']); return 3
        old = backup / 'old-TaizhangBackend.exe'
        if sha_file(old) != record['oldExeSha256']:
            record.update(state='rollback_failed', error=str(exc), reason='旧程序备份哈希不符')
            atomic_json(txfile, record); return 3
        temp = root / ('TaizhangBackend.exe.old-' + txid)
        shutil.copy2(old, temp); os.replace(temp, root / 'TaizhangBackend.exe')
        restored = launch(root, args.port, guard=False)
        if not wait_old_ready(args.port, root):
            record.update(state='rollback_failed', error=str(exc), reason='旧程序未能重新通过在线检查')
            atomic_json(txfile, record); print(record['reason']); return 3
        restored_pids = process_ids_for_image(root)
        record.update(state='rolled_back', error=str(exc), restoredPid=restored_pids[0] if restored_pids else restored.pid, completedAt=time.strftime('%Y-%m-%d %H:%M:%S'))
        atomic_json(txfile, record)
        print('新版未通过校验，已恢复旧程序；数据库未还原、未被覆盖。旧服务 PID', restored.pid)
        return 1
    finally:
        if newproc is not None and not success:
            pass


def main():
    parser = argparse.ArgumentParser(prog='manual-upgrade', description='人工确认的台账后端升级（无自动重启）')
    sub = parser.add_subparsers(dest='op', required=True)
    c = sub.add_parser('check'); c.add_argument('--package', required=True, type=Path); c.add_argument('--version', required=True)
    s = sub.add_parser('status'); s.add_argument('--root', required=True, type=Path)
    a = sub.add_parser('apply'); a.add_argument('--root', required=True, type=Path); a.add_argument('--package', required=True, type=Path)
    a.add_argument('--version', required=True); a.add_argument('--port', required=True, type=int); a.add_argument('--pid', required=True, type=int); a.add_argument('--yes', action='store_true')
    args = parser.parse_args()
    try:
        if args.op == 'check':
            m = inspect_package(args.package.resolve(strict=True), args.version); print('内容校验通过：', m['version'], '未停止服务，未修改文件。'); return 0
        if args.op == 'status':
            root = args.root.resolve(strict=True); tx = root / 'data' / 'updates' / 'manual-transaction.json'
            if tx.is_file():
                d = json.loads(tx.read_text(encoding='utf-8')); print(json.dumps({k: v for k, v in d.items() if k not in ('package',)}, ensure_ascii=False, indent=2))
            else:
                print('没有人工升级记录')
            return 0
        return apply(args)
    except Exception as exc:
        print('错误：', exc); return 4


if __name__ == '__main__':
    raise SystemExit(main())
