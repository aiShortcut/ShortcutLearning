"""登录：ShortcutSSO OIDC（Authorization Code + PKCE S256）。本地不自建验证码。"""
from __future__ import annotations

import hashlib
import time
from urllib.parse import quote

from fastapi import APIRouter, Depends, Request
from fastapi.responses import RedirectResponse
from sqlalchemy import func, select
from sqlalchemy.orm import Session as DbSession

from .. import beans, sso
from .. import settings_store as ss
from ..config import settings
from ..db import get_db
from ..deps import api_error, clear_session_cookie, get_optional_user, set_session_cookie
from ..models import Role, User
from ..security import mask_phone, new_token, pack_json, unpack_json, utcnow

from fastapi.responses import JSONResponse

router = APIRouter(prefix="/api/auth")

OAUTH_COOKIE = "sl_oauth"


def _safe_next(raw: str | None) -> str:
    nxt = (raw or "/").strip()
    if not nxt.startswith("/") or nxt.startswith("//") or "\\" in nxt:
        return "/"
    return nxt


def normalize_avatar(raw: str | None) -> str | None:
    """把 SSO userinfo 的 picture 归一化为绝对 URL。

    SSO 上传的头像返回相对路径 /assets/uploads/avatars/xxx.png，直接存到本站域名下无法访问，
    需拼上 SSO 站点地址；DiceBear 等外链原样保留；空值/非法值返回 None。
    """
    if not isinstance(raw, str):
        return None
    val = raw.strip()
    if val.startswith("/") and not val.startswith("//"):
        return (settings.sso_issuer_url.rstrip("/") + val)[:1024]
    if val.startswith(("http://", "https://")):
        return val[:1024]
    return None


def user_dict(user: User) -> dict:
    avatar = (user.avatar or "").strip()
    return {
        "id": user.id,
        "nickname": user.nickname,
        "phone": mask_phone(user.phone),
        "avatar": avatar,
        # 头像版本号：SSO 换头像后 avatar 变化 → URL 变化，前端拼到 /api/media/avatar/{id}?v= 上避免浏览器缓存旧图
        "avatar_ver": hashlib.sha1(avatar.encode("utf-8")).hexdigest()[:10] if avatar else "",
        "role": user.role,
        "beans": user.beans,
    }


@router.get("/login")
def login(next: str = "/"):
    if not settings.sso_client_id:
        raise api_error(503, "sso_not_configured", "尚未配置 ShortcutSSO 应用（SL_SSO_CLIENT_ID）")
    verifier, challenge = sso.new_pkce()
    state = new_token(16)
    nonce = new_token(16)
    payload = {
        "state": state, "nonce": nonce, "verifier": verifier,
        "next": _safe_next(next), "exp": int(time.time()) + 600,
    }
    resp = RedirectResponse(sso.authorize_url(state, nonce, challenge), status_code=302)
    resp.set_cookie(
        OAUTH_COOKIE, pack_json(payload), max_age=600, httponly=True,
        samesite="lax", secure=settings.use_secure_cookie, path="/",
    )
    return resp


@router.get("/callback")
def callback(
    request: Request,
    code: str = "",
    state: str = "",
    error: str = "",
    db: DbSession = Depends(get_db),
):
    def fail(reason: str) -> RedirectResponse:
        resp = RedirectResponse(f"/login?err={reason}", status_code=302)
        resp.delete_cookie(OAUTH_COOKIE, path="/")
        return resp

    if error:
        return fail("sso_denied")
    cookie = unpack_json(request.cookies.get(OAUTH_COOKIE) or "")
    if not cookie or cookie.get("exp", 0) < int(time.time()):
        return fail("oauth_expired")
    if not state or state != cookie.get("state"):
        return fail("state_mismatch")
    if not code:
        return fail("missing_code")
    try:
        tokens = sso.exchange_code(code, cookie.get("verifier", ""))
        info = sso.fetch_userinfo(tokens.get("access_token", ""))
    except Exception:
        return fail("sso_failed")
    sub = info.get("sub")
    if not sub:
        return fail("sso_failed")

    user = db.scalar(select(User).where(User.sso_sub == str(sub)))
    if user is None:
        first_user = (db.scalar(select(func.count()).select_from(User)) or 0) == 0
        nickname = info.get("name") or info.get("preferred_username") or f"学员{str(sub)[:4]}"
        user = User(
            sso_sub=str(sub),
            phone=info.get("phone_number"),
            nickname=nickname[:64],
            avatar=normalize_avatar(info.get("picture")),
            email=info.get("email"),
            role=Role.ADMIN if first_user else Role.USER,
        )
        db.add(user)
        db.flush()
        beans.grant_register_bonus(db, user)
        db.commit()
        db.refresh(user)
    else:
        changed = False
        for attr, val in (("phone", info.get("phone_number")), ("avatar", normalize_avatar(info.get("picture"))), ("email", info.get("email"))):
            if val and getattr(user, attr) != val:
                setattr(user, attr, val)
                changed = True
        if info.get("name") and not user.nickname:
            user.nickname = info["name"][:64]
            changed = True
        user.last_login_at = utcnow()
        db.commit()
        db.refresh(user)

    resp = RedirectResponse(cookie.get("next") or "/", status_code=302)
    set_session_cookie(resp, user)
    resp.delete_cookie(OAUTH_COOKIE, path="/")
    return resp


@router.get("/me")
def me(user: User | None = Depends(get_optional_user), db: DbSession = Depends(get_db)):
    site = {
        "name": ss.site_name(db),
        "tagline": ss.site_tagline(db),
        "register_bonus_beans": ss.register_bonus(db),
        "checkin_bonus_beans": ss.checkin_bonus(db),
        "trial_seconds_default": ss.trial_seconds_default(db),
        "pay_mock": settings.pay_mock,
    }
    if user is None:
        return {"user": None, "site": site}
    status = beans.checkin_status(db, user)
    return {"user": user_dict(user), "checkin": status, "site": site}


@router.post("/logout")
def logout(db: DbSession = Depends(get_db)):
    sso_logout = (
        f"{settings.sso_issuer_url}/logout?post_logout_redirect_uri={quote(settings.base_url.rstrip('/') + '/', safe='')}"
    )
    out = JSONResponse({"ok": True, "sso_logout_url": sso_logout})
    clear_session_cookie(out)
    return out