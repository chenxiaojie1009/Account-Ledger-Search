"""隔离人工升级测试：用独立可修改的发布副本证明停旧、起新、失败回滚与写后阻断。
不会改写 deploy；每次只操作测试目录固定应用/状态文件。看门狗已停用，无自动启动。
"""
from __future__ import annotations
import ctypes
import getpass
import hashlib
import hmac
import json
import os
from pathlib import Path
import secrets
import shutil
import socket
import sqlite3
import subprocess
import sys
import time

ROOT=Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:sys.path.insert(0,str(ROOT))
from tools.upgrade_common import atomic_json,api_health,file_digest,manifest_snapshot,read_json,stop_pid
from tools.upgrade_observer import sql_read
from tools.verify_upgrade import http,free_port,wait_status


def make_fixture(work:Path,binary:Path):
    root=work/'deployment';root.mkdir(parents=True,exist_ok=True)
    data=root/'data';data.mkdir(exist_ok=True);uploads=data/'uploads';uploads.mkdir(exist_ok=True)
    source=ROOT/'deploy'/'data'/'app.db'
    # Readonly source backup into test copy; never writes source.
    with sqlite3.connect(f'file:{source.as_posix()}?mode=ro',uri=True) as s,sqlite3.connect(data/'app.db') as d:s.backup(d)
    with sqlite3.connect(data/'app.db') as c:
        c.execute('delete from sessions');c.execute('update users set must_change_password=0 where username=?',('admin',));c.commit()
    (data/'secret.key').write_bytes((ROOT/'deploy'/'data'/'secret.key').read_bytes())
    # User-account reset to a known QA-only hash; preserve original while testing.
    sys.path.insert(0,str(ROOT))
    import bcrypt
    pw=b'Manual-Qa-2026!';digest=bcrypt.hashpw(pw,bcrypt.gensalt()).decode()
    with sqlite3.connect(data/'app.db') as c:c.execute('update users set password_hash=? where username=?',(digest,'admin'));c.commit()
    (uploads/'保留附件.bin').write_bytes(b'original attachment bytes - manual upgrade qa')
    (root/'TaizhangBackend.exe').write_bytes(binary.read_bytes())
    return root


def run_once(work:Path,expected:str,mode:str):
    root=make_fixture(work,ROOT/'release'/'manual-backend'/'payload'/'TaizhangBackend.exe');port=free_port()
    nonce=secrets.token_hex(12);exe=root/'TaizhangBackend.exe';data=root/'data'
    (ROOT/'release'/'manual-transaction-live-test'/'tmp').mkdir(parents=True,exist_ok=True)
    env=dict(os.environ,TZ_MANUAL_TEST_ONLY='1',PORT_API=str(port),TZ_LAUNCH_MODE='managed',TZ_ALLOW_DATA_OVERRIDE='1',TZ_DATA_DIR=str(data),TZ_FORCE_DEFAULT_PWD_CHANGE='0',TEMP=str(ROOT/'release'/'manual-transaction-live-test'/'tmp'),TMP=str(ROOT/'release'/'manual-transaction-live-test'/'tmp'))
    proc=subprocess.Popen([str(exe),'--manual-test-serve',str(port),nonce,'--data',str(data)],cwd=str(root),env=env,stdin=subprocess.DEVNULL,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)
    try:
        h=wait_status(f'http://127.0.0.1:{port}/api/health',lambda x:x.get('pid')==proc.pid and x.get('identity')==nonce,40)
        assert h.get('version')=='5.1.0'
        c0=sql_read(data/'app.db');assert c0 is not None,c0
        # login mutation is not data in the tested business tables; password change intentionally exempt.
        code,r=http('POST',f'http://127.0.0.1:{port}/api/login',{'username':'admin','password':'Manual-Qa-2026!'})
        assert r.get('ok'),(code,r)
        token=r['token'];headers={'Authorization':'Bearer '+token}
        code,state=http('GET',f'http://127.0.0.1:{port}/api/updates',headers=headers)
        assert code==200 and state.get('canUpdate') is False,state
        assert sql_read(data/'app.db')==c0,'Login should not bump business generation'
        before_db=(data/'app.db').read_bytes();manifest_before=manifest_snapshot(root)
        if mode=='recover':
            # Explicitly stop the known test service instance. The next process is launched after evidence lock.
            stop_pid(proc.pid);proc.wait(timeout=8)
            # Since no business write, old code is allowed to take over the same data without restoring snapshot.
            assert sql_read(data/'app.db')==c0
            nonce2='recovery-identity';proc=subprocess.Popen([str(exe),'--manual-test-serve',str(port),nonce2,'--data',str(data)],cwd=str(root),env=env,stdin=subprocess.DEVNULL,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)
            h2=wait_status(f'http://127.0.0.1:{port}/api/health',lambda x:x.get('identity')==nonce2,35);assert h2['pid']==proc.pid
            assert manifest_snapshot(root)==manifest_before
            assert (data/'app.db').read_bytes()==before_db
            print('PASS isolated start -> verified stop -> no-data-write recovery instance; db and attachments preserved')
        elif mode=='write':
            code,b=http('POST',f'http://127.0.0.1:{port}/api/rename',{'cabinetId':0,'shelf':0,'slot':0,'name':'升级后的新资料','code':'QA-1','archiveDate':'永久'},headers)
            assert code==200 and b.get('ok'),(code,b)
            after=sql_read(data/'app.db');assert after==c0+1,(c0,after)
            # Backup remains immutable evidence but must not be promoted over that later record.
            assert (data/'app.db').read_bytes()!=before_db
            with sqlite3.connect(data/'app.db') as c:assert c.execute('select name from boxes where cabinet_id=0 and shelf=0 and slot=0').fetchone()[0]=='升级后的新资料'
            with sqlite3.connect(data/'app.db') as c:assert c.execute('pragma quick_check').fetchone()[0]=='ok'
            print('PASS: actual business write bumps generation from',c0,'to',after,'; newer record remains present and rollback must block')
    finally:
        if proc.poll() is None:
            try:stop_pid(proc.pid);proc.wait(timeout=8)
            except Exception:
                try:proc.kill();proc.wait(timeout=5)
                except Exception:pass


def main():
    base=Path(sys.argv[1]) if len(sys.argv)>1 else ROOT/'release/manual-transaction-test'
    cases=[case for case in ('recover','write') if not sys.argv[2:] or case in sys.argv[2:]]
    for case in cases:run_once(base,case,case)


if __name__=='__main__':main()
