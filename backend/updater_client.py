"""与受信部署启动器通信；不接受来自 HTTP 的程序路径或管理凭据。"""
from __future__ import annotations
import base64
import hashlib
import hmac
import json
import os
import socket


def _frame_request(port, key, body, timeout):
    try:
        port = int(port)
    except (TypeError, ValueError):
        return {'ok': False, 'error': '升级控制端口无效'}
    if not 1 <= port <= 65535 or len(key or b'') < 16:
        return {'ok': False, 'error': '未被受管启动器托管'}
    try:
        payload = json.dumps(body, ensure_ascii=False, separators=(',', ':')).encode('utf-8')
        if len(payload) > 262144:
            return {'ok': False, 'error': '更新请求过大'}
        tag = hmac.new(key, payload, hashlib.sha256).digest()
        with socket.create_connection(('127.0.0.1', port), timeout=timeout) as s:
            s.settimeout(timeout)
            s.sendall(len(payload).to_bytes(4, 'little') + payload + tag)
            size = int.from_bytes(s.recv_exact(4), 'little') if hasattr(s, 'recv_exact') else None
            if size is None:
                head = bytearray()
                while len(head) < 4:
                    chunk = s.recv(4 - len(head))
                    if not chunk:
                        raise EOFError('控制进程没有响应')
                    head.extend(chunk)
                size = int.from_bytes(head, 'little')
            if size > 524288:
                raise ValueError('更新响应过大')
            data = bytearray()
            while len(data) < size:
                chunk = s.recv(size - len(data))
                if not chunk:
                    raise EOFError('更新响应不完整')
                data.extend(chunk)
            return json.loads(data.decode('utf-8'))
    except Exception:
        return {'ok': False, 'error': '升级控制进程未确认，状态未知，请刷新后检查'}


def request(body, timeout=4):
    port = os.environ.get('TZ_UPDATE_CONTROL_PORT')
    key64 = os.environ.get('TZ_UPDATE_CONTROL_KEY', '')
    try:
        key = bytes.fromhex(key64)
    except (ValueError, TypeError):
        key = b''
    result = _frame_request(port, key, body, timeout)
    return result if isinstance(result, dict) else {'ok': False, 'error': '无效的控制响应'}
