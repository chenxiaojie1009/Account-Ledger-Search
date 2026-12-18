"""受信升级控制进程所用的本机认证通道。网页无权限指定命令或程序路径。"""
from __future__ import annotations
import hashlib
import hmac
import json
from pathlib import Path
import socket

from tools.upgrade_common import receive


def serve(listener: socket.socket, root: Path, port: int, key: bytes):
    from tools.upgrade_engine import Engine
    try:
        engine = Engine(root, port, key)
        engine.boot()
        while True:
            client, _ = listener.accept()
            with client:
                client.settimeout(5)
                try:
                    size = int.from_bytes(receive(client, 4), 'little')
                    if not 2 <= size <= 262144:
                        raise ValueError('控制请求大小无效')
                    body = receive(client, size)
                    tag = receive(client, 32)
                    if not hmac.compare_digest(tag, hmac.new(key, body, hashlib.sha256).digest()):
                        raise ValueError('控制请求来源或签名不正确')
                    reply = engine.dispatch(json.loads(body))
                except Exception as exc:
                    reply = {'ok': False, 'error': str(exc)[:160]}
                data = json.dumps(reply, ensure_ascii=False).encode('utf-8')
                client.sendall(len(data).to_bytes(4, 'little') + data)
    except Exception:
        from tools.upgrade_engine import log_error
        log_error(root)
