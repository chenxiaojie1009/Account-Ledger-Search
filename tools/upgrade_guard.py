"""看门狗长驻进程：共享锁时只做健康检查；恢复请求给统一启动引擎，不自行拉起旧版。"""
from __future__ import annotations
import os
from pathlib import Path
import time


def run_from_worker():
    root = Path(os.environ['TZ_WATCHDOG_ROOT']).resolve()
    port = int(os.environ.get('TZ_WATCHDOG_PORT', '10600'))
    work = root / 'data' / 'updates'
    work.mkdir(parents=True, exist_ok=True)
    journal = work / 'watchdog.log'
    def log(message):
        with journal.open('a', encoding='utf-8') as f:
            f.write(time.strftime('%Y-%m-%d %H:%M:%S') + ' ' + message + '\n')
    from tools.upgrade_transaction import check_health_token
    from tools.upgrade_common import read_json
    previous = None
    while True:
        state = read_json(work / 'state.json')
        expected = state.get('token')
        expected_version = state.get('version', '')
        healthy = bool(state.get('managed') and expected and expected_version and check_health_token(port, expected, expected_version))
        if state.get('mode') == 'test':
            time.sleep(.25)
            continue
        if not healthy:
            if previous is not False:
                log('离线；等待统一启动入口处理，不直接启动业务进程')
            previous = False
        elif previous is not True:
            log('托管后端与状态记录健康校验一致')
            previous = True
        time.sleep(.5)


if __name__ == '__main__':
    run_from_worker()
