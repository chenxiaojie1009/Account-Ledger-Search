"""备份 / 还原（仅管理员）

备份采用后台异步任务：
- POST /api/backup/jobs 创建任务（已有运行中任务时复用它）
- GET  /api/backup/jobs/{id} 查询阶段 / 百分比 / 文件数 / 字节进度
- GET  /api/backup/jobs/{id}/download?key=... 用任务随机下载凭证直接下载 zip（可断点/流式落盘）
旧的同步接口 GET /api/backup 保留兼容。
"""
import base64
import io
import json
import os
import secrets
import threading
import time
import zipfile
from datetime import datetime
from pathlib import Path
from types import SimpleNamespace
from urllib.parse import quote

from fastapi import APIRouter, Depends, Request, Response
from fastapi.responses import FileResponse, JSONResponse
from sqlalchemy.orm import Session

from backend import config
from backend.audit import audit
from backend.database import get_db
from backend.deps import require_role
from backend.models import User
from backend.schemas import RestoreIn
from backend.security import client_ip
from backend.services import (
    build_backup, build_backup_file, get_catalog, get_label_config, restore_from_backup,
)

router = APIRouter(prefix="/api", tags=["backup"])

# 备份任务只保存在当前后端进程内（服务重启后历史任务丢失，但 data/backups 里的 zip 仍保留）
_JOBS = {}
_JOBS_LOCK = threading.Lock()
_JOBS_KEEP = 20
_BACKUP_FILES_KEEP = 3


def _mb(n: int) -> int:
    return int(round(n / 1048576.0))


def _backup_dir() -> Path:
    d = config.DATA_DIR / "backups"
    d.mkdir(parents=True, exist_ok=True)
    return d


def _public_job(job: dict) -> dict:
    state = job.get("state") or "queued"
    total = int(job.get("totalBytes") or 0)
    processed = int(job.get("processedBytes") or 0)
    if state == "done":
        percent = 100
    elif total > 0:
        percent = max(0, min(99, int(processed * 100 / total)))
    else:
        percent = 0
    finished = job.get("finishedAt") or time.time()
    url = ""
    if state == "done":
        url = "/api/backup/jobs/%s/download?key=%s" % (job["id"], job["downloadKey"])
    return {
        "ok": True,
        "id": job["id"],
        "state": state,
        "stage": job.get("stage") or "准备中…",
        "percent": percent,
        "doneFiles": int(job.get("doneFiles") or 0),
        "totalFiles": int(job.get("totalFiles") or 0),
        "processedBytes": processed,
        "totalBytes": total,
        "currentFile": job.get("currentFile") or "",
        "fileName": job.get("fileName") or "",
        "size": int(job.get("size") or 0),
        "elapsedSeconds": round(max(0.0, finished - job.get("startedAt", finished)), 1),
        "error": job.get("error") or "",
        "downloadUrl": url,
    }


def _prune_backup_files(keep_name: str):
    """只保留 data/backups 里最近 3 份成品备份，避免占满磁盘。"""
    try:
        d = _backup_dir()
        files = [p for p in d.glob("taizhang-backup-*.zip") if p.is_file()]
        files.sort(key=lambda p: p.stat().st_mtime, reverse=True)
        kept_others = 0
        for p in files:
            if p.name == keep_name:
                continue
            if kept_others < _BACKUP_FILES_KEEP - 1:
                kept_others += 1
                continue
            try:
                p.unlink()
            except OSError:
                pass
        # 清理超过 1 天的残留 .part 临时文件
        now = time.time()
        for p in d.glob("*.part"):
            try:
                if now - p.stat().st_mtime > 86400:
                    p.unlink()
            except OSError:
                pass
    except Exception:
        pass


def _run_backup_job(job_id: str):
    job = _JOBS.get(job_id)
    if not job:
        return
    db = None
    part = None
    final = None
    try:
        from backend.database import SessionLocal
        db = SessionLocal()
        bdir = _backup_dir()
        stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
        file_name = "taizhang-backup-%s-%s.zip" % (stamp, job_id[:4])
        final = bdir / file_name
        part = bdir / (file_name + ".part")
        with _JOBS_LOCK:
            job.update(state="running", stage="正在收集文件清单…", fileName=file_name,
                       path=str(final), startedAt=time.time())

        def progress(info):
            with _JOBS_LOCK:
                job.update(info)

        size = build_backup_file(db, part, progress)
        os.replace(part, final)
        part = None
        with _JOBS_LOCK:
            total = int(job.get("totalBytes") or 0)
            job.update(state="done", stage="备份已就绪", doneFiles=int(job.get("totalFiles") or 0),
                       processedBytes=total, currentFile="", size=size, finishedAt=time.time())
        _prune_backup_files(final.name)
    except Exception as e:
        try:
            if part is not None:
                Path(part).unlink(missing_ok=True)
        except Exception:
            pass
        with _JOBS_LOCK:
            job.update(state="failed", stage="备份失败", finishedAt=time.time(),
                       error="打包失败：%s" % (str(e)[:200] or "未知错误"))
    finally:
        if db is not None:
            try:
                db.close()
            except Exception:
                pass


