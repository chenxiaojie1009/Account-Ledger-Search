"""操作审计查询（仅管理员）：支持时间、用户、操作类型、IP、关键词筛选与分页。"""
from datetime import datetime, timedelta, timezone

from fastapi import APIRouter, Depends, Query
from sqlalchemy import or_
from sqlalchemy.orm import Session

from backend.database import get_db
from backend.deps import require_role
from backend.models import AuditLog, User

router = APIRouter(prefix="/api", tags=["audit"])

# 数据库存的是 UTC 时间；界面按北京时间（UTC+8）展示和筛选，避免用户看到的日志时间偏早 8 小时。
LOCAL_TZ = timezone(timedelta(hours=8))


def _parse_date_bound(value: str, is_end: bool):
    """把 HTML date input 的 YYYY-MM-DD（北京时间）转成数据库使用的 UTC naive 时间边界。"""
    text = (value or "").strip()
    if not text:
        return None
    for fmt, add_day in (("%Y-%m-%d", is_end), ("%Y-%m-%d %H:%M:%S", False)):
        try:
            dt = datetime.strptime(text, fmt)
        except ValueError:
            continue
        if add_day:
            dt = dt + timedelta(days=1)
        return (dt - timedelta(hours=8))
    raise ValueError("日期格式应为 YYYY-MM-DD")


def _escape_like(text: str) -> str:
    return text.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")


@router.get("/audit")
def list_audit(limit: int = Query(default=300, ge=1, le=1000),
               offset: int = Query(default=0, ge=0),
               q: str = Query(default=""),
               username: str = Query(default=""),
               action: str = Query(default=""),
               ip: str = Query(default=""),
               start: str = Query(default=""),
               end: str = Query(default=""),
               user: User = Depends(require_role("admin")), db: Session = Depends(get_db)):
    query = db.query(AuditLog)
    try:
        start_dt = _parse_date_bound(start, False)
        end_dt = _parse_date_bound(end, True)
    except ValueError as e:
        return {"ok": False, "error": str(e)}
    if start_dt is not None:
        query = query.filter(AuditLog.time >= start_dt)
    if end_dt is not None:
        query = query.filter(AuditLog.time < end_dt)
    if action.strip():
        query = query.filter(AuditLog.action == action.strip())
    if username.strip():
        query = query.filter(AuditLog.username == username.strip())
    if ip.strip():
        query = query.filter(AuditLog.ip.ilike("%" + _escape_like(ip.strip()) + "%", escape="\\"))
    keyword = q.strip()
    if keyword:
        like = "%" + _escape_like(keyword) + "%"
        query = query.filter(or_(
            AuditLog.detail.ilike(like, escape="\\"),
            AuditLog.username.ilike(like, escape="\\"),
            AuditLog.ip.ilike(like, escape="\\"),
            AuditLog.action.ilike(like, escape="\\"),
        ))
    total = query.count()
    rows = query.order_by(AuditLog.id.desc()).offset(offset).limit(limit).all()
    logs = []
    for r in rows:
        local = (r.time.replace(tzinfo=timezone.utc).astimezone(LOCAL_TZ)
                 if r.time else None)
        logs.append({
            "id": r.id,
            "time": local.strftime("%Y-%m-%d %H:%M:%S") if local else "",
            "username": r.username,
            "action": r.action,
            "detail": r.detail,
            "ip": r.ip,
        })
    # 筛选项候选：始终返回全部出现过的用户与操作类型，便于下拉框稳定展示。
    users = [x[0] for x in db.query(AuditLog.username).distinct().order_by(AuditLog.username).all() if x[0]]
    actions = [x[0] for x in db.query(AuditLog.action).distinct().order_by(AuditLog.action).all() if x[0]]
    return {
        "ok": True,
        "logs": logs,
        "total": total,
        "limit": limit,
        "offset": offset,
        "users": users,
        "actions": actions,
        "timezone": "UTC+8",
    }
