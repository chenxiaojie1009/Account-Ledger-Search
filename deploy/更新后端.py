"""人工升级助手：只操作明确指定的部署根目录和当前实例。默认预检，不自动终止进程或覆盖数据库。
本脚本不安装 Python；发布包会带独立运行环境。开始前关闭旧监控，并在部署根目录运行。
"""
from __future__ import annotations
import argparse
import hashlib
import json
from pathlib import Path
import secrets
import shutil
import sqlite3
import sys
import urllib.request
import zipfile

ROOT = Path(__file__).resolve().parent

def digest(path):
    h=hashlib.sha256()
    with path.open('rb') as f:
        for block in iter(lambda:f.read(1024*1024),b''):h.update(block)
    return h.hexdigest()

def verify_archive(archive:Path,version:str):
    """预检尚未授权的安装包，只读，不解包执行。"""
    with zipfile.ZipFile(archive) as z:
        bad=z.testzip()
        if bad:raise ValueError('压缩包损坏：'+bad)
        m=json.loads(z.read('release-manifest.json'))
        if m.get('version')!=version:raise ValueError('版本号不一致')
        if m.get('format')!='taizhang-manual-update-1':raise ValueError('不是人工升级包')
        files=m.get('files',{})
        if set(files)!={'TaizhangBackend.exe','admin/index.html'}:raise ValueError('更新载荷不符')
        for name,meta in files.items():
            data=z.read(name)
            if len(data)!=meta['size'] or hashlib.sha256(data).hexdigest()!=meta['sha256']:raise ValueError('文件校验不符：'+name)
    digest_file=archive.with_name(archive.name+'.sha256')
    if digest_file.is_file() and digest_file.read_text(encoding='ascii').split()[0].lower()!=digest(archive):raise ValueError('升级包 SHA-256 不符')
    return m

def main():
    parser=argparse.ArgumentParser(description='人工升级预检与验证')
    parser.add_argument('--workdir',type=Path,required=True,help='明确指定的部署根目录')
    sub=parser.add_subparsers(dest='op',required=True)
    p=sub.add_parser('check',help='只检查 ZIP 清单、版本及文件哈希')
    p.add_argument('archive',type=Path);p.add_argument('version')
    sub.add_parser('state',help='只读查看升级标记和数据库完整性')
    args=parser.parse_args()
    root=args.workdir.resolve(strict=True)
    if args.op=='check':
        m=verify_archive(args.archive.resolve(strict=True),args.version)
        return print('校验通过:',m['version'],'未停止服务，未替换程序或数据')
    db=root/'data'/'app.db'
    if db.is_file():
        with sqlite3.connect(f'file:{db.as_posix()}?mode=ro',uri=True,timeout=4) as con:
            print('数据库只读检查:',con.execute('PRAGMA quick_check').fetchone()[0])
    for filename in ('state.json','transaction.json'):
        marker=root/'data'/'updates'/filename
        if marker.is_file():print(filename,marker.read_text(encoding='utf-8'))
    return 0


if __name__=='__main__':
    raise SystemExit(main())
