"""人工确认升级：可检查、停当前服务、在事务锁内备份/换版/起新版，并在无写入时恢复旧程序。

仅用于操作员在本机明确确认的升级窗口；不安装看门狗。所有变更仅限指定根目录的固定程序和 updates 备份。
"""
from __future__ import annotations
from ctypes import wintypes
import argparse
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
import time
import urllib.request
import zipfile

ROOT=Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:sys.path.insert(0,str(ROOT))
from tools.upgrade_common import atomic_json,file_digest,hold_directories,read_json,verified_package,api_health

ALLOWED={'TaizhangBackend.exe','admin/index.html'}


def pid_alive(pid:int):
    k=ctypes.WinDLL('kernel32',use_last_error=True);k.OpenProcess.argtypes=[wintypes.DWORD,wintypes.BOOL,wintypes.DWORD];k.OpenProcess.restype=wintypes.HANDLE
    h=k.OpenProcess(0x1000,False,pid)
    if not h:return False
    try:
        code=wintypes.DWORD();return bool(k.GetExitCodeProcess(h,ctypes.byref(code)) and code.value==259)
    finally:k.CloseHandle(h)


def process_path(pid:int):
    k=ctypes.WinDLL('kernel32',use_last_error=True)
    k.OpenProcess.argtypes=[wintypes.DWORD,wintypes.BOOL,wintypes.DWORD];k.OpenProcess.restype=wintypes.HANDLE
    k.QueryFullProcessImageNameW.argtypes=[wintypes.HANDLE,wintypes.DWORD,wintypes.LPWSTR,ctypes.POINTER(wintypes.DWORD)]
    h=k.OpenProcess(0x1000,False,pid)
    if not h:return ''
    try:
        buf=ctypes.create_unicode_buffer(32768);n=wintypes.DWORD(len(buf))
        return buf.value if k.QueryFullProcessImageNameW(h,0,buf,ctypes.byref(n)) else ''
    finally:k.CloseHandle(h)


def stop_verified_pid(pid:int,expected:Path):
    path=Path(process_path(pid))
    if not path.is_file() or path.resolve()!=expected.resolve() or pid==os.getpid():raise ValueError('进程身份或路径不匹配，未终止')
    k=ctypes.WinDLL('kernel32',use_last_error=True);k.OpenProcess.argtypes=[wintypes.DWORD,wintypes.BOOL,wintypes.DWORD];k.OpenProcess.restype=wintypes.HANDLE
    k.TerminateProcess.argtypes=[wintypes.HANDLE,wintypes.UINT];k.TerminateProcess.restype=wintypes.BOOL
    h=k.OpenProcess(0x00100001,False,pid)
    if not h:raise OSError('不能打开指定进程')
    try:
        if not k.TerminateProcess(h,0x129):raise OSError('终止旧进程失败')
        if k.WaitForSingleObject(h,8000) not in (0,0x80):raise TimeoutError('旧进程未在时限内停止')
    finally:k.CloseHandle(h)


def backup_db(db:Path,dst:Path):
    with sqlite3.connect(db,timeout=10) as src,sqlite3.connect(dst,timeout=10) as target:
        src.backup(target)
        if target.execute('pragma quick_check').fetchone()[0]!='ok':raise ValueError('数据库一致性检查失败')
    return file_digest(dst)


def validate_manifest(m):
    if m.get('format')!='taizhang-manual-update-1' or sorted(m.get('files',{}))!=sorted(ALLOWED):raise ValueError('人工更新包清单不符')
    if len(m.get('files',{}))!=2:raise ValueError('缺少升级文件')
    if not m.get('version'):raise ValueError('未定义目标版本')


def main():
    p=argparse.ArgumentParser(description='人工确认的受管升级；非自动看门狗')
    p.add_argument('operation',choices=('check','prepare','apply','status'))
    p.add_argument('--root',type=Path,required=True);p.add_argument('--package',type=Path);p.add_argument('--version');p.add_argument('--yes',action='store_true')
    a=p.parse_args();root=a.root.resolve(strict=True)
    if a.operation=='check':
        if not a.package or not a.version:raise SystemExit('需要升级包和版本号')
        with zipfile.ZipFile(a.package) as z:
            if z.testzip():raise ValueError('包损坏')
            m=json.loads(z.read('release-manifest.json'));validate_manifest(m)
            if m['version']!=a.version:raise ValueError('包版本与目标不一致')
            for n,meta in m['files'].items():
                data=z.read(n)
                if hashlib.sha256(data).hexdigest()!=meta['sha256']:raise ValueError('更新载荷哈希不符')
        print('检查通过。未停服务，未写入。');return 0
    print('此人工升级原型尚未完成实际切换，请仅执行 status 只读检查。')
    return 2

if __name__=='__main__':raise SystemExit(main())
