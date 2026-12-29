"""课程权限：已购判定、有效期、试看边界（视频按秒累计 / 图文按章）+ 会员免费看课判定。

鉴权优先级（需求规则 5）：已支付单课订单（未过期） > 课程 member_free + 有效会员（rank 达标且权益启用） > 试看 / 单课购买。
"""
from __future__ import annotations

from datetime import datetime, timedelta

from sqlalchemy import select
from sqlalchemy.orm import Session as DbSession

from . import members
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
    """返回访问态。

    兼容字段：purchased=是否有全量访问（单课已付 或 会员免费），expired/expires_at/order_no 为单课订单口径。
    扩展字段：order_purchased=单课已付有效；member_ok=会员免费放行；via=order|member|None；
              member_free / member_free_level 课程配置；member_rank 用户有效会员 rank。
    """
    state = {
        "purchased": False, "expired": False, "expires_at": None, "order_no": None,
        "order_purchased": False, "member_ok": False, "via": None,
        "member_free": bool(getattr(course, "member_free", False)),
        "member_free_level": int(getattr(course, "member_free_level", 1) or 1),
        "member_rank": 0,
    }
    if user is None:
        return state

    order = paid_order(db, user.id, course.id)
    if order is not None:
        exp = order_expiry(order, course)
        now = utcnow()
        expired = exp is not None and exp <= now
        state.update({
            "expired": expired,
            "expires_at": exp.isoformat() + "Z" if exp else None,
            "order_no": order.order_no,
            "order_purchased": not expired,
        })
    member_ok, member_rank = members.course_member_ok(db, user, course)
    state["member_ok"] = member_ok
    state["member_rank"] = member_rank
    state["purchased"] = state["order_purchased"] or member_ok
    if state["order_purchased"]:
        state["via"] = "order"
    elif member_ok:
        state["via"] = "member"
    return state


def locked_error(db: DbSession, user: User | None, course: Course, state: dict | None = None, action: str = "学习"):
    """锁定时的错误：会员免费课程提示开通/升级会员（member_required），否则提示购买单课（locked）。"""
    from .deps import api_error

    state = state or access_state(db, user, course)
    if course.member_free and not state.get("member_ok"):
        need = int(course.member_free_level or 1)
        from .members import level_label

        label = level_label(db, need)
        rank = int(state.get("member_rank") or 0)
        if rank > 0:
            msg = f"当前会员等级不足，升级{label}及以上会员后可免费{action}"
        else:
            msg = f"开通{label}及以上会员后可免费{action}"
        return api_error(
            403, "member_required", msg,
            min_level=need, min_level_name=label, member_rank=rank,
        )
    return api_error(403, "locked", f"请先购买课程后{action}")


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