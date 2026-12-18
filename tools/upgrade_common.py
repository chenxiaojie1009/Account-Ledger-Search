"""升级数据校验与 Windows 事务锁。独立于发布包代码，避免包更改备份/恢复逻辑。"""
from __future__ import annotations
import base64
from contextlib import contextmanager
import ctypes
from ctypes import wintypes
import hashlib
import hmac
import json
import os
from pathlib import Path
import re
import secrets
import sqlite3
import time
import urllib.request
import zipfile


def file_digest(path: Path) -> str:
    with path.open('rb') as f:
        return hashlib.file_digest(f,'sha256').hexdigest()


def atomic_json(path: Path, obj):
    path.parent.mkdir(parents=True,exist_ok=True)
    tmp=path.with_name(path.name+'.'+secrets.token_hex(4)+'.tmp')
    with tmp.open('w',encoding='utf-8') as f:
        json.dump(obj,f,ensure_ascii=False)
        f.flush();os.fsync(f.fileno())
    os.replace(tmp,path)


def read_json(path: Path):
    try:
        v=json.loads(path.read_text(encoding='utf-8'))
        return v if isinstance(v,dict) else {}
    except (OSError,ValueError,UnicodeError):return {}


def receive(conn, count: int):
    buf=bytearray()
    while len(buf)<count:
        b=conn.recv(count-len(buf))
        if not b: raise EOFError('连接中断')
        buf.extend(b)
    return bytes(buf)


@contextmanager
def hold_directories(root: Path):
    # Windows case-insensitive names; use uppercase digest to match PowerShell ToString().ToLowerInvariant + Windows name rules.
    root=str(root.resolve()).lower()
    name='Local\\TaizhangUpgradeTransaction-'+hashlib.sha256(root.encode()).hexdigest()[:24].upper()
    k=ctypes.WinDLL('kernel32',use_last_error=True)
    k.CreateMutexW.argtypes=[ctypes.c_void_p,wintypes.BOOL,wintypes.LPCWSTR];k.CreateMutexW.restype=wintypes.HANDLE
    k.WaitForSingleObject.argtypes=[wintypes.HANDLE,wintypes.DWORD];k.WaitForSingleObject.restype=wintypes.DWORD
    k.ReleaseMutex.argtypes=[wintypes.HANDLE];k.CloseHandle.argtypes=[wintypes.HANDLE]
    h=k.CreateMutexW(None,False,name)
    if not h or k.WaitForSingleObject(h,10000) not in (0,0x80):
        if h:k.CloseHandle(h)
        raise TimeoutError('未能进入升级事务；旧监控或另一管理任务可能仍持有锁')
    try:yield
    finally:k.ReleaseMutex(h);k.CloseHandle(h)


def api_health(port: int, expected_token: str='', timeout=2.5):
    if not port or not 1<=port<=65535:return {}
    try:
        opener=urllib.request.build_opener(urllib.request.ProxyHandler({}))
        with opener.open(f'http://127.0.0.1:{port}/api/health',timeout=timeout) as r:
            data=json.load(r)
        if not data.get('ok') or data.get('service')!='taizhang-backend':return {}
        if expected_token and not hmac.compare_digest(str(data.get('identity','')),expected_token):return {}
        return data
    except Exception:return {}


def stop_pid(pid: int):
    if not pid or pid==os.getpid():raise ValueError('拒绝错误地结束本控制器')
    k=ctypes.WinDLL('kernel32',use_last_error=True)
    k.OpenProcess.argtypes=[wintypes.DWORD,wintypes.BOOL,wintypes.DWORD];k.OpenProcess.restype=wintypes.HANDLE
    k.TerminateProcess.argtypes=[wintypes.HANDLE,wintypes.UINT];k.TerminateProcess.restype=wintypes.BOOL
    h=k.OpenProcess(0x00100000|0x00100001,False,pid)
    if not h:raise ProcessLookupError('服务进程不存在或无法访问')
    try:
        if not k.TerminateProcess(h,0x129):raise OSError('服务进程终止失败')
        if k.WaitForSingleObject(h,8000) not in (0,0x80,0xFFFFFFFF):raise TimeoutError('等待服务退出超时')
    finally:k.CloseHandle(h)


