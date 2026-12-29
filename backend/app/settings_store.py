"""site_settings 读写（后台可改的运行时设置，未设置时回退到 config 默认值）。"""
from __future__ import annotations

import json

from sqlalchemy.orm import Session as DbSession

from .config import settings
from .models import SiteSetting

NAV_ITEMS = (
    {"key": "home", "label": "首页", "href": "/"},
    {"key": "courses", "label": "课程", "href": "/courses"},
    {"key": "camps", "label": "行动营", "href": "/camps"},
    {"key": "vip", "label": "会员", "href": "/vip"},
    {"key": "skills", "label": "Skills", "href": "/skills"},
    {"key": "resources", "label": "资源库", "href": "/resources"},
    {"key": "projects", "label": "生态", "href": "/projects"},
    {"key": "blog", "label": "博客", "href": "/blog"},
    {"key": "about", "label": "关于", "href": "/about"},
)
NAV_KEYS = tuple(x["key"] for x in NAV_ITEMS)

DEFAULTS = {
    "site_name": "ShortcutLearning",
    "site_tagline": "学快捷键 · 玩 Agent 技能包",
    "register_bonus_beans": None,  # None = 用 config
    "checkin_bonus_beans": None,
    "checkin_streak_enabled": None,
    "trial_seconds_default": None,
    "order_expire_hours": None,
    "ui_template": "classic",  # 前台 UI 模板：classic（经典奶油）/ timedao（TimeDao 新粗野）
    "nav_config": "",  # 前台顶部导航展示/隐藏配置（JSON：{key: bool}）
}

UI_TEMPLATES = ("classic", "timedao")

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


def ui_template(db: DbSession) -> str:
    value = get_setting(db, "ui_template") or DEFAULTS["ui_template"]
    return value if value in UI_TEMPLATES else DEFAULTS["ui_template"]


def nav_config(db: DbSession) -> list[dict]:
    """前台顶部导航：返回全部导航项及是否展示（未配置默认全部展示）。"""
    saved: dict[str, bool] = {}
    raw = get_setting(db, "nav_config")
    if raw:
        try:
            parsed = json.loads(raw)
        except (ValueError, TypeError):
            parsed = None
        if isinstance(parsed, dict):
            for k, v in parsed.items():
                if k in NAV_KEYS:
                    saved[k] = bool(v)
        elif isinstance(parsed, list):
            for item in parsed:
                if isinstance(item, dict) and item.get("key") in NAV_KEYS:
                    saved[item["key"]] = bool(item.get("visible", True))
    return [{**item, "visible": saved.get(item["key"], True)} for item in NAV_ITEMS]


def save_nav_config(db: DbSession, items: list[dict]) -> list[dict]:
    """保存导航展示配置；只接受已知导航 key。"""
    current = {x["key"]: x["visible"] for x in nav_config(db)}
    for item in items:
        if not isinstance(item, dict):
            raise ValueError("nav_items 格式不正确")
        key = str(item.get("key") or "").strip()
        if key not in NAV_KEYS:
            raise ValueError(f"未知导航项：{key}")
        current[key] = bool(item.get("visible", True))
    set_setting(db, "nav_config", json.dumps(current, ensure_ascii=False, sort_keys=True))
    return nav_config(db)


def admin_settings_dict(db: DbSession) -> dict:
    return {
        "site_name": site_name(db),
        "site_tagline": site_tagline(db),
        "ui_template": ui_template(db),
        "nav_items": nav_config(db),
        "register_bonus_beans": register_bonus(db),
        "checkin_bonus_beans": checkin_bonus(db),
        "checkin_streak_enabled": streak_enabled(db),
        "trial_seconds_default": trial_seconds_default(db),
        "order_expire_hours": order_expire_hours(db),
        "pay_mock": settings.pay_mock,
        "sso_issuer": settings.sso_issuer_url,
        "sso_client_id": settings.sso_client_id,
        "max_user_sessions": settings.max_user_sessions,
        "session_limit_policy": settings.session_limit_policy,
    }