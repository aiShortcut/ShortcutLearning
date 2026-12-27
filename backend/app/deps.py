"""请求依赖：Cookie 会话解析、当前用户、管理员校验、审计写入。"""
from __future__ import annotations

import time

from fastapi import Depends, HTTPException, Request, status
from sqlalchemy.orm import Session as DbSession

from .config import settings
from .db import get_db
from .models import AuditLog, Role, User, UserStatus
from .security import unsign_value, utcnow


def api_error(status_code: int, code: str, message: str, **extra) -> HTTPException:
    detail = {"code": code, "message": message}
    if extra:
        detail.update(extra)
    return HTTPException(status_code=status_code, detail=detail)


def _user_from_cookie(request: Request, db: DbSession) -> User | None:
    raw = request.cookies.get(settings.session_cookie_name)
    if not raw:
        return None
    value = unsign_value(raw)
    if not value:
        return None
    parts = value.split(":")
    if len(parts) != 2:
        return None
    try:
        uid, exp = int(parts[0]), int(parts[1])
    except ValueError:
        return None
    if exp < int(time.time()):
        return None
    user = db.get(User, uid)
    if user is None or user.status != UserStatus.ACTIVE:
        return None
    return user


def get_optional_user(request: Request, db: DbSession = Depends(get_db)) -> User | None:
    user = _user_from_cookie(request, db)
    if user is not None:
        # 记住本次请求里解析到的用户，get_current_user 复用
        request.state.sl_user = user
    return user


def get_current_user(request: Request, db: DbSession = Depends(get_db)) -> User:
    cached = getattr(request.state, "sl_user", None)
    user = cached if cached is not None else _user_from_cookie(request, db)
    if user is None:
        raise api_error(status.HTTP_401_UNAUTHORIZED, "not_authenticated", "请先登录")
    return user


def require_admin(user: User = Depends(get_current_user)) -> User:
    if user.role != Role.ADMIN:
        raise api_error(status.HTTP_403_FORBIDDEN, "forbidden", "需要管理员权限")
    return user


def make_session_cookie_value(user: User) -> str:
    exp = int(time.time()) + settings.session_ttl_days * 86400
    return _sign(f"{user.id}:{exp}")


def _sign(value: str) -> str:
    from .security import sign_value

    return sign_value(value)


def set_session_cookie(response, user: User) -> None:
    response.set_cookie(
        key=settings.session_cookie_name,
        value=make_session_cookie_value(user),
        max_age=settings.session_ttl_days * 86400,
        httponly=True,
        samesite="lax",
        secure=settings.use_secure_cookie,
        path="/",
    )


def clear_session_cookie(response) -> None:
    response.delete_cookie(settings.session_cookie_name, path="/")


def audit(db: DbSession, actor: User | None, action: str, target: str = "", **detail) -> None:
    db.add(AuditLog(actor_user_id=actor.id if actor else None, action=action, target=target, detail=detail or {}))
    db.commit()