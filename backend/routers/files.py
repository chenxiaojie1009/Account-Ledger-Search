"""文件：列表 / 上传 / 下载（短时效票据） / 加水印预览 / 文本预览 / 删除"""
import base64
import html as _html
import io
import re
import time
import uuid
import zipfile
from datetime import datetime
from pathlib import Path
from urllib.parse import quote

from fastapi import APIRouter, Depends, Query, Request
from fastapi.responses import FileResponse, JSONResponse, Response
from sqlalchemy.orm import Session

from backend import config, office_text
from backend.audit import audit
from backend.database import get_db
from backend.deps import get_active_context, require_role
from backend.models import File, User
from backend.schemas import UploadIn
from backend.security import (
    can_download_files, clean_filename, client_ip, extension_blocked,
    make_file_ticket, normalize_mime, sanitize_extension, verify_file_ticket,
)
from backend.services import ensure_box, unlink_file, validate_position

router = APIRouter(prefix="/api/files", tags=["files"])

# 允许以内联方式直接展示的 MIME（其余一律附件下载，防存储型 XSS）
_INLINE_MIME = {
    "image/png", "image/jpeg", "image/gif", "image/webp", "image/bmp",
    "application/pdf", "text/plain", "text/csv", "text/markdown", "application/json",
}

_SAFE_MIME = {
    "image/png", "image/jpeg", "image/gif", "image/webp", "image/bmp",
    "application/pdf", "text/plain", "text/csv", "text/markdown", "application/json",
    "application/vnd.ms-excel", "application/msword", "application/vnd.ms-powerpoint",
    "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
    "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
    "application/vnd.openxmlformats-officedocument.presentationml.presentation",
    "application/zip", "application/x-rar", "application/x-7z-compressed",
    "application/octet-stream",
}


def _is_image(f: File) -> bool:
    return (f.mime or "").startswith("image/") and f.mime != "image/svg+xml"


def _is_pdf(f: File) -> bool:
    return f.mime == "application/pdf" or Path(f.original_name).suffix.lower() == ".pdf"


def _clean_rel_path(raw, max_len: int = 512) -> str:
    """规范化上传文件夹时带来的相对路径：丢弃空段 / . / ..，去掉非法字符。"""
    text = (raw or "").replace("\\", "/")
    parts = []
    for seg in text.split("/"):
        seg = seg.strip()
        if not seg or seg in (".", ".."):
            continue
        seg = "".join(ch for ch in seg if ord(ch) >= 32 and ch not in '<>:"|?*')
        if seg:
            parts.append(seg)
    out = "/".join(parts)
    if len(out) > max_len:
        out = out[-max_len:]
    return out


def _file_urls(f: File, ctx, request: Request) -> dict:
    base = str(request.base_url).rstrip("/")
    ticket = make_file_ticket(ctx.user, ctx.jti, f.id)
    t = quote(ticket, safe="")
    name = quote(f.original_name, safe="")
    dl = f"{base}/api/files/{f.id}/download?ticket={t}&name={name}"
    text = f"{base}/api/files/{f.id}/text?ticket={t}"
    if _is_image(f) or _is_pdf(f):
        preview = f"{base}/api/files/{f.id}/preview?ticket={t}&page=1"
    else:
        preview = f"{dl}&download=0"
    return {"url": dl, "previewUrl": preview, "textUrl": text, "downloadable": can_download_files(ctx.user)}


def _file_out(f: File, ctx, request: Request) -> dict:
    urls = _file_urls(f, ctx, request)
    return {
        "id": f.id,
        "cabinetId": f.box_cabinet_id,
        "shelf": f.box_shelf,
        "slot": f.box_slot,
        "originalName": f.original_name,
        "relativePath": f.relative_path or "",
        "mime": f.mime,
        "size": f.size,
        "createdAt": f.created_at.strftime("%Y-%m-%d %H:%M:%S") if f.created_at else "",
        "url": urls["url"],
        "previewUrl": urls["previewUrl"],
        "textUrl": urls["textUrl"],
        "downloadable": urls["downloadable"],
    }


@router.get("")
def list_files(request: Request, cabinetId: int = Query(...), shelf: int = Query(...),
               slot: int = Query(...), ctx=Depends(get_active_context), db: Session = Depends(get_db)):
    err = validate_position(db, cabinetId, shelf, slot)
    if err:
        return {"ok": False, "error": err}
    rows = db.query(File).filter_by(box_cabinet_id=cabinetId, box_shelf=shelf, box_slot=slot).order_by(File.id).all()
    return {"ok": True, "files": [_file_out(f, ctx, request) for f in rows]}


