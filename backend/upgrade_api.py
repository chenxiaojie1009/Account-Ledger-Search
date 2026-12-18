"""仅由受信本机启动器挂载的更新协议：提交单个带哈希的包，禁止网页指定程序路径、PID 或回滚命令。"""
from __future__ import annotations
import hashlib
import hmac
import json
import re
import secrets
import threading
from pathlib import Path

from fastapi import APIRouter, Depends, Request
from fastapi.responses import JSONResponse
from sqlalchemy.orm import Session

from backend import config
from backend.audit import audit
from backend.database import get_db
from backend.deps import get_active_user
from backend.models import User
from backend.security import client_ip

router = APIRouter(prefix='/api/updates', tags=['updates'])
_MUTEX = threading.Lock()


def _local(request, user):
    return (user.role == 'admin' and client_ip(request) == '127.0.0.1'
            and request.headers.get('origin', '').rstrip('/') == str(request.base_url).rstrip('/')
            and bool(getattr(request.app.state, 'managed_update', False)))


def _channel(message):
    from backend import updater_client
    return updater_client.request(message)


@router.get('')
def state(request: Request, user: User = Depends(get_active_user)):
    managed = (request.app.state.managed_update if hasattr(request.app.state, 'managed_update') else False)
    if not _local(request, user):
        return {'ok': True, 'version': request.app.version, 'canUpdate': False,
                'error': '升级仅允许受管部署的服务器本机管理员操作', 'local': client_ip(request) == '127.0.0.1',
                'job': None, 'lastUpdate': None}
    try:
        answer = _channel({'action': 'status'})
        if not answer.get('ok'):
            raise ValueError(answer.get('error') or '控制进程未确认')
        return {'ok': True, 'version': answer.get('version', request.app.version),
                'canUpdate': bool(answer.get('canUpdate')), 'local': True,
                'job': answer.get('job'), 'lastUpdate': answer.get('lastUpdate'), 'error': answer.get('error')}
    except Exception:
        return {'ok': True, 'version': request.app.version, 'canUpdate': False,
                'local': True, 'job': None, 'lastUpdate': None, 'error': '暂时无法确认升级控制进程状态，未接收升级包'}


@router.post('/upload')
async def upload(request: Request, version: str = '', sha256: str = '', user: User = Depends(get_active_user), db: Session = Depends(get_db)):
    if not _local(request, user):
        return JSONResponse({'ok': False, 'installed': False, 'error': '未开启受信本机升级，拒绝上传'}, status_code=403)
    version = version.strip()
    if not re.fullmatch(r'\d+\.\d+\.\d+(?:-[0-9A-Za-z.-]+)?', version) or not re.fullmatch(r'[a-f0-9]{64}', sha256):
        return JSONResponse({'ok': False, 'installed': False, 'error': '版本号或升级包校验值无效'}, status_code=400)
    if not _MUTEX.acquire(blocking=False):
        return JSONResponse({'ok': False, 'installed': False, 'error': '正在处理其他更新'}, status_code=409)
    marker = None
    try:
        status = _channel({'action': 'status'})
        job = status.get('job') or {}
        if not status.get('ok') or job.get('state') not in ('verified', 'failed', None, 'rolled_back', 'idle', 'cancelled', 'rollback_failed') or status.get('active'):
            return JSONResponse({'ok': False, 'installed': False, 'error': '升级状态未就绪，未上传'}, status_code=409)
        ticket = secrets.token_hex(16)
        work = Path(config.DATA_DIR) / 'updates' / 'incoming'
        work.mkdir(parents=True, exist_ok=True)
        marker = work / (ticket + '.part')
        file = work / (ticket + '.bin')
        digest = hashlib.sha256()
        size = 0
        limit = int(getattr(config, 'MAX_UPDATE_BYTES', 256 * 1024 * 1024))
        with marker.open('xb') as f:
            async for chunk in request.stream():
                if not chunk:
                    continue
                size += len(chunk)
                if size > limit:
                    return JSONResponse({'ok': False, 'installed': False, 'error': '升级包超过服务器上限'}, status_code=413)
                digest.update(chunk)
                f.write(chunk)
            f.flush()
            import os
            os.fsync(f.fileno())
        if not size or not hmac.compare_digest(digest.hexdigest(), sha256):
            return JSONResponse({'ok': False, 'installed': False, 'error': '上传内容与声明的 SHA-256 不符'}, status_code=400)
        marker.replace(file)
        marker = None
        try:
            result = _channel({'action': 'install', 'ticket': ticket, 'version': version, 'sha256': sha256, 'size': size})
        except Exception:
            result = {'ok': False, 'installed': False, 'error': '连接中断：安装可能已开始，请刷新状态，不要重复上传'}
        accepted = bool(result.get('ok'))
        if accepted:
            audit(db, user, 'backend_update',
                  detail=f'提交本机升级 {version}，{size} 字节，{sha256[:12]}', ip=client_ip(request))
        return {'ok': accepted, 'installed': bool(result.get('installed', False)), 'accepted': accepted,
                'version': version, 'job': result.get('job'), 'error': None if accepted else (result.get('error') or '安装未获确认')}
    finally:
        if marker is not None:
            marker.unlink(missing_ok=True)
        _MUTEX.release()
