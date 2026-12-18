"""人工升级的事务实现（预发布，主入口不可运行未验收切换）。
这个模块的接口可由隔离验收程序调用：start/stop/备用旧程序恢复/数据观察器。命令行未开放实际切换。
"""
from __future__ import annotations
import ctypes
from ctypes import wintypes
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
import time
import traceback
import urllib.request
import zipfile

ROOT=Path(__file__).resolve().parents[1]
from tools.upgrade_common import atomic_json, api_health, file_digest, hold_directories, read_json, receive, stop_pid, manifest_snapshot


def version_identity(port:int,nonce:str,version:str):
    return api_health(port,nonce,timeout=2)


def write_backup(db:Path,target:Path):
    with sqlite3.connect(db,timeout=8) as a,sqlite3.connect(target,timeout=8) as b:
        a.backup(b)
        if b.execute('pragma quick_check').fetchone()[0]!='ok':raise ValueError('停服备份完整性检查失败')
    return file_digest(target)


def existing_manifest(root:Path):
    return {name:file_digest(root/name) for name in ('TaizhangBackend.exe','admin/index.html') if (root/name).is_file()}


def write_program(new_path:Path, target:Path):
    # Temporary next to target; copy bytes rather than opening release process. Replaces executable atomically.
    temp=target.with_name(target.name+'.'+secrets.token_hex(4)+'.next')
    try:
        shutil.copy2(new_path,temp);os.replace(temp,target)
    finally:
        temp.unlink(missing_ok=True)


class ProcessControl:
    def __init__(self,root:Path,port:int):
        self.root=root.resolve();self.port=port;self.proc=None;self.nonce='';self.data_root=self.root/'data'
    def env(self,nonce):
        e=dict(os.environ);e.update(PORT_API=str(self.port),TZ_LAUNCH_MODE='managed',TZ_LAUNCH_NONCE=nonce,TZ_ALLOW_DATA_OVERRIDE='0',TZ_DATA_DIR='')
        e.pop('TZ_UPDATE_CONTROL_PORT',None);e.pop('TZ_UPDATE_CONTROL_KEY',None);e.pop('TZ_ALLOW_DATA_OVERRIDE',None);e.pop('TZ_DATA_DIR',None)
        return e
    def start(self,expect_version:str):
        self.nonce=secrets.token_hex(16);exe=self.root/'TaizhangBackend.exe'
        self.proc=subprocess.Popen([str(exe),'--manual-test-serve',str(self.port),self.nonce,'--data',str(self.data_root)],cwd=str(self.root),env=self.env(self.nonce),stdin=subprocess.DEVNULL,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)
        end=time.monotonic()+38
        while time.monotonic()<end:
            if self.proc.poll() is not None:return {}
            h=api_health(self.port,self.nonce,timeout=2)
            if h.get('version')==expect_version and h.get('pid')==self.proc.pid and h.get('managed'):return h
            time.sleep(.25)
        return {}
    def stop(self):
        if self.proc and self.proc.poll() is None:
            pid=self.proc.pid;stop_pid(pid);self.proc.wait(timeout=8)
        self.proc=None;self.nonce=''
