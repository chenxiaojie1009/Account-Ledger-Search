"""生成自包含的升级控制器运行目录。运行控制器的文件与待升级的backend分开。
不复制原数据；构建输出仅位于 staging。运行时用同一来源的受信启动器，包中的 backend 仍做签名校验。
"""
from __future__ import annotations
import base64
import hashlib
import io
import json
import os
from pathlib import Path
import secrets
import shutil
import stat
import sys
import zipfile


def sha(path):
    with path.open('rb') as f:
        return hashlib.file_digest(f,'sha256').hexdigest()


def build(out: Path, version='5.1.0'):
    out.mkdir(parents=True,exist_ok=False)
    payload=out/'payload';payload.mkdir()
    # Controller runtime is a fixed private copy of the interpreter. It doesn't include business code/data.
    py=Path(sys.base_prefix)
    for name in ('python.exe','pythonw.exe','python3.dll','python312.dll','vcruntime140.dll','vcruntime140_1.dll'):
        shutil.copy2(py/name,out/name)
    (out/'pyvenv.cfg').write_text(f'home = {py}\ninclude-system-site-packages = false\n',encoding='utf-8')
    libs=out/'lib';libs.mkdir()
    def copy_required(package):
        shutil.copy2(py/'DLLs'/package,libs/package)
    for name in ('libffi-8.dll','sqlite3.dll'):
        if (py/'DLLs'/name).is_file(): copy_required(name)
    for name in ('libcrypto-3.dll','libssl-3.dll'):
        if (py/'DLLs'/name).is_file(): copy_required(name)
    for name in ('_sqlite3.pyd','_ssl.pyd','_hashlib.pyd','_ctypes.pyd','_ctypes','_decimal.pyd','_socket.pyd','_overlapped.pyd'):
        p=py/'DLLs'/name
        if p.exists():
            dst=libs/name
            if p.is_dir(): shutil.copytree(p,dst)
            else: shutil.copy2(p,dst)
    print('copied private runtime',out)
    return out


def main():
    build(Path(sys.argv[1]).resolve(),sys.argv[2] if len(sys.argv)>2 else '5.1.0')

if __name__=='__main__':main()
