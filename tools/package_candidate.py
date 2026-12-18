"""Create an explicitly named candidate validation archive, never overwrite deploy/."""
from __future__ import annotations
import hashlib
import json
from pathlib import Path
import zipfile

ROOT=Path(__file__).resolve().parents[1]
OUT=ROOT/'release'/'candidate-validation.zip'

def add(z,path,arc):
    z.write(path,arc)

def main():
    binary=ROOT/'release'/'release-ready'/'payload'/'TaizhangBackend.exe'
    if not binary.is_file():raise SystemExit('final build missing')
    with zipfile.ZipFile(OUT,'w',zipfile.ZIP_DEFLATED,compresslevel=6) as z:
        for arc in ['candidate-README.md']:
            add(z,ROOT/'release'/arc,arc)
        add(z,binary,'candidate-payload/TaizhangBackend.exe')
        for rel in ['backend/upgrade_api.py','backend/updater_client.py','tools/upgrade_common.py','tools/upgrade_isolation_test.py','tools/test_api_contract.py','tools/test_channel.py','tools/verify_upgrade_common.py','tools/watchdog_guard.py']:
            add(z,ROOT/rel,rel)
    with zipfile.ZipFile(OUT) as z:
        assert z.testzip() is None
    print(OUT,OUT.stat().st_size,hashlib.sha256(OUT.read_bytes()).hexdigest())

if __name__=='__main__':main()
