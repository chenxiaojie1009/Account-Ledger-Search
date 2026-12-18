"""受管升级事务引擎。API / 升级发布二进制都不运行控制面，停止服务只在目录锁内。
正式切换前检查数据是否被新版本写入；如果已写库，绝不套用启动前备份。
"""
from __future__ import annotations
from ctypes import wintypes
import ctypes
import hashlib
import json
import os
from pathlib import Path
import secrets
import shutil
import sqlite3
import subprocess
import sys
import threading
import time
import traceback

from tools.upgrade_common import api_health, atomic_json, file_digest, hold_directories, manifest_snapshot, read_json, receive, stop_pid, verified_package
from tools.upgrade_observer import sql_read

ACTIVE={'starting','verifying','preparing','switching','probing','rolling_back'}


def log_error(root: Path):
    try:
        folder=root/'data'/'updates';folder.mkdir(parents=True,exist_ok=True)
        with (folder/'control-errors.log').open('a',encoding='utf-8') as f:f.write(time.strftime('%Y-%m-%d %H:%M:%S ')+traceback.format_exc()+'\n')
    except Exception:pass


def environment(parent,root,mode,port,nonce,probe=False):
    env=dict(parent)
    for k in list(env):
        if k.startswith(('_PYI_','TZ_LAUNCH_','TZ_UPDATE_','TZ_WATCHDOG_')) or k in ('TZ_ALLOW_DATA_OVERRIDE','TZ_DATA_DIR'):env.pop(k,None)
    env.update(TZ_LAUNCH_MODE=mode,TZ_LAUNCH_DATA_DIR=str(root/'data'),TZ_FORCE_DEFAULT_PWD_CHANGE='0',
               TZ_UPDATE_BOOTSTRAP='1',TZ_LAUNCH_NONCE=nonce,PORT_API='0' if probe else str(port),TZ_LAUNCH_API_PORT='0' if probe else str(port),
               TZ_ALLOWED_IPS='127.0.0.1' if probe else '', TZ_WATCHDOG_ROOT=str(root),TZ_WATCHDOG_PORT=str(port),
               TEMP=str(root/'data'/'tmp'),TMP=str(root/'data'/'tmp'))
    return env


class Engine:
    def __init__(self,root:Path,port:int,key:bytes):
        self.root=root.resolve();self.work=self.root/'data'/'updates';self.port=port;self.key=key
        self.phase={'state':'starting','message':'启动服务'};self.last=None;self.api=None;self.nonce='';self.guard=None
        self.lock=threading.RLock();self.env=os.environ.copy();self.job=None

    def state(self):return read_json(self.work/'state.json')
    def record(self,**values):
        s=self.state();s.update(values);atomic_json(self.work/'state.json',s)
    def child(self,mode:str,port:int,nonce=''):
        return subprocess.Popen([sys.executable,'-B','-m','tools.upgrade_runtime',mode,str(self.root),str(port)],cwd=str(self.root),
            env=environment(self.env,self.root,mode,port,nonce),stdin=subprocess.DEVNULL,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)

    def start_backend(self,port:int,version:str):
        nonce=secrets.token_hex(16);api=self.child('api',port,nonce);self.api=api;self.nonce=nonce
        ok=self.wait_backend(nonce,version,api,port)
        if not ok:
            self.stop_backend();raise ValueError('服务未通过版本、实际进程与身份检查')
        self.record(healthNonce=nonce,apiPid=api.pid,managed=True,version=version)
        return api

    def wait_backend(self,nonce,version,child,port,timeout=35):
        end=time.monotonic()+timeout
        while time.monotonic()<end:
            if child.poll() is not None:return False
            h=api_health(port,nonce);
            if h.get('ok') and h.get('managed') and not h.get('probe') and h.get('version')==version and h.get('pid')==child.pid:return True
            time.sleep(.2)
        return False

    def stop_backend(self):
        if self.api is not None and self.api.poll() is None:stop_pid(self.api.pid);self.api.wait(timeout=8)
        self.api=None;self.nonce=''
    def stop_everything(self):
        try:self.stop_backend()
        except Exception:pass
        if self.guard is not None and self.guard.poll() is None:
            try:stop_pid(self.guard.pid)
            except OSError:pass

    def probe(self,version:str,stage:Path):
        p=stage/'probe-data';p.mkdir(exist_ok=False)
        for name in ('app.db','secret.key','audit.log'):
            src=self.root/'data'/name
            if src.is_file():shutil.copy2(src,p/name)
        if (self.root/'data'/'uploads').is_dir():shutil.copytree(self.root/'data'/'uploads',p/'uploads')
        token=secrets.token_hex(12);env=environment(self.env,p,'probe',0,token,probe=True)
        proc=subprocess.Popen([str(stage/'payload'/'TaizhangBackend.exe')],cwd=str(stage/'payload'),env=env,stdin=subprocess.DEVNULL,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)
        end=time.monotonic()+45
        try:
            while time.monotonic()<end:
                if proc.poll() is not None:break
                info=read_json(p/'probe-ready.json');port=int(info.get('port') or 0)
                if info.get('nonce')==token and port:
                    health=api_health(port,token,timeout=1.5)
                    if health.get('ok') and health.get('probe') and health.get('version')==version and health.get('pid')==info.get('pid'):
                        return
                time.sleep(.25)
            raise ValueError('新版未通过隔离试启动检查')
        finally:
            if proc.poll() is None:
                try:stop_pid(proc.pid);proc.wait(timeout=8)
                except Exception:pass

    def boot(self):
        self.work.mkdir(parents=True,exist_ok=True)
        version=self.env.get('TZ_INITIAL_VERSION','').strip()
        if not version:raise ValueError('未指定受管版本')
        self.record(managed=True,version=version)
        self.guard=self.child('guard',0);self.api=self.start_backend(self.port,version)
        self.phase={'state':'idle','message':'托管服务在线'}
    def healthy(self):
        h=api_health(self.port,self.nonce,timeout=1.5)
        return bool(self.api and self.api.poll() is None and h.get('ok') and h.get('managed') and not h.get('probe') and h.get('version')==self.state().get('version') and h.get('pid')==self.api.pid)
    def status(self):
        return {'ok':True,'version':self.state().get('version',''),'canUpdate':self.healthy() and self.phase.get('state') in ('idle','verified','rolled_back','failed','rollback_blocked','rollback_failed'),
                'job':self.phase,'lastUpdate':self.last,'error':None if self.healthy() else '服务暂不在线'}
    def dispatch(self,req):
        return {'ok':False,'error':'控制面正在接入验收'}