@router.post("/backup/jobs")
def start_backup_job(request: Request, user: User = Depends(require_role("admin"))):
    """创建后台备份任务；若已有任务在运行则直接返回它（避免同时打包多份占磁盘）。"""
    now = time.time()
    with _JOBS_LOCK:
        for existing in sorted(_JOBS.values(), key=lambda j: j.get("createdAt", 0)):
            if existing.get("state") in ("queued", "running"):
                return _public_job(existing)
        # 清理过旧任务记录
        if len(_JOBS) >= _JOBS_KEEP:
            for jid in sorted([k for k, v in _JOBS.items() if v.get("state") not in ("queued", "running")],
                              key=lambda k: _JOBS[k].get("createdAt", 0))[:max(1, len(_JOBS) - _JOBS_KEEP + 1)]:
                _JOBS.pop(jid, None)
        job_id = secrets.token_hex(8)
        job = {
            "id": job_id,
            "state": "queued",
            "stage": "正在准备备份任务…",
            "doneFiles": 0,
            "totalFiles": 0,
            "processedBytes": 0,
            "totalBytes": 0,
            "currentFile": "",
            "fileName": "",
            "size": 0,
            "downloadKey": secrets.token_urlsafe(24),
            "createdAt": now,
            "startedAt": now,
            "finishedAt": None,
            "userId": user.id,
            "username": user.username or "",
            "ip": client_ip(request),
            "error": "",
        }
        _JOBS[job_id] = job
        result = _public_job(job)
    threading.Thread(target=_run_backup_job, args=(job_id,), daemon=True).start()
    return result


@router.get("/backup/jobs/{job_id}")
def backup_job_status(job_id: str, user: User = Depends(require_role("admin"))):
    job = _JOBS.get(job_id)
    if not job:
        return JSONResponse({"ok": False, "error": "备份任务不存在或后端服务已重启，请重新创建备份"}, status_code=404)
    return _public_job(job)


@router.get("/backup/jobs/{job_id}/download")
def download_backup_job(job_id: str, key: str = "", db: Session = Depends(get_db)):
    """凭任务随机下载凭证直接下载成品备份（浏览器可直接流式保存到磁盘）。"""
    job = _JOBS.get(job_id)
    if not job:
        return JSONResponse({"ok": False, "error": "备份任务不存在或后端服务已重启，请重新创建备份"}, status_code=404)
    if not key or not secrets.compare_digest(key, str(job.get("downloadKey") or "")):
        return JSONResponse({"ok": False, "error": "下载凭证无效"}, status_code=403)
    if job.get("state") != "done":
        return JSONResponse({"ok": False, "error": "备份尚未完成"}, status_code=409)
    p = Path(job.get("path") or "")
    if not p.is_file():
        return JSONResponse({"ok": False, "error": "备份文件已不存在（可能已被清理或服务已重启）"}, status_code=404)
    try:
        actor = db.get(User, job.get("userId")) or SimpleNamespace(id=job.get("userId"), username=job.get("username") or "")
        audit(db, actor, "backup_download",
              "下载全量备份 %s（%d MB，后台打包）" % (job.get("fileName", ""), _mb(p.stat().st_size)),
              job.get("ip") or "")
    except Exception:
        pass
    return FileResponse(p, media_type="application/zip", filename=job.get("fileName") or p.name,
                        headers={"Cache-Control": "no-store", "X-Content-Type-Options": "nosniff"})


def _apply_restore(db: Session, zf: zipfile.ZipFile, manifest: dict, user: User, ip: str) -> dict:
    """校验通过后执行还原，返回接口结果。user 在还原过程中可能被 expunge，先记下审计字段。"""
    uid, uname = user.id, user.username
    restore_from_backup(db, zf, manifest)
    audit(db, SimpleNamespace(id=uid, username=uname), "backup_restore", "从备份还原数据", ip)
    return {"ok": True, "cabinets": get_catalog(db), "labelConfig": get_label_config(db)}


