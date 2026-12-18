"""测试源码的升级接口鉴权、上传上限、哈希校验、控制通道调用。数据/控制通道均隔离。"""
from __future__ import annotations
import hashlib
import hmac
import json
import os
from pathlib import Path
import secrets
import socket
import subprocess
import sys
import threading
import time

ROOT=Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:sys.path.insert(0,str(ROOT))
from tools.verify_upgrade import http,free_port,wait_status


def main():
    work=ROOT/'release'/'api-contract-test';work.mkdir(parents=True,exist_ok=True)
    data=work/'data';data.mkdir(exist_ok=True)
    for name in ('app.db','audit.log'):
        (data/name).unlink(missing_ok=True)
    (data/'uploads').mkdir(exist_ok=True)
    port=free_port();key=secrets.token_bytes(32);received=[]
    sock=socket.socket();sock.bind(('127.0.0.1',0));sock.listen(10);channel=sock.getsockname()[1]
    def controller():
        while True:
            try:c,_=sock.accept()
            except OSError:return
            with c:
                c.settimeout(4)
                hdr=c.recv(4)
                if len(hdr)<4:continue
                n=int.from_bytes(hdr,'little');body=b''
                while len(body)<n:
                    part=c.recv(n-len(body))
                    if not part:break
                    body+=part
                mac=b''
                while len(mac)<32:
                    part=c.recv(32-len(mac))
                    if not part:break
                    mac+=part
                if not hmac.compare_digest(mac,hmac.new(key,body,hashlib.sha256).digest()):continue
                request=json.loads(body);received.append(request)
                reply={'ok':True,'canUpdate':True,'version':'5.1.0','job':None,'lastUpdate':None,'installed':False} if request.get('action')=='status' else {'ok':True,'installed':False}
                raw=json.dumps(reply).encode();c.sendall(len(raw).to_bytes(4,'little')+raw)
    threading.Thread(target=controller,daemon=True).start()
    env=dict(os.environ,PYTHONPATH=str(ROOT),TZ_ALLOW_DATA_OVERRIDE='1',TZ_DATA_DIR=str(data),TZ_FORCE_DEFAULT_PWD_CHANGE='0',TZ_UPDATE_CONTROL_PORT=str(channel),TZ_UPDATE_CONTROL_KEY=key.hex(),TZ_LAUNCH_MODE='managed',TZ_LAUNCH_DATA_DIR=str(data),TZ_LAUNCH_NONCE='source-contract-test',TZ_MAX_UPDATE_MB='1')
    child=subprocess.Popen([sys.executable,'-B','-m','uvicorn','backend.app:create_app','--factory','--host','127.0.0.1','--port',str(port)],cwd=str(ROOT),env=env,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)
    try:
        base=f'http://127.0.0.1:{port}';wait_status(base+'/api/health',lambda x:x['version']=='5.1.0',30)
        print('control listener:',channel, 'source data dir',data)
        status,body=http('GET',base+'/api/updates');assert status==401,body
        status,body=http('POST',base+'/api/login',{'username':'admin','password':'123456'});assert body.get('ok'),body
        tok=body['token'];status,b2=http('GET',base+'/api/updates',headers={'Authorization':'Bearer '+tok})
        assert status==403 and b2.get('detail'),(status,b2) # mandatory password change wall rejects before update access
        assert not received,'未改初始密码不能访问升级状态'
        code,b=http('POST',base+'/api/change-password',{'oldPassword':'123456','newPassword':'QaPassword2026!'},{'Authorization':'Bearer '+tok});assert b.get('ok'),b
        code,login=http('POST',base+'/api/login',{'username':'admin','password':'QaPassword2026!'});assert login.get('ok'),login
        tok=login['token'];hdr={'Authorization':'Bearer '+tok}
        code,status_body=http('GET',base+'/api/updates',headers={**hdr,'Origin':base});assert status_body.get('canUpdate') is True,(code,status_body)
        code,status_body=http('GET',base+'/api/updates',headers={**hdr,'Origin':'http://127.0.0.1:1'});assert status_body.get('canUpdate') is False,status_body
        auth={**hdr,'Origin':base}
        code,res=http('POST',base+'/api/updates/upload?version=5.2.0&sha256='+'0'*64,b'x',hdr);assert code==403,res
        files=(work/'data'/'updates'/'incoming');files.mkdir(parents=True,exist_ok=True)
        before=received[:]
        payload=b'test package payload only';digest=hashlib.sha256(payload).hexdigest()
        status,res=http('POST',base+'/api/updates/upload?version=5.2.0&sha256='+'0'*64,payload,auth);assert 'SHA-256' in res.get('error',''),res
        mismatch=[q for q in received[len(before):] if q.get('action')=='install'];assert not mismatch,'哈希检查通过前不能交给安装控制器'
        status,res=http('POST',base+'/api/updates/upload?version=5.2.0&sha256=bad',payload,auth);assert status==400,res
        status,res=http('POST',base+'/api/updates/upload?version=5.2.0&sha256='+digest,b'x'*(1024*1024+1),auth);assert status==413,res
        status,res=http('POST',base+'/api/updates/upload?version=5.2.0&sha256='+digest,payload,auth);assert status==200 and res.get('accepted') is True and res.get('installed') is False,res
        installed=[q for q in received if q.get('action')=='install'];assert len(installed)==1,received
        assert installed[0]['version']=='5.2.0' and installed[0]['sha256']==digest
        assert set(installed[0])=={'action','ticket','version','sha256','size'},installed
        print('PASS source upgrade API: auth, first login, origin, digest, oversize and fixed control fields')
    finally:
        sock.close()
        child.terminate()
        try:child.wait(timeout=6)
        except subprocess.TimeoutExpired:child.kill();child.wait(timeout=5)


if __name__=='__main__':main()
