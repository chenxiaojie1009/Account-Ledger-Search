"""隔离验收核心：使用副本、不可变清单、两个虚构版本和唯一回环端口。不接触 deploy。"""
from __future__ import annotations
import argparse
import contextlib
import hashlib
import json
from pathlib import Path
import os
import secrets
import shutil
import socket
import subprocess
import sys
import time
import urllib.request
import urllib.error

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from tools.watchdog_guard import WatchLock
from tools.upgrade_common import file_digest


def free_port():
    with socket.socket() as s:
        s.bind(('127.0.0.1',0))
        return s.getsockname()[1]


def http(method, url, data=None, headers=None, timeout=6):
    req=urllib.request.Request(url,method=method,data=json.dumps(data,ensure_ascii=False).encode('utf-8') if isinstance(data,(dict,list)) else data,headers={'Content-Type':'application/json',**(headers or {})})
    try:
        with urllib.request.build_opener(urllib.request.ProxyHandler({})).open(req,timeout=timeout) as r:
            body=r.read()
            return r.status, json.loads(body) if 'application/json' in r.headers.get('Content-Type','') else body
    except urllib.error.HTTPError as e:
        body=e.read()
        try: return e.code,json.loads(body)
        except ValueError: return e.code,body


def wait_status(url, accept, timeout=60):
    end=time.monotonic()+timeout
    while time.monotonic()<end:
        try:
            code,body=http('GET',url)
            if code==200 and accept(body):return body
        except OSError: pass
        time.sleep(.2)
    raise TimeoutError('未达到预期状态 '+url)


if __name__=='__main__':
    print('verification helper: isolated runtime only')
