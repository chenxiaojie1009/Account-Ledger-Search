"""停服备份前的写入门禁和恢复证明，供受控升级器调用。绝不会把快照写回新版已写入的库。"""
from __future__ import annotations
from pathlib import Path
import hashlib
import json
import sqlite3

from tools.upgrade_common import file_digest, hold_directories


def make_backup(db: Path, dest: Path):
    dest.parent.mkdir(parents=True,exist_ok=True)
    with sqlite3.connect(db,timeout=8) as src,sqlite3.connect(dest,timeout=8) as dst:
        src.backup(dst)
        if dst.execute('pragma quick_check').fetchone()[0]!='ok':raise ValueError('SQLite backup integrity failed')
    return file_digest(dest)


def probe_backup(db: Path):
    with sqlite3.connect(f'file:{db.as_posix()}?mode=ro',uri=True,timeout=5) as conn:
        return conn.execute('SELECT name FROM sqlite_master WHERE type=\'table\' AND name NOT LIKE \'sqlite_%\' ORDER BY name').fetchall()


def manual_recovery_choice(schema_old, schema_new, writes):
    if schema_old!=schema_new:return 'blocked_schema','数据库结构已改变，需先备份新版，再由操作员做迁移'
    if writes:return 'retain_new','新版已写入数据，将保留新版程序与数据；旧快照仅作留档'
    return 'program_only','未写入数据，可恢复旧程序和原数据'
