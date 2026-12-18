"""诊断 wait_status 轮询为何报错且没有捕获实际 HTTP 错误；针对明确的隔离服务，不改变部署。"""
from pathlib import Path
import subprocess
import sys
import time
import urllib.request
import os
import bcrypt
os.environ['TZ_QA_PASSWORD_HASH']=bcrypt.hashpw(b'QaPassword2026!',bcrypt.gensalt()).decode()
from tools.upgrade_isolation_test import start_real,free_port
from tools.upgrade_common import api_health
from tools.verify_upgrade import http
root=Path('release/browser-test/deployment').resolve();data=root/'data'
project=Path('release/verified-backend/TaizhangBackend.exe').resolve();port=free_port();start=time.monotonic();p=start_real(project,root,port,'managed','trace-test',data)
print('pid',p.pid,'port',port,flush=True)
for i in range(20):
    try:
        t=time.monotonic();v=http('GET',f'http://127.0.0.1:{port}/api/health',timeout=6);print(i,round(time.monotonic()-start,2),round(time.monotonic()-t,2),v,flush=True);break
    except Exception as e: print('probe',i,round(time.monotonic()-start,2),repr(e),p.poll(),flush=True)
    time.sleep(.25)
if p.poll() is None:p.kill();p.wait(timeout=5)
