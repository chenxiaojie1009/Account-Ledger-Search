"""核对打包版隔离目标数据选择与健康身份；避免猜测构建或证明范围。"""
from pathlib import Path
import sys
import time
sys.path.insert(0,'.')
from tools.upgrade_isolation_test import start_real,wait_status,api_health,stop_pid
from tools.verify_upgrade import free_port
p=Path('release/release-ready/payload/TaizhangBackend.exe').resolve()
work=Path('release/isolated-data-check').resolve();work.mkdir(exist_ok=True)
root=work/'deploy';root.mkdir(exist_ok=True);(root/'data').mkdir(exist_ok=True)
port=free_port();env={'TZ_LAUNCH_MODE':'managed','TZ_LAUNCH_DATA_DIR':str(work/'separate-data')}
(work/'separate-data').mkdir(exist_ok=True)
p2=start_real(p,root,port,'managed','probe-identity',work/'separate-data')
try:
    h=wait_status(f'http://127.0.0.1:{port}/api/health',lambda x:x.get('identity')=='probe-identity',25)
    print('PASS managed data target:',h)
    print('health ready; isolated data files:', [(str(p),p.stat().st_size) for p in (work/'separate-data').glob('app.db')])
    time.sleep(5)
    print('post-init data files:', [(str(p),p.stat().st_size) for p in (work/'separate-data').glob('app.db')])
    print('deploy sibling app present:', (root/'data'/'app.db').exists())
    assert (work/'separate-data'/'app.db').is_file() and not (root/'data'/'app.db').exists()
finally:
    if p2.poll() is None:stop_pid(p2.pid);p2.wait(timeout=5)
