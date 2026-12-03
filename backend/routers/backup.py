"""备份 / 还原（仅管理员）"""
import base64
import io
import json
import secrets
import zipfile
from datetime import datetime
from types import SimpleNamespace
from urllib.parse import quote

from fastapi import APIRouter, Depends, Request, Response
from sqlalchemy.orm import Session

from backend import config
from backend.audit import audit
from backend.database import get_db
from backend.deps import require_role
from backend.models import User
from backend.schemas import RestoreIn
from backend.security import client_ip
from backend.services import build_backup, get_catalog, get_label_config, restore_from_backup

router = APIRouter(prefix="/api", tags=["backup"])


def _mb(n: int) -> int:
    return int(round(n / 1048576.0))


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