@router.post("")
def upload_file(request: Request, body: UploadIn, user: User = Depends(require_role("editor")),
                ctx=Depends(get_active_context), db: Session = Depends(get_db)):
    err = validate_position(db, body.cabinetId, body.shelf, body.slot)
    if err:
        return {"ok": False, "error": err}
    try:
        data = base64.b64decode(body.dataBase64)
    except Exception:
        return {"ok": False, "error": "文件内容解码失败"}
    if len(data) > config.MAX_UPLOAD_JSON_BYTES:
        return {"ok": False, "error": "文件过大（JSON 接口上限 %d MB，请用新版后台的流式上传）"
                                       % (config.MAX_UPLOAD_JSON_BYTES // 1048576)}
    if len(data) == 0:
        return {"ok": False, "error": "文件为空"}
    clean = clean_filename(body.filename)
    if extension_blocked(clean):
        return {"ok": False, "error": "该文件类型禁止上传（防脚本/网页等危险文件）"}
    ext = sanitize_extension(clean)
    stored = f"{int(__import__('time').time() * 1000)}-{uuid.uuid4().hex[:12]}{ext}"
    (config.UPLOAD_DIR / stored).write_bytes(data)
    # 上传文件夹时保留相对路径（末尾必须与文件名一致，否则以文件名为准）
    rel = _clean_rel_path(getattr(body, "relativePath", "") or "")
    if rel and rel.split("/")[-1] != clean:
        rel = (rel.rsplit("/", 1)[0] + "/" + clean) if "/" in rel else ""
    ensure_box(db, body.cabinetId, body.shelf, body.slot)
    f = File(
        box_cabinet_id=body.cabinetId,
        box_shelf=body.shelf,
        box_slot=body.slot,
        original_name=clean,
        relative_path=rel,
        stored_name=stored,
        mime=normalize_mime(body.mime, clean),
        size=len(data),
        uploaded_by=user.id,
    )
    db.add(f)
    db.commit()
    audit(db, user, "file_upload", f"上传 {clean}（{len(data)} 字节）到 {body.cabinetId + 1}号柜", client_ip(request))
    return {"ok": True, "file": _file_out(f, ctx, request)}


@router.get("/limits")
def upload_limits(ctx=Depends(get_active_context)):
    """上传限制（后台页据此提前拦截超大文件，避免白传一遍）"""
    return {
        "ok": True,
        "maxUploadBytes": config.MAX_UPLOAD_BYTES,
        "maxUploadMB": config.MAX_UPLOAD_BYTES // 1048576,
        "maxJsonUploadMB": config.MAX_UPLOAD_JSON_BYTES // 1048576,
    }


@router.post("/raw")
async def upload_file_raw(request: Request,
                          cabinetId: int = Query(...), shelf: int = Query(...), slot: int = Query(...),
                          name: str = Query(...), rel: str = Query(default=""), mime: str = Query(default=""),
                          user: User = Depends(require_role("editor")),
                          ctx=Depends(get_active_context), db: Session = Depends(get_db)):
    """大文件上传：请求体就是文件原始字节（流式，不整包进内存）。

    相比 base64(JSON) 接口：不膨胀 4/3、不整包进内存；默认上限 1024 MiB。
    浏览器后台页默认走这里；旧接口保留给其它客户端。
    """
    err = validate_position(db, cabinetId, shelf, slot)
    if err:
        return {"ok": False, "error": err}
    clean = clean_filename(name)
    if extension_blocked(clean):
        return {"ok": False, "error": "该文件类型禁止上传（防脚本/网页等危险文件）"}
    ext = sanitize_extension(clean)
    stored = f"{int(time.time() * 1000)}-{uuid.uuid4().hex[:12]}{ext}"
    target = config.UPLOAD_DIR / stored
    part = config.UPLOAD_DIR / (stored + ".part")
    limit = config.MAX_UPLOAD_BYTES
    total = 0
    over = False
    fh = None
    try:
        fh = part.open("wb")
        async for chunk in request.stream():
            if not chunk:
                continue
            total += len(chunk)
            if total > limit:
                # 先停止落盘，避免无效的大文件占满磁盘。
                over = True
                break
            if fh is not None:
                fh.write(chunk)
    except Exception:
        try:
            if fh is not None:
                fh.close()
            part.unlink(missing_ok=True)
        except Exception:
            pass
        return {"ok": False, "error": "文件写入失败"}
    finally:
        if fh is not None:
            try:
                fh.close()
            except Exception:
                pass
    if over:
        part.unlink(missing_ok=True)
        # 超限即停写并清理 .part；不先读完后续数据再报错。
        # 关闭该连接后，服务器也不会继续接收放弃的请求体。
        return Response(status_code=413)
    if total == 0:
        part.unlink(missing_ok=True)
        return {"ok": False, "error": "文件为空（可能没有选中文件或读取失败）"}
    try:
        part.replace(target)
    except Exception:
        part.unlink(missing_ok=True)
        return {"ok": False, "error": "文件保存失败"}
    relp = _clean_rel_path(rel)
    if relp and relp.split("/")[-1] != clean:
        relp = (relp.rsplit("/", 1)[0] + "/" + clean) if "/" in relp else ""
    ensure_box(db, cabinetId, shelf, slot)
    f = File(
        box_cabinet_id=cabinetId,
        box_shelf=shelf,
        box_slot=slot,
        original_name=clean,
        relative_path=relp,
        stored_name=stored,
        mime=normalize_mime(mime, clean),
        size=total,
        uploaded_by=user.id,
    )
    db.add(f)
    db.commit()
    audit(db, user, "file_upload", f"上传 {clean}（{total} 字节）到 {cabinetId + 1}号柜", client_ip(request))
    return {"ok": True, "file": _file_out(f, ctx, request)}


def _resolve_file(db: Session, ticket: str):
    """校验票据并返回 (user, file)；失败返回错误响应"""
    if not ticket:
        return None, {"ok": False, "error": "缺少访问票据"}
    got = verify_file_ticket(db, ticket)
    if not got:
        return None, {"ok": False, "error": "访问票据无效或已过期，请刷新后重试"}
    user, _sess, file_id = got
    f = db.get(File, file_id)
    if not f:
        return None, {"ok": False, "error": "文件不存在"}
    return (user, f), None


@router.get("/{file_id}/download")
def download_file(request: Request, file_id: int, ticket: str = Query(default=""),
                  download: str = Query(default="1"), db: Session = Depends(get_db)):
    resolved, err_resp = _resolve_file(db, ticket)
    if err_resp:
        return err_resp
    user, f = resolved
    mode = "preview" if download == "0" else "download"
    if mode == "download" and not can_download_files(user):
        return {"ok": False, "error": "只读用户仅可预览，不能下载原始文件"}
    p = config.UPLOAD_DIR / f.stored_name
    if not p.exists():
        return {"ok": False, "error": "文件不存在"}
    ip = client_ip(request)
    if mode == "preview":
        audit(db, user, "file_view", f"预览 {f.original_name}（{f.id}）", ip)
        disposition = "inline"
        media_type = f.mime if f.mime in _INLINE_MIME else "application/octet-stream"
    else:
        audit(db, user, "file_download", f"下载 {f.original_name}（{f.id}）", ip)
        disposition = "attachment"
        media_type = f.mime if f.mime in _SAFE_MIME else "application/octet-stream"
    headers = {
        "Content-Disposition": f"{disposition}; filename*=UTF-8''{quote(f.original_name)}",
        "Cache-Control": "no-store",
        "X-Content-Type-Options": "nosniff",
    }
    return FileResponse(p, media_type=media_type, headers=headers)


@router.get("/{file_id}/preview")
def preview_file(request: Request, file_id: int, page: int = Query(default=1),
                 ticket: str = Query(default=""), db: Session = Depends(get_db)):
    resolved, err_resp = _resolve_file(db, ticket)
    if err_resp:
        return err_resp
    user, f = resolved
    p = config.UPLOAD_DIR / f.stored_name
    if not p.exists():
        return {"ok": False, "error": "文件不存在"}
    if not (_is_image(f) or _is_pdf(f)):
        return {"ok": False, "error": "仅支持图片 / PDF 在线预览"}
    try:
        import fitz
    except Exception:
        return {"ok": False, "error": "服务器缺少预览组件"}
    try:
        data = _watermark_render(f, p, page, user)
    except Exception:
        return {"ok": False, "error": "预览渲染失败"}
    audit(db, user, "file_view", f"预览 {f.original_name}（{f.id}）第{page}页", client_ip(request))
    return Response(content=data, media_type="image/png",
                    headers={"Cache-Control": "no-store", "X-Content-Type-Options": "nosniff"})


def _extract_docx_text(data: bytes) -> str:
    """从 .docx（OOXML/ZIP）的 word/document.xml 抽正文文字。"""
    with zipfile.ZipFile(io.BytesIO(data)) as z:
        name = next((n for n in z.namelist() if n.lower() == "word/document.xml"), None)
        if not name:
            raise ValueError("不是 Word 文档（缺少 word/document.xml）")
        if z.getinfo(name).file_size > 16 * 1024 * 1024:
            raise ValueError("文档内容过大")
        xml = z.read(name).decode("utf-8", "ignore")
    xml = re.sub(r"</w:p>", "\n", xml)
    xml = re.sub(r"<w:br[^>]*/>", "\n", xml)
    xml = re.sub(r"<w:tab[^>]*/>", "\t", xml)
    xml = re.sub(r"</w:tc>", "\t", xml)
    text = _html.unescape(re.sub(r"<[^>]+>", "", xml))
    out = []
    blank = 0
    for ln in (l.rstrip() for l in text.split("\n")):
        if ln.strip():
            blank = 0
            out.append(ln)
        else:
            blank += 1
            if blank <= 1:
                out.append("")
    return "\n".join(out).strip()


@router.get("/{file_id}/text")
def preview_text(request: Request, file_id: int, ticket: str = Query(default=""),
                 db: Session = Depends(get_db)):
    """在线预览用的「文字版」抽取（按真实格式分别处理 Word / Excel / PPT / 文本）。

    图片 / PDF 仍走 /preview 的水印图；后台管理页与三维前端弹窗会优先使用
    客户端组件渲染表格/文档，本接口作为统一文字版兜底与旧版 .doc 解析。
    """
    resolved, err_resp = _resolve_file(db, ticket)
    if err_resp:
        return err_resp
    user, f = resolved
    p = config.UPLOAD_DIR / f.stored_name
    if not p.exists():
        return {"ok": False, "error": "文件不存在"}
    try:
        data = p.read_bytes()
    except Exception:
        return {"ok": False, "error": "文件读取失败"}
    kind = office_text.sniff(data)
    ext = Path(f.original_name).suffix.lower()
    note = ""
    if kind == "docx":
        try:
            text = _extract_docx_text(data)
        except Exception as e:
            return {"ok": False, "error": "该 Word 文件无法解析（可能已加密或格式损坏）：%s" % (e,)}
        out_kind = "docx"
        note = "Word 在线预览为纯文字内容，排版与图片请下载查看"
    elif kind == "xlsx":
        try:
            text = office_text.extract_xlsx_text(data)
        except Exception as e:
            return {"ok": False, "error": "该 Excel 文件无法解析（可能已加密或格式损坏）：%s" % (e,)}
        out_kind = "xlsx"
        note = "Excel 文字预览最多显示前 5 张工作表、每张前 500 行"
    elif kind == "pptx":
        try:
            text = office_text.extract_pptx_text(data)
        except Exception as e:
            return {"ok": False, "error": "该 PPT 文件无法解析（可能已加密或格式损坏）：%s" % (e,)}
        out_kind = "pptx"
        note = "PPT 在线预览仅显示每页文字内容（最多前 100 页），版式与图片请下载查看"
    elif kind == "doc":
        try:
            text = office_text.extract_doc_text(data)
        except Exception as e:
            return {"ok": False, "error": "该 .doc 文件无法解析（可能已加密或格式损坏）：%s" % (e,)}
        out_kind = "doc"
        note = "旧版 .doc 在线预览为纯文字内容，排版与图片请下载查看"
    elif kind == "xls":
        return {"ok": False, "error": "旧版 .xls 文件暂不支持在线文字预览，请下载查看，或用 Office 另存为 .xlsx 后重新上传"}
    elif kind == "ppt":
        return {"ok": False, "error": "旧版 .ppt 文件暂不支持在线预览，请下载查看，或用 Office 另存为 .pptx 后重新上传"}
    elif kind == "pdf":
        return {"ok": False, "error": "PDF 请使用图片水印预览"}
    elif kind == "zip":
        return {"ok": False, "error": "该 ZIP 压缩包暂不支持在线预览，请下载查看"}
    elif ext in (".txt", ".md", ".csv", ".tsv", ".json", ".log", ".ini", ".yaml", ".yml", ".sql") or (f.mime or "").startswith("text/"):
        try:
            text = data.decode("utf-8")
        except UnicodeDecodeError:
            try:
                text = data.decode("gbk")
            except UnicodeDecodeError:
                text = data.decode("utf-8", "replace")
        out_kind = "text"
    else:
        return {"ok": False, "error": "该格式暂不支持文字预览，请下载查看"}
    truncated = len(text) > office_text.MAX_TEXT_CHARS
    if truncated:
        text = text[: office_text.MAX_TEXT_CHARS]
    audit(db, user, "file_view", f"预览 {f.original_name}（{f.id}）", client_ip(request))
    return {"ok": True, "kind": out_kind, "text": text, "note": note, "truncated": truncated}


def _watermark_render(f: File, p: Path, page: int, user: User) -> bytes:
    import fitz
    who = (user.display_name or user.username) or "未知用户"
    stamp = f"内部资料 · {who} · {datetime.now().strftime('%Y-%m-%d %H:%M')}"
    if _is_pdf(f):
        doc = fitz.open(str(p))
        if page < 1:
            page = 1
        if page > doc.page_count:
            page = doc.page_count
        pg = doc.load_page(page - 1)
        _stamp_page(pg, stamp)
        pix = pg.get_pixmap(matrix=fitz.Matrix(1.5, 1.5))
        data = pix.tobytes("png")
        doc.close()
        return data
    # 图片：转成 PDF 页后统一加水印
    pix0 = fitz.Pixmap(str(p))
    doc = fitz.open()
    pg = doc.new_page(width=pix0.width, height=pix0.height)
    pg.insert_image(pg.rect, filename=str(p))
    _stamp_page(pg, stamp)
    pix = pg.get_pixmap(matrix=fitz.Matrix(1.0, 1.0))
    data = pix.tobytes("png")
    doc.close()
    return data


def _stamp_page(pg, stamp: str):
    """在页面底部与中央斜向压上“内部资料”水印"""
    import math
    rect = pg.rect
    try:
        pg.insert_text((36, rect.height - 36), stamp, fontsize=14,
                       color=(0.62, 0.62, 0.62), fontname="china-s")
        # 中央斜向水印：PyMuPDF 的 insert_text 的 rotate 参数只接受 0/90/180/270，
        # 传 45 会抛 ValueError('bad rotate value')，导致整段水印退化为英文；
        # 改用 morph（旋转矩阵）实现真正的 45° 斜向压印。
        rad = math.radians(45)
        rot = fitz.Matrix(math.cos(rad), math.sin(rad), -math.sin(rad), math.cos(rad), 0, 0)
        pg.insert_text((rect.width / 2 - 180, rect.height / 2), stamp, fontsize=18,
                       color=(0.75, 0.75, 0.75), fontname="china-s",
                       morph=(fitz.Point(rect.width / 2, rect.height / 2), rot))
    except Exception:
        # 兜底（如极旧版 PyMuPDF 或打包环境不支持 morph 时）：
        # 底部仍压中文水印，并在页面中部叠一行横向中文水印，保证“内部资料”可见。
        try:
            pg.insert_text((36, rect.height - 36), stamp, fontsize=14,
                           color=(0.62, 0.62, 0.62), fontname="china-s")
            pg.insert_text((rect.width / 2 - 150, rect.height / 2), stamp, fontsize=16,
                           color=(0.75, 0.75, 0.75), fontname="china-s")
        except Exception:
            pg.insert_text((36, rect.height - 36), "INTERNAL USE ONLY", fontsize=14, color=(0.62, 0.62, 0.62))


@router.get("/{file_id}/pdf-info")
def pdf_info(file_id: int, ticket: str = Query(default=""), db: Session = Depends(get_db)):
    resolved, err_resp = _resolve_file(db, ticket)
    if err_resp:
        return err_resp
    _user, f = resolved
    if not _is_pdf(f):
        return {"ok": False, "error": "仅支持 PDF"}
    p = config.UPLOAD_DIR / f.stored_name
    if not p.exists():
        return {"ok": False, "error": "文件不存在"}
    try:
        import fitz
        doc = fitz.open(str(p))
        count = doc.page_count
        doc.close()
        return {"ok": True, "pageCount": count}
    except Exception:
        return {"ok": False, "error": "PDF 读取失败"}


@router.delete("/{file_id}")
def delete_file(file_id: int, request: Request, user: User = Depends(require_role("editor")),
                db: Session = Depends(get_db)):
    f = db.get(File, file_id)
    if not f:
        return {"ok": False, "error": "文件不存在"}
    name = f.original_name
    unlink_file(f)
    db.delete(f)
    db.commit()
    audit(db, user, "file_delete", f"删除 {name}（{file_id}）", client_ip(request))
    return {"ok": True}
