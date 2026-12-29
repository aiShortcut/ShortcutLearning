"""服务端登录会话：同时在线终端限制（默认 3 台）、超限踢最早活跃 / 拒绝新登录、后台强退。

Cookie 编码：slp_session = sign("uid:exp:sid")；库内只存 sid_hash=sha256(sid)。
终端标识：Web 用长期 Cookie slp_did；小程序/其它端可通过 /api/auth/login?device_id=xxx 传入。
同一 (user_id, device_id) 只占一个终端名额，重新登录复用同一行并换新 sid。
"""
from __future__ import annotations

import secrets
import time
from datetime import timedelta

from fastapi import Request, Response
from sqlalchemy import select
from sqlalchemy.orm import Session as DbSession

from .config import settings
from .models import SessionRevokeReason, User, UserSession, UserStatus
from .security import sha256_hex, sign_value, unsign_value, utcnow


# --------------------------------------------------------------------------- Cookie 编解码

def make_cookie_value(user_id: int, exp_ts: int, sid: str) -> str:
    return sign_value(f"{user_id}:{exp_ts}:{sid}")


def parse_cookie_value(raw: str | None) -> tuple[int, int, str, str] | None:
    """返回 (uid, exp, sid, sid_hash)；签名无效 / 旧两段格式返回 None。"""
    value = unsign_value(raw or "")
    if not value:
        return None
    parts = value.split(":")
    if len(parts) != 3:
        return None
    try:
        uid, exp = int(parts[0]), int(parts[1])
    except ValueError:
        return None
    sid = parts[2]
    if not sid:
        return None
    return uid, exp, sid, sha256_hex(sid)


def device_label(ua: str | None) -> str:
    """把 User-Agent 粗粒度解析成「浏览器 · 系统」用于后台展示。"""
    raw = ua or ""
    browser = ""
    for key, name in (
        ("Edg/", "Edge"), ("OPR/", "Opera"), ("Chrome/", "Chrome"), ("Firefox/", "Firefox"),
        ("Safari/", "Safari"), ("MicroMessenger", "微信"),
    ):
        if key in raw:
            browser = name
            break
    system = ""
    for key, name in (
        ("Windows", "Windows"), ("Android", "Android"), ("iPhone", "iOS"), ("iPad", "iPadOS"),
        ("Mac OS X", "macOS"), ("Linux", "Linux"),
    ):
        if key in raw:
            system = name
            break
    if browser and system:
        return f"{browser} · {system}"[:120]
    return (browser or system or (raw[:40] if raw else "未知设备"))[:120]


def client_ip(request: Request) -> str:
    xff = (request.headers.get("x-forwarded-for") or "").split(",")[0].strip()
    if xff:
        return xff[:45]
    return (request.client.host if request.client else "")[:45]


# --------------------------------------------------------------------------- 签发 / 校验

def issue_session(db: DbSession, request: Request, response: Response, user: User,
                  device_id: str | None = None, now=None) -> tuple[str | None, str]:
    """登录成功后签发会话。返回 (cookie_value, err_code)。

    err_code: ""=成功；"session_limit_exceeded"=reject_new 策略下超限拒绝新登录。
    """
    now = now or utcnow()
    did = (device_id or request.cookies.get(settings.device_cookie_name) or "").strip()
    if not did or len(did) > 64 or any(c in did for c in " ;,"):
        did = secrets.token_urlsafe(18)[:32]
    if request.cookies.get(settings.device_cookie_name) != did:
        response.set_cookie(
            key=settings.device_cookie_name, value=did, max_age=365 * 86400, httponly=True,
            samesite="lax", secure=settings.use_secure_cookie, path="/",
        )

    ua = (request.headers.get("user-agent") or "")[:255]
    ip = client_ip(request)
    label = device_label(ua)
    ttl = timedelta(days=settings.session_ttl_days)
    expire_at = now + ttl

    rows = list(db.scalars(
        select(UserSession).where(UserSession.user_id == user.id, UserSession.revoked_at.is_(None), UserSession.expire_at > now)
    ).all())
    # 同一终端的历史行（即使已撤销/过期）也复用，避免 (user_id, device_id) 唯一键冲突并回收名额
    same = db.scalar(select(UserSession).where(UserSession.user_id == user.id, UserSession.device_id == did))
    others = [r for r in rows if r.device_id != did]

    same_active = same is not None and same.revoked_at is None and same.expire_at > now
    max_n = int(settings.max_user_sessions or 0)
    # 只有「同一终端当前本来就活跃」才不占新增名额；已撤销/过期的历史行重新登录等同新终端，必须同样受上限约束
    if not same_active and max_n > 0 and len(others) >= max_n:
        policy = (settings.session_limit_policy or "kick_oldest").strip().lower()
        if policy == "reject_new":
            return None, "session_limit_exceeded"
        # kick_oldest：踢掉最早活跃的一条（同活跃时间按创建时间、id）
        victim = min(others, key=lambda r: (r.last_active_at, r.created_at, r.id))
        victim.revoked_at = now
        victim.revoked_reason = SessionRevokeReason.KICKED_LIMIT

    sid = secrets.token_urlsafe(24)
    sid_hash = sha256_hex(sid)
    if same is not None:
        same.sid_hash = sid_hash
        same.device_label = label
        same.ip = ip
        same.user_agent = ua
        same.created_at = now
        same.last_active_at = now
        same.expire_at = expire_at
        same.revoked_at = None
        same.revoked_reason = ""
    else:
        db.add(UserSession(
            user_id=user.id, sid_hash=sid_hash, device_id=did, device_label=label,
            ip=ip, user_agent=ua, created_at=now, last_active_at=now, expire_at=expire_at,
        ))
    db.commit()
    exp_ts = int(time.time()) + settings.session_ttl_days * 86400
    return make_cookie_value(user.id, exp_ts, sid), ""


