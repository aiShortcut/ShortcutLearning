"""登录：ShortcutSSO OIDC（Authorization Code + PKCE S256）。本地不自建验证码。"""
from __future__ import annotations

import hashlib
import time
from urllib.parse import quote, urlsplit

from fastapi import APIRouter, Depends, Request
from fastapi.responses import RedirectResponse
from sqlalchemy import func, select
from sqlalchemy.orm import Session as DbSession

from .. import beans, sessions, sso
from .. import settings_store as ss
from ..config import settings
from ..db import get_db
from ..deps import api_error, audit, clear_session_cookie, get_optional_user
from ..models import Role, SessionRevokeReason, User, UserStatus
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
def login(next: str = "/", device_id: str = ""):
    return _begin_oauth(next, device_id, "authorize")


@router.get("/sso-login")
def sso_login_entry(next: str = "/", device_id: str = ""):
    """前台「登录」按钮直达入口：设置 OIDC state/PKCE 后直接跳到 SSO 登录页。"""
    return _begin_oauth(next, device_id, "login")


@router.get("/sso-register")
def sso_register_entry(next: str = "/", device_id: str = ""):
    """前台「注册」按钮直达入口：设置 OIDC state/PKCE 后直接跳到 SSO 注册页。"""
    return _begin_oauth(next, device_id, "register")


def _begin_oauth(next: str, device_id: str, mode: str = "authorize") -> RedirectResponse:
    if not settings.sso_client_id:
        raise api_error(503, "sso_not_configured", "尚未配置 ShortcutSSO 应用（SL_SSO_CLIENT_ID）")
    verifier, challenge = sso.new_pkce()
    state = new_token(16)
    nonce = new_token(16)
    payload = {
        "state": state, "nonce": nonce, "verifier": verifier,
        "next": _safe_next(next), "exp": int(time.time()) + 600,
        "device_id": (device_id or "").strip()[:64],
    }
    authorize_url = sso.authorize_url(state, nonce, challenge)
    if mode in ("login", "register"):
        # 直接落到 SSO 登录/注册页，省去「本站 /login 页 → SSO /oauth/authorize」的中间跳转；
        # 把完整授权地址作为同源 next 交给 SSO，登录/注册成功后仍按标准 OIDC 流程回到本站 callback。
        parts = urlsplit(authorize_url)
        authorize_path = parts.path + (("?" + parts.query) if parts.query else "")
        target = f"{settings.sso_issuer_url}/{mode}?next={quote(authorize_path, safe='')}"
    else:
        target = authorize_url
    resp = RedirectResponse(target, status_code=302)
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

    # 长效机制：ShortcutSSO 在 id_token / userinfo 里下发非标准声明 sso_role（admin / developer / user）。
    # SSO 系统管理员（sso_role=admin）在所有生态应用自动拥有管理员权限；没有该声明时保持原有「首登即管理员」逻辑。
    sso_role = str(info.get("sso_role") or "").strip().lower()
    is_sso_admin = sso_role == "admin"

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
            role=Role.ADMIN if (first_user or is_sso_admin) else Role.USER,
        )
        db.add(user)
        db.flush()
        beans.grant_register_bonus(db, user)
        db.commit()
        db.refresh(user)
        if is_sso_admin and not first_user:
            audit(db, user, "user.role_sync", str(user.id), role=Role.ADMIN, source="sso")
    else:
        changed = False
        for attr, val in (("phone", info.get("phone_number")), ("avatar", normalize_avatar(info.get("picture"))), ("email", info.get("email"))):
            if val and getattr(user, attr) != val:
                setattr(user, attr, val)
                changed = True
        if info.get("name") and not user.nickname:
            user.nickname = info["name"][:64]
            changed = True
        # 角色以 SSO 为准同步：
        #   sso_role=admin → 本站管理员；
        #   不再是 admin → 降回普通用户，但若会导致本站一名管理员都不剩则保留（最后一名管理员保护）。
        synced_role = ""
        if sso_role:
            if is_sso_admin and user.role != Role.ADMIN:
                user.role = Role.ADMIN
                synced_role = Role.ADMIN
            elif not is_sso_admin and user.role == Role.ADMIN:
                other_admins = db.scalar(
                    select(func.count()).select_from(User).where(
                        User.role == Role.ADMIN, User.id != user.id, User.status == UserStatus.ACTIVE
                    )
                ) or 0
                if other_admins > 0:
                    user.role = Role.USER
                    synced_role = Role.USER
        user.last_login_at = utcnow()
        db.commit()
        db.refresh(user)
        if synced_role:
            audit(db, user, "user.role_sync", str(user.id), role=synced_role, source="sso")

    resp = RedirectResponse(cookie.get("next") or "/", status_code=302)
    # 服务端会话：同一账号同时在线终端 ≤ max_user_sessions（默认 3），超限踢最早活跃或拒绝新登录
    session_value, err = sessions.issue_session(
        db, request, resp, user, device_id=(cookie.get("device_id") or "").strip()[:64] or None,
    )
    if err or not session_value:
        fail_resp = RedirectResponse(f"/login?err={err or 'login_failed'}", status_code=302)
        fail_resp.delete_cookie(OAUTH_COOKIE, path="/")
        return fail_resp
    resp.set_cookie(key=settings.session_cookie_name, value=session_value, **sessions.session_cookie_kwargs())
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
        "ui_template": ss.ui_template(db),
        "nav": ss.nav_config(db),
        "pay_mock": settings.pay_mock,
    }
    if user is None:
        return {"user": None, "site": site}
    status = beans.checkin_status(db, user)
    return {"user": user_dict(user), "checkin": status, "site": site}


@router.post("/logout")
def logout(request: Request, db: DbSession = Depends(get_db)):
    # 退出时撤销当前服务端会话（其它终端不受影响），再跳 SSO 单点登出
    sessions.revoke_current(db, request.cookies.get(settings.session_cookie_name), SessionRevokeReason.LOGOUT)
    sso_logout = (
        f"{settings.sso_issuer_url}/logout?post_logout_redirect_uri={quote(settings.base_url.rstrip('/') + '/', safe='')}"
    )
    out = JSONResponse({"ok": True, "sso_logout_url": sso_logout})
    clear_session_cookie(out)
    return out