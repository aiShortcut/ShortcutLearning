"""效率豆账本：唯一写入口 apply_beans + 注册送豆 + 签到 + 资源/技能包解锁。"""
from __future__ import annotations

import uuid
from datetime import date, timedelta

from sqlalchemy import func, select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session as DbSession

from . import settings_store as ss
from .config import settings
from .models import (
    BeanLedger,
    BizType,
    Resource,
    ResourceUnlock,
    Skill,
    SkillUnlock,
    User,
    utcnow,
)
from .security import today_cn


class InsufficientBeans(Exception):
    def __init__(self, shortfall: int):
        super().__init__("效率豆不足")
        self.shortfall = shortfall


def get_ledger(db: DbSession, user_id: int, biz_type: str, biz_id: str) -> BeanLedger | None:
    return db.scalar(
        select(BeanLedger).where(
            BeanLedger.user_id == user_id, BeanLedger.biz_type == biz_type, BeanLedger.biz_id == biz_id
        )
    )


def apply_beans(db: DbSession, user_id: int, delta: int, biz_type: str, biz_id: str, remark: str = "") -> tuple[BeanLedger, bool]:
    """幂等写一笔豆变动。返回 (ledger, created)。余额不足抛 InsufficientBeans。

    幂等：同一 (user_id, biz_type, biz_id) 只生效一次；已存在直接返回旧流水。
    并发：靠唯一键 uq_bean_user_biz 兜底，冲突时回滚并返回旧流水。
    """
    existing = get_ledger(db, user_id, biz_type, biz_id)
    if existing is not None:
        return existing, False

    if delta < 0:
        res = db.execute(
            update(User)
            .where(User.id == user_id, User.beans >= -delta)
            .values(beans=User.beans + delta)
        )
        if res.rowcount == 0:
            current = db.scalar(select(User.beans).where(User.id == user_id)) or 0
            raise InsufficientBeans(shortfall=max(0, -delta - current))
    else:
        db.execute(update(User).where(User.id == user_id).values(beans=User.beans + delta))
    balance = db.scalar(select(User.beans).where(User.id == user_id)) or 0
    ledger = BeanLedger(
        user_id=user_id, delta=delta, balance_after=balance, biz_type=biz_type, biz_id=biz_id, remark=remark[:255]
    )
    savepoint = db.begin_nested()
    try:
        db.add(ledger)
        savepoint.commit()
    except IntegrityError:
        savepoint.rollback()
        old = get_ledger(db, user_id, biz_type, biz_id)
        if old is not None:
            return old, False
        raise
    return ledger, True


def grant_register_bonus(db: DbSession, user: User) -> BeanLedger | None:
    bonus = ss.register_bonus(db)
    if bonus <= 0:
        return None
    ledger, _ = apply_beans(db, user.id, bonus, BizType.REGISTER, str(user.id), "新用户注册奖励")
    return ledger


def _streak_days(db: DbSession, user_id: int, today: date) -> int:
    rows = db.scalars(
        select(BeanLedger.biz_id)
        .where(BeanLedger.user_id == user_id, BeanLedger.biz_type == BizType.CHECKIN)
        .order_by(BeanLedger.biz_id.desc())
        .limit(400)
    ).all()
    days: set[date] = set()
    for raw in rows:
        try:
            days.add(date.fromisoformat(raw))
        except ValueError:
            continue
    signed_today = today in days
    cur = today if signed_today else today - timedelta(days=1)
    n = 0
    while cur in days:
        n += 1
        cur -= timedelta(days=1)
    return n + (0 if signed_today else 1)


def streak_days(db: DbSession, user_id: int) -> int:
    """当前连签天数（今天已签：含今天；未签：截至昨天的连续天数 + 1 作为今天签到的预览）。"""
    return _streak_days(db, user_id, today_cn())


def _checkin_reward(db: DbSession, streak: int) -> int:
    base = ss.checkin_bonus(db)
    if not ss.streak_enabled(db):
        return base
    best = None
    for part in settings.checkin_streak_steps.split(","):
        part = part.strip()
        if not part or ":" not in part:
            continue
        d_s, b_s = part.split(":", 1)
        try:
            d, b = int(d_s), int(b_s)
        except ValueError:
            continue
        if streak >= d and (best is None or d > best[0]):
            best = (d, b)
    return max(base, best[1]) if best else base


