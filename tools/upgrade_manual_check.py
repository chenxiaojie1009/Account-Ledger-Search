"""检查手动升级方案的文件清单、备份和防覆盖门禁（不切换生产、不安装看门狗）。
这是纯函数/隔离数据实验；不宣称开放了网页实际安装。
"""
from __future__ import annotations
import hashlib
import json
from pathlib import Path
import sqlite3
import zipfile

from tools.upgrade_common import file_digest,hold_directories


def sqlite_generation(path: Path):
    """读取 SQLite 事务中提交的业务数据代次。读不到返回 None 而不是猜测。"""
    try:
        with sqlite3.connect(f'file:{path.as_posix()}?mode=ro',uri=True,timeout=2) as db:
            row=db.execute('SELECT generation FROM _ledger_write_generation_ WHERE k=1').fetchone()
            return None if row is None or row[0] is None else int(row[0])
    except sqlite3.Error:
        return None


def can_auto_rollback(*,old_schema,new_schema,boot_generation,current_generation):
    # 数据库代次未知或结构变更时不能假定换回旧程序能安全运行。
    if old_schema!=new_schema:return False,'数据格式不同'
    if current_generation is None or boot_generation is None:return False,'无法读取数据写入代次'
    if current_generation!=boot_generation:return False,'新版已写入数据，未自动恢复旧程序'
    return True,'尚无业务写入，可按已验证的旧程序清单恢复'
