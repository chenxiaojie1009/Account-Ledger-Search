"""Cross-process watchdog contract: hold the transaction mutex, run the real watchdog under a disposable directory."""
import hashlib
from pathlib import Path
import subprocess
import sys
from watchdog_guard import WatchLock

base = Path(sys.argv[1]).resolve()
name = 'Local\\TaizhangUpgradeTransaction-' + hashlib.sha256(str(base).lower().encode()).hexdigest()[:24].upper()
if len(sys.argv) > 2:
    name = sys.argv[2]
with WatchLock(name):
    env = dict(__import__('os').environ, TZ_WATCHDOG_TEST_ONLY='1', TZ_WATCHDOG_PORT='1')
    r = subprocess.run(['powershell.exe', '-NoProfile', '-ExecutionPolicy', 'Bypass', '-File', str(base / '监控后端.ps1')], env=env, capture_output=True, timeout=18)
    assert r.returncode == 0, r.stderr.decode('utf-8', 'replace')[:800]
log = (base / '监控日志.txt').read_text(encoding='utf-8-sig')
assert '升级正在进行，跳过重启' in log, 'The watchdog did not observe the held lock'
print('PASS: held transaction mutex makes real watchdog defer, no restart requested')