def verified_package(source: Path, root: Path, target: Path, version: str):
    anchor=root/'data'/'updates'/'release-policy.json';policy=read_json(anchor);pub=policy.get('publicKeyPem')
    if not pub:raise ValueError('未配置独立发布公钥，拒绝未认证的程序更新')
    if not source.is_file():raise ValueError('升级包不在上传目录')
    sig=source.with_suffix('.sig')
    if not sig.is_file():raise ValueError('升级包缺少发布签名')
    try:
        from cryptography.hazmat.primitives.serialization import load_pem_public_key
        from cryptography.hazmat.primitives.asymmetric.padding import PSS,MGF1
        from cryptography.hazmat.primitives import hashes
        key=load_pem_public_key(pub.encode());key.verify(sig.read_bytes(),source.read_bytes(),PSS(mgf=MGF1(hashes.SHA256()),salt_length=32),hashes.SHA256())
    except Exception as e:raise ValueError('发布签名无效，拒绝升级包') from e
    try:
        with zipfile.ZipFile(source) as z:
            infos=z.infolist();names=z.namelist()
            if len(names)>1000 or len(names)!=len(set(names)):raise ValueError('升级包文件集合无效')
            if sum(x.file_size for x in infos)>140*1024*1024:raise ValueError('升级包解包空间超限')
            for x in infos:
                parts=Path(x.filename).parts
                if x.filename.startswith(('/', '\\')) or '..' in parts or ':' in x.filename or '\\' in x.filename or x.is_dir():raise ValueError('升级包路径不安全')
            bad=z.testzip()
            if bad:raise ValueError('升级包损坏：'+bad)
            manifest=json.loads(z.read('release-manifest.json'))
            if not re.fullmatch(r'[0-9]+\.[0-9]+\.[0-9]+(?:-[0-9A-Za-z.-]+)?',version) or manifest.get('version')!=version:
                raise ValueError('版本与发布清单不一致')
            if manifest.get('schema')!=1 or manifest.get('target')!='windows-x64':raise ValueError('发布包格式或架构不受支持')
            record=manifest.get('files',{});needed={'TaizhangBackend.exe','admin/index.html'}
            if not needed.issubset(record) or not set(record).issubset(needed | {'update-launcher.exe'}):raise ValueError('发布清单含未知载荷')
            if set(names)!={'release-manifest.json',*record}:raise ValueError('压缩包包含清单外文件')
            for n,expected in record.items():
                actual=hashlib.sha256(z.read(n)).hexdigest()
                if not re.fullmatch('[a-f0-9]{64}',expected) or actual!=expected:raise ValueError('清单文件哈希不符：'+n)
            if policy.get('requireLauncherDigest') and record.get('update-launcher.exe') not in policy.get('allowedLaunchers',[]):
                raise ValueError('启动器不在已授权摘要列表')
            target.mkdir(parents=True,exist_ok=False)
            for n in record:
                out=target/'payload'/n;out.parent.mkdir(parents=True,exist_ok=True)
                with z.open(n) as src,out.open('wb') as dst:
                    while b:=src.read(1024*1024):dst.write(b)
                if file_digest(out)!=record[n]:raise ValueError('解包文件写入后完整性不符')
            atomic_json(target/'verified.json',{'version':version,'files':record,'policySha256':file_digest(anchor)})
            return manifest
    except (zipfile.BadZipFile,KeyError,ValueError,UnicodeError) as e:
        if isinstance(e,ValueError):raise
        raise ValueError('升级包结构无效：'+str(e)) from e


def manifest_snapshot(root: Path):
    uploads=root/'data'/'uploads';result={}
    if uploads.is_dir():
        for p in sorted(uploads.rglob('*')):
            if p.is_file() and not p.is_symlink():result[str(p.relative_to(uploads))]={'size':p.stat().st_size,'sha256':file_digest(p)}
    return result
