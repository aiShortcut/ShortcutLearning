"""工具：令牌、哈希、签名（Cookie / 媒体 URL）、北京时间。"""
from __future__ import annotations

import base64
import hashlib
import hmac
import json
import secrets
import time
from datetime import date, datetime, timedelta, timezone

from .config import settings

CN_TZ = timezone(timedelta(hours=8))


def utcnow() -> datetime:
    """无时区 UTC（SQLite / MySQL 行为一致）。"""
    return datetime.now(timezone.utc).replace(tzinfo=None)


def now_cn() -> datetime:
    return datetime.now(CN_TZ)


def today_cn() -> date:
    return now_cn().date()


def new_token(nbytes: int = 32) -> str:
    return secrets.token_urlsafe(nbytes)


def sha256_hex(s: str) -> str:
    return hashlib.sha256(s.encode("utf-8")).hexdigest()


def _hmac(s: str, key: str | None = None) -> str:
    return hmac.new((key or settings.secret_key).encode("utf-8"), s.encode("utf-8"), hashlib.sha256).hexdigest()


def b64u(raw: bytes) -> str:
    return base64.urlsafe_b64encode(raw).rstrip(b"=").decode("ascii")


def b64u_decode(s: str) -> bytes:
    pad = "=" * (-len(s) % 4)
    return base64.urlsafe_b64decode(s + pad)


def sign_value(value: str) -> str:
    """value = 'uid:exp' → 'uid:exp.sig'（签名 Cookie 用）。"""
    return f"{value}.{_hmac(value)[:32]}"


def unsign_value(token: str) -> str | None:
    if not token or "." not in token:
        return None
    value, _, sig = token.rpartition(".")
    if hmac.compare_digest(sig, _hmac(value)[:32]):
        return value
    return None


def pack_json(obj: dict) -> str:
    raw = json.dumps(obj, separators=(",", ":"), ensure_ascii=False).encode("utf-8")
    body = b64u(raw)
    return f"{body}.{_hmac(body)[:32]}"


def unpack_json(token: str) -> dict | None:
    if not token or "." not in token:
        return None
    body, _, sig = token.rpartition(".")
    if not hmac.compare_digest(sig, _hmac(body)[:32]):
        return None
    try:
        return json.loads(b64u_decode(body).decode("utf-8"))
    except Exception:
        return None


def make_media_token(kind: str, ref: str, extra: str = "", ttl: int = 300) -> str:
    """媒体签名：payload = kind|ref|exp|extra，签名后 base64url 成 token。"""
    exp = int(time.time()) + ttl
    payload = f"{kind}|{ref}|{exp}|{extra}"
    sig = _hmac(payload)[:32]
    return b64u(f"{payload}|{sig}".encode("utf-8"))


def verify_media_token(token: str, kind: str, ref: str) -> str | None:
    """校验通过返回 extra，否则 None。"""
    try:
        raw = b64u_decode(token or "").decode("utf-8")
    except Exception:
        return None
    parts = raw.split("|")
    if len(parts) != 5:
        return None
    t_kind, t_ref, exp_s, extra, sig = parts
    if t_kind != kind or t_ref != str(ref):
        return None
    try:
        if int(exp_s) < int(time.time()):
            return None
    except ValueError:
        return None
    expected = _hmac(f"{t_kind}|{t_ref}|{exp_s}|{extra}")[:32]
    if not hmac.compare_digest(sig, expected):
        return None
    return extra


def mask_phone(phone: str | None) -> str:
    if not phone:
        return ""
    return phone[:3] + "****" + phone[-4:] if len(phone) >= 7 else phone