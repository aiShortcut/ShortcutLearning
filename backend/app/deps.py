"""请求依赖：Cookie 会话解析、当前用户、管理员校验、审计写入。"""
from __future__ import annotations

import time

from fastapi import Depends, HTTPException, Request, status
from sqlalchemy.orm import Session as DbSession

from . import sessions
from .config import settings
from .db import get_db
from .models import AuditLog, Role, User, UserStatus


def api_error(status_code: int, code: str, message: str, **extra) -> HTTPException:
    detail = {"code": code, "message": message}
    if extra:
        detail.update(extra)
    return HTTPException(status_code=status_code, detail=detail)


def _user_from_cookie(request: Request, db: DbSession) -> User | None:
    raw = request.cookies.get(settings.session_cookie_name)
    if not raw:
        request.state.slp_session_error = "not_authenticated"
        return None
    user, err = sessions.verify_session(db, raw)
    if user is None:
        # 被踢 / 过期 / 无效：把原因留给 get_current_user 输出精确 401 code
        request.state.slp_session_error = err or "not_authenticated"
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
    if cached is not None:
        return cached
    user = _user_from_cookie(request, db)
    if user is None:
        err = getattr(request.state, "slp_session_error", "") or "not_authenticated"
        if err == "session_kicked":
            raise api_error(status.HTTP_401_UNAUTHORIZED, "session_kicked", "账号已在其他设备登录或已被强制下线，请重新登录")
        if err == "session_expired":
            raise api_error(status.HTTP_401_UNAUTHORIZED, "session_expired", "登录已过期，请重新登录")
        raise api_error(status.HTTP_401_UNAUTHORIZED, "not_authenticated", "请先登录")
    return user


def require_admin(user: User = Depends(get_current_user)) -> User:
    if user.role != Role.ADMIN:
        raise api_error(status.HTTP_403_FORBIDDEN, "forbidden", "需要管理员权限")
    return user


def clear_session_cookie(response) -> None:
    response.delete_cookie(settings.session_cookie_name, path="/")


def audit(db: DbSession, actor: User | None, action: str, target: str = "", **detail) -> None:
    db.add(AuditLog(actor_user_id=actor.id if actor else None, action=action, target=target, detail=detail or {}))
    db.commit()