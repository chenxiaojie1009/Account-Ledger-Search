"""Authentication boundary unit test for local updater control channel."""
import hashlib
import hmac
import json
import os
from pathlib import Path
import secrets
import socket
import sys
import threading
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from backend.updater_client import request


def main():
    s=socket.socket();s.bind(('127.0.0.1',0));s.listen(1);port=s.getsockname()[1];key=secrets.token_bytes(32);seen=[]
    def serve():
        conn,_=s.accept()
        with conn:
            n=int.from_bytes(conn.recv(4),'little');body=conn.recv(n);tag=conn.recv(32)
            assert hmac.compare_digest(tag,hmac.new(key,body,hashlib.sha256).digest())
            seen.append(json.loads(body));raw=b'{"ok":true,"canUpdate":true}';conn.sendall(len(raw).to_bytes(4,'little')+raw)
    threading.Thread(target=serve,daemon=True).start()
    os.environ['TZ_UPDATE_CONTROL_PORT']=str(port);os.environ['TZ_UPDATE_CONTROL_KEY']=key.hex()
    out=request({'action':'status'},timeout=4)
    assert out=={'ok':True,'canUpdate':True},out
    assert seen==[{'action':'status'}],seen
    print('PASS test HMAC local updater client')
    s.close()


if __name__=='__main__':main()
