"""ShortcutSSO OIDC 客户端（Authorization Code + PKCE S256）。

三个函数是唯一的对外边界，单测里直接 monkeypatch 这三个函数即可。
"""
from __future__ import annotations

import hashlib
import secrets
from urllib.parse import urlencode

import httpx

from .config import settings
from .security import b64u


def new_pkce() -> tuple[str, str]:
    verifier = secrets.token_urlsafe(48)
    challenge = b64u(hashlib.sha256(verifier.encode("ascii")).digest())
    return verifier, challenge


def authorize_url(state: str, nonce: str, code_challenge: str) -> str:
    params = {
        "response_type": "code",
        "client_id": settings.sso_client_id,
        "redirect_uri": settings.sso_redirect_uri,
        "scope": settings.sso_scopes,
        "state": state,
        "nonce": nonce,
        "code_challenge": code_challenge,
        "code_challenge_method": "S256",
    }
    return f"{settings.sso_issuer_url}/oauth/authorize?{urlencode(params)}"


def exchange_code(code: str, code_verifier: str) -> dict:
    data = {
        "grant_type": "authorization_code",
        "code": code,
        "redirect_uri": settings.sso_redirect_uri,
        "client_id": settings.sso_client_id,
        "client_secret": settings.sso_client_secret,
        "code_verifier": code_verifier,
    }
    resp = httpx.post(f"{settings.sso_issuer_url}/oauth/token", data=data, timeout=15.0)
    if resp.status_code != 200:
        raise RuntimeError(f"SSO 换取令牌失败（HTTP {resp.status_code}）：{resp.text[:200]}")
    return resp.json()


def fetch_userinfo(access_token: str) -> dict:
    resp = httpx.get(
        f"{settings.sso_issuer_url}/userinfo",
        headers={"Authorization": f"Bearer {access_token}"},
        timeout=15.0,
    )
    if resp.status_code != 200:
        raise RuntimeError(f"SSO userinfo 失败（HTTP {resp.status_code}）：{resp.text[:200]}")
    return resp.json()