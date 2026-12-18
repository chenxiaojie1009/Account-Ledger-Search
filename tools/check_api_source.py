"""对源码 API 做隔离的鉴权、上传协议、和数据库行为检查；测试使用明确数据目录。"""
from __future__ import annotations
from pathlib import Path
import json
import os
import secrets
import socket
import subprocess
import sys
import time
import urllib.error
import urllib.request

ROOT=Path(__file__).resolve().parents[1]
TEST=ROOT/'release'/'api-contract-test'
TEST.mkdir(exist_ok=True)
DATA=TEST/'data';DATA.mkdir(exist_ok=True)
for name in ['app.db','audit.log']:
    (DATA/name).unlink(missing_ok=True)
UP=DATA/'uploads';UP.mkdir(exist_ok=True)
# Start the app in this worker's child; config resolves TZ_DATA_DIR before any module import.
port=int(sys.argv[1])
env=dict(os.environ,TZ_ALLOW_DATA_OVERRIDE='1',TZ_DATA_DIR=str(DATA),TZ_FORCE_DEFAULT_PWD_CHANGE='0',TZ_UPDATE_CONTROL_PORT=str(port),TZ_UPDATE_CONTROL_KEY=secrets.token_bytes(32).hex(),TZ_LAUNCH_MODE='managed',TZ_LAUNCH_DATA_DIR=str(DATA),TZ_LAUNCH_NONCE='source-contract-test')


def call(method,url,data=None,token=None,headers=None):
    h={'Content-Type':'application/json',**(headers or {})}
    if token:h['Authorization']='Bearer '+token
    req=urllib.request.Request(url,data=json.dumps(data).encode('utf-8') if isinstance(data,dict) else data,method=method,headers=h)
    try:
        with urllib.request.build_opener(urllib.request.ProxyHandler({})).open(req,timeout=6) as res:
            return res.status,json.load(res)
    except urllib.error.HTTPError as e:
        return e.code,json.loads(e.read())

if __name__=='__main__':
    raise SystemExit('Use test_contract with a local channel listener')