def _check_zip(zf: zipfile.ZipFile) -> dict:
    """读取 catalog.json 并做基本校验，返回 manifest。"""
    infos = zf.infolist()
    if len(infos) > config.MAX_RESTORE_FILES + 10:
        raise ValueError("备份文件条目异常（%d 个）" % len(infos))
    unpacked = sum(i.file_size for i in infos)
    if unpacked > config.MAX_RESTORE_BYTES:
        raise ValueError("备份解压后过大（%d MB，上限 %d MB）" % (_mb(unpacked), _mb(config.MAX_RESTORE_BYTES)))
    manifest = json.loads(zf.read("catalog.json").decode("utf-8"))
    if not isinstance(manifest.get("cabinets"), list):
        raise ValueError("备份文件缺少目录数据")
    return manifest


@router.get("/backup")
def download_backup(request: Request, user: User = Depends(require_role("admin")),
                    db: Session = Depends(get_db)):
    """兼容旧页面的同步打包接口（大备份请使用 /api/backup/jobs 异步任务接口）。"""
    buf = build_backup(db)
    name = "taizhang-backup-" + datetime.now().strftime("%Y%m%d-%H%M%S") + ".zip"
    audit(db, user, "backup_download", "下载全量备份", client_ip(request))
    return Response(
        content=buf,
        media_type="application/zip",
        headers={
            "Content-Disposition": "attachment; filename*=UTF-8''" + quote(name),
            "Cache-Control": "no-store",
            "X-Content-Type-Options": "nosniff",
        },
    )


@router.post("/backup/restore-upload")
async def restore_upload(request: Request, user: User = Depends(require_role("admin")),
                         db: Session = Depends(get_db)):
    """直接上传 zip 文件还原（推荐）。

    不走 base64 + JSON：几百 MB 的备份转 base64 会变成更大的字符串，
    浏览器和服务端都容易内存不足，表现为“还原失败 / 备份无效”。
    这里把请求体按块落盘，再按普通 zip 处理。
    """
    tmp_dir = config.DATA_DIR / "tmp"
    tmp_dir.mkdir(parents=True, exist_ok=True)
    tmp_path = tmp_dir / ("restore-" + secrets.token_hex(8) + ".zip")
    total = 0
    try:
        with open(tmp_path, "wb") as fh:
            async for chunk in request.stream():
                if not chunk:
                    continue
                total += len(chunk)
                if total > config.MAX_RESTORE_BYTES:
                    return {"ok": False, "error": "备份文件过大（已超过 %d MB，可用环境变量 TZ_MAX_RESTORE_MB 调整）"
                            % _mb(config.MAX_RESTORE_BYTES)}
                fh.write(chunk)
        if total == 0:
            return {"ok": False, "error": "备份文件为空"}
        try:
            zf = zipfile.ZipFile(tmp_path)
        except zipfile.BadZipFile:
            return {"ok": False, "error": "备份文件无效：不是有效的 zip 文件（可能是下载不完整）"}
        with zf:
            try:
                manifest = _check_zip(zf)
            except ValueError as e:
                return {"ok": False, "error": "备份文件无效：" + str(e)}
            try:
                result = _apply_restore(db, zf, manifest, user, client_ip(request))
            except ValueError as e:
                return {"ok": False, "error": "还原失败：" + str(e)}
        return result
    finally:
        try:
            tmp_path.unlink()
        except OSError:
            pass


@router.post("/backup/restore")
def restore_backup(body: RestoreIn, request: Request, user: User = Depends(require_role("admin")),
                   db: Session = Depends(get_db)):
    """兼容旧版页面：base64 上传（大文件请用 /backup/restore-upload）。"""
    try:
        data = base64.b64decode(body.dataBase64)
    except Exception:
        return {"ok": False, "error": "备份文件解码失败"}
    if len(data) > config.MAX_RESTORE_BYTES:
        return {"ok": False, "error": "备份文件过大（%d MB，上限 %d MB）"
                % (_mb(len(data)), _mb(config.MAX_RESTORE_BYTES))}
    try:
        zf = zipfile.ZipFile(io.BytesIO(data))
        manifest = _check_zip(zf)
    except zipfile.BadZipFile:
        return {"ok": False, "error": "备份文件无效：不是有效的 zip 文件（可能是下载不完整）"}
    except Exception as e:
        return {"ok": False, "error": "备份文件无效：" + str(e)}
    try:
        return _apply_restore(db, zf, manifest, user, client_ip(request))
    except ValueError as e:
        return {"ok": False, "error": "还原失败：" + str(e)}
