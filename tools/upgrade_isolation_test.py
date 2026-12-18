"""隔离验收：启动编译后的真实后端版本并检查受管升级控件、状态持久化与失败安全。"""
from __future__ import annotations
import hashlib
from hmac import compare_digest
import json
import os
from pathlib import Path
import secrets
import shutil
import socket
import subprocess
import sys
import threading
import time
import urllib.request

ROOT=Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:sys.path.insert(0,str(ROOT))

from tools.upgrade_common import atomic_json,api_health,file_digest,hold_directories,read_json,stop_pid,verified_package,manifest_snapshot
from tools.verify_upgrade import free_port,http,wait_status
from tools.watchdog_guard import WatchLock


def start_real(source:Path, root:Path, port:int, mode:str, nonce:str, data_root:Path):
    env=dict(os.environ)
    env.pop('_PYI_ARCHIVE_FILE',None)
    env.pop('_PYI_APPLICATION_HOME_DIR',None)
    env.pop('_PYI_PARENT_PROCESS_LEVEL',None)
    env.pop('_PYI_SPLASH_IPC',None)
    env['TEMP']=str(root/'tmp');env['TMP']=str(root/'tmp');(root/'tmp').mkdir(exist_ok=True)
    env['TZ_LAUNCH_DATA_DIR']=str(data_root)
    env['PORT_API']=str(port)
    if mode=='managed':
        env['TZ_LAUNCH_MODE']='managed'
        env['TZ_LAUNCH_DATA_DIR']=str(data_root)
        env['TZ_LAUNCH_NONCE']=nonce
        env['TZ_UPDATE_CONTROL_PORT']=str(free_port())
        env['TZ_UPDATE_CONTROL_KEY']=secrets.token_bytes(32).hex()
    env['TZ_FORCE_DEFAULT_PWD_CHANGE']='0'
    log=(root/'api-test.log').open('w',encoding='utf-8')
    return subprocess.Popen([str(source)],cwd=str(root),env=env,stdin=subprocess.DEVNULL,stdout=log,stderr=log)


def run_source_test(work:Path, binary:Path):
    """临时从源码启动应用验证 API，不写入工作区数据库。二进制仅版本自检。"""
    source_root=ROOT/'release'/'browser-test'/'fixture-'/secrets.token_hex(4)
    source_root=Path(str(source_root)) if source_root.is_absolute() else Path(str(source_root)).resolve()
    data=source_root/'data';data.mkdir(parents=True,exist_ok=True)
    stub=ROOT/'release'/'browser-test'/'fixture-entry'/secrets.token_hex(3)/'backend'
    stub.mkdir(parents=True,exist_ok=True)
    for name in ('app.py','config.py','database.py','security.py','models.py','services.py','deps.py','schemas.py','upgrade_api.py','updater_client.py','audit.py','office_text.py','__init__.py','routers'):
        origin=ROOT/'backend'/name
        dest=stub/name
        if origin.is_dir(): shutil.copytree(origin,dest,dirs_exist_ok=True)
        else: shutil.copy2(origin,dest)
    port=free_port();env=dict(os.environ,PYTHONPATH=str(stub.parent),TZ_ALLOW_DATA_OVERRIDE='1',TZ_DATA_DIR=str(data),TZ_LAUNCH_MODE='managed',TZ_LAUNCH_DATA_DIR=str(data),TZ_LAUNCH_NONCE='isolated-api',PORT_API=str(port),TZ_FORCE_DEFAULT_PWD_CHANGE='0')
    process=subprocess.Popen([sys.executable,'-B','-m','uvicorn','backend.app:create_app','--factory','--host','127.0.0.1','--port',str(port)],cwd=str(ROOT),env=env,stdin=subprocess.DEVNULL,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)
    try:
        health=wait_status(f'http://127.0.0.1:{port}/api/health',lambda x:x.get('version')=='5.1.0',35)
        code,data=http('POST',f'http://127.0.0.1:{port}/api/login',{'username':'admin','password':'123456'})
        assert code==200 and data.get('ok') and data.get('token'),data
        change_code,change=http('POST',f'http://127.0.0.1:{port}/api/change-password',{'oldPassword':'123456','newPassword':'QaPassword2026!'},{'Authorization':'Bearer '+data['token']})
        assert change_code==200 and change.get('ok'),(change_code,change)
        code,data=http('POST',f'http://127.0.0.1:{port}/api/login',{'username':'admin','password':'QaPassword2026!'})
        login_headers={'Authorization':'Bearer '+data['token']}
        return_code,body=http('GET',f'http://127.0.0.1:{port}/api/updates',headers=login_headers)
        assert return_code==200 and body.get('canUpdate') is False and body.get('local') is True,body
        assert body.get('version')=='5.1.0',body
        print('PASS: real API health and authenticated update gating',body)
    finally:
        stop_pid(process.pid);process.wait(timeout=5)


