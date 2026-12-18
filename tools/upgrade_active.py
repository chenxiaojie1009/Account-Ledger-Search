"""看门狗与 API 启动端之间的目录事务协作。启动端也走同锁，不依赖端口猜测。"""
from __future__ import annotations
import hashlib
import os
from pathlib import Path
import time

from tools.upgrade_common import api_health, read_json


def guard(root: Path, port: int):
    work=root/'data'/'updates';work.mkdir(parents=True,exist_ok=True)
    log=work/'watchdog.log';last=None
    while True:
        state=read_json(work/'state.json');identity=state.get('healthNonce','');version=state.get('version','')
        online=False
        if state.get('managed') and identity:
            info=api_health(port,identity,timeout=1.2)
            online=bool(info.get('ok') and info.get('managed') and info.get('version')==version and info.get('pid')==state.get('apiPid'))
        # Watchdog is read-only observer. Restart requests are handled by trusted supervisor under the same lock.
        if online != last:
            with log.open('a',encoding='utf-8') as f:f.write(time.strftime('%Y-%m-%d %H:%M:%S ')+('托管服务在线' if online else '服务不在线，交给启动控制处理')+'\n')
            last=online
        time.sleep(.6)
