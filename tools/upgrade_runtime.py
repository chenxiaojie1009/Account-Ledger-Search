"""受信升级运行时。只用内建子命令；升级包的程序不负责终止旧服务、替换文件或恢复数据库。"""
from __future__ import annotations
from pathlib import Path
import sys
from tools.upgrade_worker import main as worker_main

if __name__=='__main__':
    worker_main()
