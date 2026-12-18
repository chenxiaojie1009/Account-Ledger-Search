"""事务核心（由本地控制宿主调用，不对外监听）。恢复原则：未启动的健康切换失败只恢复程序，已经写入的数据不覆盖。"""
from __future__ import annotations
import hashlib
from pathlib import Path
import os
from urllib.error import HTTPError, URLError
from urllib.request import Request, ProxyHandler, build_opener
import secrets
import sqlite3
import time

from tools.upgrade_common import api_health, atomic_json, file_digest, hold_directories, manifest_snapshot, read_json, stop_pid

ISOLATED = {}

def health_state():
    return dict(ISOLATED)

def write_state(state_file: Path, **update):
    state = read_json(state_file)
    state.update(update)
    atomic_json(state_file, state)
    return state


def wait_health(port: int, token: str, expected_version: str, child=None, limit: float = 45):
    deadline = time.monotonic() + limit
    while time.monotonic() < deadline:
        if child is not None and child.poll() is not None:
            return {}
        result = api_health(port, expected_token=token)
        if result.get('ok') and result.get('version') == expected_version and result.get('managed') and not result.get('probe'):
            if child is None or result.get('pid') == child.pid:
                return result
        time.sleep(.25)
    return {}


def check_health_token(port: int, token: str, expected_version: str):
    health = api_health(port, expected_token=token)
    return bool(health.get('ok') and health.get('managed') and health.get('version') == expected_version and health.get('identity') == token)


def write_test_marker(path: Path, kind: str):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(kind, encoding='utf-8')


def rollback_program_only(port: int, state_file: Path, spawn, stop, backup_dir: Path):
    state = read_json(state_file)
    if state.get('writeGeneration', 0) > state.get('bootGeneration', 0):
        write_state(state_file, rollbackBlocked='新版已写入业务数据，禁止自动恢复旧库')
        return False, '新版已写入业务数据，禁止自动恢复旧库'
    if state.get('schemaVersion', '1') != state.get('previousSchemaVersion', '1'):
        return False, '数据结构已变化，只能由受控恢复工具处理'
    try:
        with hold_directories(Path(state['root'])):
            stop()
            # 事务锁保证无人可以同时启动旧版；文件写回前先验证备份，避免半截程序恢复。
            for name, expected in state.get('backupHash', {}).items():
                backup = backup_dir / name
                if file_digest(backup) != expected:
                    raise ValueError('备份校验失败')
            exe = Path(state['root']) / 'update-launcher.exe'
            current = read_json(state_file)
            token = secrets.token_hex(16)
            write_state(state_file, token=token)
            spawn(Path(state['previousExecutable']), current.get('previousMode', 'managed'), extra={'TZ_LAUNCH_NONCE': token})
            result = wait_health(port, token, state.get('previousVersion', ''))
            if not result:
                write_state(state_file, status='rollback_failed', rollbackMessage='旧版本恢复后仍未通过健康检查')
                return False, '旧版本恢复后仍未通过健康检查'
            write_state(state_file, version=state.get('previousVersion', ''), status='rolled_back', rollbackMessage='已恢复上一版本')
            return True, '已恢复上一版本'
    except Exception as exc:
        write_state(state_file, status='rollback_failed', rollbackMessage=str(exc))
        return False, str(exc)
