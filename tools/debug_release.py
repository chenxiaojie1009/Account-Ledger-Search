"""记录隔离测试启动与健康检查时间；绝不用于替换生产。"""
from pathlib import Path
import json
import os
import subprocess
import sys
import time
import urllib.request
ROOT=Path(__file__).resolve().parents[1]
source=ROOT/'release/verified-backend/TaizhangBackend.exe'
root=ROOT/'release/browser-test/deployment'
work=ROOT/'release/browser-test/debug-run';work.mkdir(exist_ok=True)
data=work/'data';data.mkdir(exist_ok=True)
import sqlite3
c=sqlite3.connect(work/'db copy');c.execute('create table if not exists marker (id integer primary key, name text)');c.commit();c.close()
env=dict(os.environ);env.update(TZ_LAUNCH_DATA_DIR=str(data),TZ_LAUNCH_MODE='managed',TZ_LAUNCH_NONCE='z',PORT_API='57459',TEMP=str(work),TMP=str(work),TZ_FORCE_DEFAULT_PWD_CHANGE='0')
start=time.monotonic()
p=subprocess.Popen([str(source)],cwd=str(work),env=env,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL,stdin=subprocess.DEVNULL,creationflags=subprocess.CREATE_NO_WINDOW)
print('spawn',p.pid, 'returned',round(time.monotonic()-start,2),flush=True)
for i in range(30):
    time.sleep(2)
    try:
        with urllib.request.urlopen('http://127.0.0.1:57459/api/health',timeout=.2) as r:
            print('health',round(time.monotonic()-start,2),json.load(r),flush=True);break
    except Exception: print('wait',i,'pid',p.pid,'exit',p.poll(),flush=True)
p.terminate()
print('stopped')
