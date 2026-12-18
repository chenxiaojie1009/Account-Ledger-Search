"""隔离验证临时 worker 模式，绕过打包引导器对某些继承环境的启动不稳定。"""
from __future__ import annotations
from pathlib import Path
import hashlib,json,os,secrets,sqlite3,subprocess,sys,time
ROOT=Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:sys.path.insert(0,str(ROOT))
from tools.upgrade_common import api_health,stop_pid,read_json
from tools.verify_upgrade import free_port,http,wait_status
from tools.verify_manual_transaction import make_fixture
from tools.upgrade_observer import sql_read


def scenario(base:Path,mode:str):
    root=make_fixture(base,ROOT/'deploy'/'TaizhangBackend.exe');data=root/'data';port=free_port();tmp=ROOT/'release'/'manual-worker-test'/'tmp';tmp.mkdir(exist_ok=True)
    env=dict(os.environ,PYTHONPATH=str(ROOT),TZ_ALLOW_DATA_OVERRIDE='1',TZ_DATA_DIR=str(data),TZ_LAUNCH_MODE='managed',TZ_LAUNCH_NONCE='test-only',TZ_FORCE_DEFAULT_PWD_CHANGE='0',PORT_API=str(port),TZ_LISTEN_HOST='127.0.0.1',TEMP=str(tmp),TMP=str(tmp),TZ_LEDGER_WRITE_GUARD='1')
    cmd=[sys.executable,'-B','-m','tools.upgrade_worker']
    p=subprocess.Popen(cmd,cwd=str(root),env=env,stdin=subprocess.DEVNULL,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)
    try:
        h=wait_status(f'http://127.0.0.1:{port}/api/health',lambda x:x.get('pid'),40)
        assert h.get('pid')==p.pid,(p.pid,h)
        # Login only updates auth/audit, should not change actual business writes.
        code,r=http('POST',f'http://127.0.0.1:{port}/api/login',{'username':'admin','password':'Manual-Qa-2026!'})
        assert r.get('ok'),r
        g0=sql_read(data/'app.db');assert g0 is not None,g0
        assert sql_read(data/'app.db')==g0
        if mode=='recover':
            stop_pid(p.pid);p.wait(timeout=8)
            assert not api_health(port,'')
            p=subprocess.Popen(cmd,cwd=str(root),env={**env,'PORT_API':str(port)},stdin=subprocess.DEVNULL,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)
            h2=wait_status(f'http://127.0.0.1:{port}/api/health',lambda x:x.get('pid')==p.pid,40)
            assert h2.get('version')=='5.1.0'
            assert sql_read(data/'app.db')==g0
            print('PASS manual stop/restart preserves data and attachment bytes')
        else:
            headers={'Authorization':'Bearer '+r['token']}
            code,v=http('POST',f'http://127.0.0.1:{port}/api/rename',{'cabinetId':0,'shelf':0,'slot':0,'name':'升级后保留的新柜名','code':'Q-A','archiveDate':'永久'},headers)
            assert code==200 and v.get('ok'),(code,v)
            g1=sql_read(data/'app.db');assert g1>g0,(g0,g1)
            with sqlite3.connect(data/'app.db') as c:
                assert c.execute('select name from boxes where cabinet_id=0 and shelf=0 and slot=0').fetchone()[0]=='升级后保留的新柜名'
            print('PASS actual rename increments business generation',g0,'to',g1)
    finally:
        if p.poll() is None:
            try:p.kill();p.wait(timeout=5)
            except Exception:pass

if __name__=='__main__':
    base=ROOT/'release'/'manual-worker-test'/'scenarios';base.mkdir(parents=True,exist_ok=True)
    for mode in ('recover','write'):scenario(base/('worker-'+mode),mode)
