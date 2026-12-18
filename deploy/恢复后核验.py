"""对部署恢复事务做只读预检：哈希、计划与是否允许覆盖现有数据。不执行替换。"""
from pathlib import Path
import hashlib
import json
import sys


def sha(path: Path) -> str:
    with path.open('rb') as f:
        return hashlib.file_digest(f, 'sha256').hexdigest()


def main():
    if len(sys.argv) != 4:
        print('用法：python 恢复后核验.py <升级记录目录> <升级包清单.json> <旧数据版本>')
        return 2
    snapshot, manifest_file, old_schema = sys.argv[1:]
    root = Path(snapshot)
    manifest = json.loads(Path(manifest_file).read_text(encoding='utf-8'))
    if manifest.get('schemaVersion') != old_schema:
        print('阻止自动回滚：数据库结构版本不同。先备份新版业务数据，再按有数据的恢复步骤人工处理。')
        return 1
    missing = []
    corrupt = []
    for name, meta in manifest.get('files', {}).items():
        file = root / name
        if not file.is_file():
            missing.append(name)
        elif sha(file) != meta.get('sha256'):
            corrupt.append(name)
    if missing or corrupt:
        print('核验失败，不要继续替换。缺失：', missing, '哈希不符：', corrupt)
        return 1
    print('备份及带外文件清单核验通过；这只证明随包内容一致，不能证明升级后写入的业务记录已恢复。')
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
