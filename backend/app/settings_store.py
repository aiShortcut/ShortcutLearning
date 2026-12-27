"""site_settings 读写（后台可改的运行时设置，未设置时回退到 config 默认值）。"""
from __future__ import annotations

from sqlalchemy.orm import Session as DbSession

from .config import settings
from .models import SiteSetting

DEFAULTS = {
    "site_name": "ShortcutLearning",
    "site_tagline": "学快捷键 · 玩 Agent 技能包",
    "register_bonus_beans": None,  # None = 用 config
    "checkin_bonus_beans": None,
    "checkin_streak_enabled": None,
    "trial_seconds_default": None,
    "order_expire_hours": None,
}

EDITABLE_KEYS = tuple(DEFAULTS.keys())


def get_setting(db: DbSession, key: str) -> str | None:
    row = db.get(SiteSetting, key)
    return row.value if row is not None else None


def set_setting(db: DbSession, key: str, value: str) -> None:
    row = db.get(SiteSetting, key)
    if row is None:
        db.add(SiteSetting(key=key, value=str(value)))
    else:
        row.value = str(value)


def get_int(db: DbSession, key: str, fallback: int) -> int:
    raw = get_setting(db, key)
    if raw is None or raw == "":
        return fallback
    try:
        return int(raw)
    except ValueError:
        return fallback


def get_bool(db: DbSession, key: str, fallback: bool) -> bool:
    raw = get_setting(db, key)
    if raw is None or raw == "":
        return fallback
    return raw in ("1", "true", "True", "yes", "on")


def register_bonus(db: DbSession) -> int:
    return get_int(db, "register_bonus_beans", settings.register_bonus_beans)


def checkin_bonus(db: DbSession) -> int:
    return get_int(db, "checkin_bonus_beans", settings.checkin_bonus_beans)


def streak_enabled(db: DbSession) -> bool:
    return get_bool(db, "checkin_streak_enabled", settings.checkin_streak_enabled)


def trial_seconds_default(db: DbSession) -> int:
    return get_int(db, "trial_seconds_default", settings.trial_seconds_default)


def order_expire_hours(db: DbSession) -> int:
    return get_int(db, "order_expire_hours", settings.order_expire_hours)


def site_name(db: DbSession) -> str:
    return get_setting(db, "site_name") or DEFAULTS["site_name"]


def site_tagline(db: DbSession) -> str:
    return get_setting(db, "site_tagline") or DEFAULTS["site_tagline"]


def admin_settings_dict(db: DbSession) -> dict:
    return {
        "site_name": site_name(db),
        "site_tagline": site_tagline(db),
        "register_bonus_beans": register_bonus(db),
        "checkin_bonus_beans": checkin_bonus(db),
        "checkin_streak_enabled": streak_enabled(db),
        "trial_seconds_default": trial_seconds_default(db),
        "order_expire_hours": order_expire_hours(db),
        "pay_mock": settings.pay_mock,
        "sso_issuer": settings.sso_issuer_url,
        "sso_client_id": settings.sso_client_id,
    }