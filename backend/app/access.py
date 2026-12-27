"""课程权限：已购判定、有效期、试看边界（视频按秒累计 / 图文按章）。"""
from __future__ import annotations

from datetime import datetime, timedelta

from sqlalchemy import select
from sqlalchemy.orm import Session as DbSession

from . import settings_store as ss
from .models import Chapter, Course, Order, OrderStatus, User
from .security import utcnow


def paid_order(db: DbSession, user_id: int, course_id: int) -> Order | None:
    """最新一条已支付订单（未关闭、未退款）。"""
    return db.scalar(
        select(Order)
        .where(Order.user_id == user_id, Order.course_id == course_id, Order.status == OrderStatus.PAID)
        .order_by(Order.paid_at.desc(), Order.id.desc())
        .limit(1)
    )


def order_expiry(order: Order, course: Course) -> datetime | None:
    if course.valid_days and course.valid_days > 0 and order.paid_at is not None:
        return order.paid_at + timedelta(days=course.valid_days)
    return None


def access_state(db: DbSession, user: User | None, course: Course) -> dict:
    """返回 {purchased, expired, expires_at}。purchased=True 仅当已付且未过期。"""
    if user is None:
        return {"purchased": False, "expired": False, "expires_at": None, "order_no": None}
    order = paid_order(db, user.id, course.id)
    if order is None:
        return {"purchased": False, "expired": False, "expires_at": None, "order_no": None}
    exp = order_expiry(order, course)
    now = utcnow()
    expired = exp is not None and exp <= now
    return {
        "purchased": not expired,
        "expired": expired,
        "expires_at": exp.isoformat() + "Z" if exp else None,
        "order_no": order.order_no,
    }


def active_chapters(db: DbSession, course_id: int) -> list[Chapter]:
    return list(
        db.scalars(
            select(Chapter)
            .where(Chapter.course_id == course_id, Chapter.is_active == True)  # noqa: E712
            .order_by(Chapter.sort.asc(), Chapter.id.asc())
        ).all()
    )


def plan_for_chapters(db: DbSession, user: User | None, course: Course, chapters: list[Chapter]) -> list[dict]:
    """给每章算访问级别：mode = full（整章可看）/ trial（视频试看前 trial_end 秒）/ locked。"""
    state = access_state(db, user, course)
    full_all = state["purchased"]
    result: list[dict] = []
    if course.type == "article":
        free_n = max(0, int(course.trial_chapters or 0))
        for idx, ch in enumerate(chapters):
            allowed = full_all or ch.is_trial or idx < free_n
            result.append({"mode": "full" if allowed else "locked", "trial_end": None})
        return result

    trial_total = int(course.trial_seconds if course.trial_seconds is not None else ss.trial_seconds_default(db))
    if trial_total < 0:
        trial_total = 0
    consumed = 0
    for ch in chapters:
        dur = max(0, int(ch.duration_sec or 0))
        if full_all or ch.is_trial:
            result.append({"mode": "full", "trial_end": None})
        else:
            allowed = max(0, min(trial_total - consumed, dur))
            if allowed <= 0:
                result.append({"mode": "locked", "trial_end": None})
            else:
                result.append({"mode": "trial", "trial_end": allowed})
        consumed += dur
    return result