def session_cookie_kwargs() -> dict:
    return {
        "max_age": settings.session_ttl_days * 86400,
        "httponly": True,
        "samesite": "lax",
        "secure": settings.use_secure_cookie,
        "path": "/",
    }


def verify_session(db: DbSession, raw: str | None, touch: bool = True, now=None) -> tuple[User | None, str]:
    """校验 slp_session。返回 (user, err_code)：err_code 为空表示有效。"""
    now = now or utcnow()
    parsed = parse_cookie_value(raw)
    if parsed is None:
        return None, "session_expired"
    uid, exp, sid, sid_hash = parsed
    if exp < int(time.time()):
        return None, "session_expired"
    row = db.scalar(select(UserSession).where(UserSession.sid_hash == sid_hash))
    if row is None or row.user_id != uid:
        return None, "session_expired"
    if row.expire_at <= now:
        return None, "session_expired"
    if row.revoked_at is not None:
        if row.revoked_reason in (SessionRevokeReason.KICKED_LIMIT, SessionRevokeReason.KICKED_ADMIN):
            return None, "session_kicked"
        return None, "session_expired"
    user = db.get(User, uid)
    if user is None or user.status != UserStatus.ACTIVE:
        return None, "not_authenticated"
    if touch and (now - row.last_active_at).total_seconds() >= settings.session_touch_interval_seconds:
        row.last_active_at = now
        db.commit()
    return user, ""


# --------------------------------------------------------------------------- 撤销 / 强退

def revoke_current(db: DbSession, raw: str | None, reason: str = SessionRevokeReason.LOGOUT, now=None) -> bool:
    now = now or utcnow()
    parsed = parse_cookie_value(raw)
    if parsed is None:
        return False
    row = db.scalar(select(UserSession).where(UserSession.sid_hash == parsed[3]))
    if row is None or row.revoked_at is not None:
        return False
    row.revoked_at = now
    row.revoked_reason = reason
    db.commit()
    return True


def revoke_session(db: DbSession, session_id: int, reason: str = SessionRevokeReason.KICKED_ADMIN, now=None) -> UserSession | None:
    row = db.get(UserSession, session_id)
    if row is None:
        return None
    if row.revoked_at is None:
        row.revoked_at = now or utcnow()
        row.revoked_reason = reason
        db.commit()
    return row


def revoke_user_sessions(db: DbSession, user_id: int, reason: str = SessionRevokeReason.KICKED_ADMIN,
                         exclude_session_id: int | None = None, now=None) -> int:
    now = now or utcnow()
    rows = list(db.scalars(
        select(UserSession).where(UserSession.user_id == user_id, UserSession.revoked_at.is_(None), UserSession.expire_at > now)
    ).all())
    n = 0
    for r in rows:
        if exclude_session_id is not None and r.id == exclude_session_id:
            continue
        r.revoked_at = now
        r.revoked_reason = reason
        n += 1
    if n:
        db.commit()
    return n


# --------------------------------------------------------------------------- 查询

def session_dict(s: UserSession, user: User | None = None) -> dict:
    d = {
        "id": s.id,
        "user_id": s.user_id,
        "device_id": s.device_id,
        "device_label": s.device_label or "未知设备",
        "ip": s.ip,
        "user_agent": s.user_agent,
        "created_at": s.created_at.isoformat() + "Z",
        "last_active_at": s.last_active_at.isoformat() + "Z",
        "expire_at": s.expire_at.isoformat() + "Z",
        "revoked_at": s.revoked_at.isoformat() + "Z" if s.revoked_at else None,
        "revoked_reason": s.revoked_reason or "",
    }
    if user is not None:
        d["user"] = {"id": user.id, "nickname": user.nickname, "phone": user.phone}
    return d


def list_active_sessions(db: DbSession, user_id: int | None = None, now=None) -> list[UserSession]:
    now = now or utcnow()
    stmt = select(UserSession).where(UserSession.revoked_at.is_(None), UserSession.expire_at > now)
    if user_id:
        stmt = stmt.where(UserSession.user_id == user_id)
    return list(db.scalars(stmt.order_by(UserSession.last_active_at.desc(), UserSession.id.desc())).all())