def verify_and_lock(work:Path,binary:Path):
    old=work/'old'/'TaizhangBackend.exe';old.parent.mkdir(parents=True,exist_ok=True)
    old.write_bytes((ROOT/'deploy'/'TaizhangBackend.exe').read_bytes())
    new=work/'new'/'TaizhangBackend.exe';new.parent.mkdir(parents=True,exist_ok=True)
    new.write_bytes(binary.read_bytes())
    root=work/'deployment';data=root/'data';data.mkdir(parents=True,exist_ok=True)
    # Copy live user's data only into a separate test directory. These instances never write that copy's original.
    import sqlite3
    copied=sqlite3.connect(f'file:{(ROOT/"deploy/data/app.db").as_posix()}?mode=ro',uri=True)
    if (data/'app.db').exists():(data/'app.db').unlink()
    dest=sqlite3.connect(data/'app.db');copied.backup(dest);copied.close()
    # Test fixture has no access to production plaintext passwords or current sessions.
    dest.execute('DELETE FROM sessions')
    hashed_test=os.environ['TZ_QA_PASSWORD_HASH']
    assert len(hashed_test)==60 and hashed_test.startswith('$2b$'), 'missing isolated fixture password hash'
    dest.execute('UPDATE users SET password_hash=?,must_change_password=0 WHERE username=?',(hashed_test,'admin'))
    dest.commit()
    import bcrypt
    checked=dest.execute('SELECT password_hash FROM users WHERE username=?',('admin',)).fetchone()[0]
    assert bcrypt.checkpw(b'QaPassword2026!',checked.encode()), 'test-only password hash did not match expected fixture'
    dest.close()
    (data/'secret.key').write_bytes((ROOT/'deploy'/'data'/'secret.key').read_bytes())
    (root/'monitor.ps1').write_bytes((ROOT/'deploy'/'监控后端.ps1').read_bytes())
    port=free_port();nonce=secrets.token_hex(16)
    watcher=start_real(new,root,port,'managed',nonce,data)
    try:
        h=wait_status(f'http://127.0.0.1:{port}/api/health',lambda x:x.get('version')=='5.1.0' and x.get('managed') and x.get('identity')==nonce,40)
        assert h.get('managed') and h.get('identity')==nonce,h
        code,body=http('POST',f'http://127.0.0.1:{port}/api/login',{'username':'admin','password':'QaPassword2026!'})
        assert code==200 and body.get('ok') and body.get('token'),(code,body)
        token=body['token'];hdr={'Authorization':'Bearer '+token}
        code,body=http('GET',f'http://127.0.0.1:{port}/api/updates',headers=hdr)
        assert code==200 and body.get('canUpdate') is False,body
        code,body=http('POST',f'http://127.0.0.1:{port}/api/updates/upload?version=5.1.0&sha256='+'0'*64,data=b'{}',headers=hdr)
        assert code==403 and body.get('ok') is False,body
        manifest_before=manifest_snapshot(root)
        atomic_json(data/'updates'/'state.json',{'version':'5.1.0','managed':True,'token':nonce,'mode':'test'})
        env=dict(os.environ,TZ_WATCHDOG_TEST_ONLY='1')
        name='Local\\TaizhangUpgradeTransaction-'+hashlib.sha256(str(root.resolve()).lower().encode()).hexdigest()[:24].upper()
        with WatchLock(name):
            log=root/'monitor.ps1'
            result=subprocess.run(['powershell.exe','-NoProfile','-ExecutionPolicy','Bypass','-File',str(log)],env=env,capture_output=True,timeout=12)
            assert result.returncode==0,result.stderr.decode('utf-8','replace')[:500]
            text=(root/'监控日志.txt').read_text(encoding='utf-8-sig')
            assert '升级正在进行，跳过重启' in text,text
        stop_pid(h['pid']);watcher.wait(timeout=8)
        assert not api_health(port,''), '旧进程不应在仿真停服后仍接受请求'
        # New process may run once the old was verified stopped and exclusive lock released.
        with WatchLock(name) as locked:
            nonce2=secrets.token_hex(16)
            watcher2=start_real(new,root,port,'managed',nonce2,data)
            try:
                h2=wait_status(f'http://127.0.0.1:{port}/api/health',lambda x:x.get('version')=='5.1.0' and x.get('managed') and x.get('identity')==nonce2,35)
                assert h2['pid']!=h['pid'] and h2['identity']==nonce2
                assert manifest_snapshot(root)==manifest_before,'替换程序不得改动附件'
                print('PASS: real packaged process replaced in isolated directory; token and attachment checks')
            finally:
                if watcher2.poll() is None:stop_pid(h2['pid']);watcher2.wait(timeout=8)
    finally:
        try:
            if watcher.poll() is None:watcher.kill();watcher.wait(timeout=6)
        except Exception:
            if watcher.poll() is None:watcher.kill();watcher.wait(timeout=6)


if __name__=='__main__':
    base=Path(sys.argv[1]).resolve();base.mkdir(exist_ok=True,parents=True)
    binary=ROOT/'release'/'release-ready'/'payload'/'TaizhangBackend.exe'
    assert binary.is_file();run_source_test(base,binary);verify_and_lock(base,binary)