def do_checkin(db: DbSession, user: User) -> dict:
    """每日签到（Asia/Shanghai 自然日）。返回 {already, gained, balance, streak}。"""
    day = today_cn().isoformat()
    existing = get_ledger(db, user.id, BizType.CHECKIN, day)
    streak = _streak_days(db, user.id, today_cn())
    if existing is not None:
        return {"already": True, "gained": existing.delta, "balance": user.beans, "streak": streak}
    reward = _checkin_reward(db, streak)
    if reward > 0:
        ledger, created = apply_beans(db, user.id, reward, BizType.CHECKIN, day, "每日签到")
        db.commit()
        db.refresh(user)
        return {"already": not created, "gained": ledger.delta if created else 0, "balance": user.beans, "streak": streak}
    db.commit()
    return {"already": False, "gained": 0, "balance": user.beans, "streak": streak}


def checkin_status(db: DbSession, user: User) -> dict:
    day = today_cn().isoformat()
    signed = get_ledger(db, user.id, BizType.CHECKIN, day) is not None
    streak = _streak_days(db, user.id, today_cn())
    preview = 0 if signed else _checkin_reward(db, streak)
    return {"checked_in_today": signed, "streak": streak, "reward_today": preview}


def unlock_resource(db: DbSession, user: User, resource: Resource, free: bool = False) -> tuple[ResourceUnlock, bool]:
    """买断解锁资源。已解锁直接返回；free=True 时不扣豆（免费资源 / 关联课程已购 / 会员免豆下载）。

    余额不足抛 InsufficientBeans。
    """
    existing = db.scalar(
        select(ResourceUnlock).where(ResourceUnlock.user_id == user.id, ResourceUnlock.resource_id == resource.id)
    )
    if existing is not None:
        return existing, False
    price = 0 if free else max(0, resource.price_beans)
    if price > 0:
        apply_beans(db, user.id, -price, BizType.RESOURCE_UNLOCK, str(resource.id), f"解锁资源：{resource.title}")
    unlock = ResourceUnlock(user_id=user.id, resource_id=resource.id, beans_cost=price)
    db.add(unlock)
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        again = db.scalar(
            select(ResourceUnlock).where(ResourceUnlock.user_id == user.id, ResourceUnlock.resource_id == resource.id)
        )
        return again, False
    db.refresh(user)
    return unlock, True


def unlock_skill(db: DbSession, user: User, skill: Skill) -> tuple[SkillUnlock, bool]:
    existing = db.scalar(
        select(SkillUnlock).where(SkillUnlock.user_id == user.id, SkillUnlock.skill_id == skill.id)
    )
    if existing is not None:
        return existing, False
    price = max(0, skill.price_beans)
    if price > 0:
        apply_beans(db, user.id, -price, BizType.SKILL_UNLOCK, str(skill.id), f"解锁技能包：{skill.name}")
    unlock = SkillUnlock(user_id=user.id, skill_id=skill.id, beans_cost=price)
    db.add(unlock)
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        again = db.scalar(
            select(SkillUnlock).where(SkillUnlock.user_id == user.id, SkillUnlock.skill_id == skill.id)
        )
        return again, False
    db.refresh(user)
    return unlock, True


def admin_adjust(db: DbSession, user: User, delta: int, remark: str) -> BeanLedger:
    biz_id = f"adj-{uuid.uuid4().hex[:16]}"
    ledger, _ = apply_beans(db, user.id, delta, BizType.ADMIN_ADJUST, biz_id, remark or "管理员调账")
    db.commit()
    db.refresh(user)
    return ledger


def reconciliate(db: DbSession, user_id: int | None = None) -> list[dict]:
    """对账：users.beans 必须等于 SUM(bean_ledger.delta)。返回不一致的用户列表（空 = 全部一致）。"""
    stmt = (
        select(User.id, User.beans, func.coalesce(func.sum(BeanLedger.delta), 0))
        .outerjoin(BeanLedger, BeanLedger.user_id == User.id)
        .group_by(User.id, User.beans)
    )
    if user_id is not None:
        stmt = stmt.where(User.id == user_id)
    bad = []
    for uid, beans, total in db.execute(stmt).all():
        if int(beans) != int(total):
            bad.append({"user_id": uid, "beans": int(beans), "ledger_sum": int(total)})
    return bad