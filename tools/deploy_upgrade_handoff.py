"""发布构建脚本：只为隔离验收复制原部署；不修改用户 deploy 目录或原数据库。"""
from __future__ import annotations
import base64
import hashlib
import json
import os
from pathlib import Path
import secrets
import shutil
import sys

BASE = Path(__file__).resolve().parents[1]


def main():
    build = Path(sys.argv[1]).resolve()
    out = build
    out.mkdir(exist_ok=True)
    files=['upgrade_common.py','upgrade_host.py','upgrade_worker.py','upgrade_guard.py','upgrade_transaction.py','upgrade_host_impl.py']
    src=out/'host-source';src.mkdir(exist_ok=True)
    for f in files: (src/f).write_bytes((BASE/'tools'/f).read_bytes())
    return None

if __name__=='__main__': main()
