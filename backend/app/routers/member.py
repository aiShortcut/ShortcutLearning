"""前台会员接口：/api/member/plans、/api/member/orders、/api/me/membership。"""
from __future__ import annotations

from fastapi import APIRouter, Body, Depends
from sqlalchemy import select
from sqlalchemy.orm import Session as DbSession

from .. import beans, members, payments
from .. import settings_store as ss
from ..config import settings
from ..db import get_db
from ..deps import api_error, get_current_user, get_optional_user
from ..models import (
    ContentStatus,
    Course,
    MemberLevel,
    Order,
    OrderSource,
    OrderStatus,
    OrderType,
    User,
    UserMembership,
)
from ..security import utcnow
from .orders import _new_order_no, close_expired_orders, order_dict_with_level

router = APIRouter(prefix="/api")


@router.get("/member/plans")
def member_plans(user: User | None = Depends(get_optional_user), db: DbSession = Depends(get_db)):
    return members.plans_payload(db, user.id if user else None)


@router.post("/member/orders")
def create_member_order(payload: dict = Body(...), user: User = Depends(get_current_user), db: DbSession = Depends(get_db)):
    try:
        level_id = int(payload.get("level_id"))
    except (TypeError, ValueError):
        raise api_error(400, "invalid_level", "缺少 level_id")
    close_expired_orders(db)
    level = db.get(MemberLevel, level_id)
    members.validate_member_order(db, user, level)

    # 同一用户同一等级只保留一条待付会员单：旧的直接关闭
    olds = db.scalars(
        select(Order).where(
            Order.user_id == user.id, Order.order_type == OrderType.MEMBER, Order.level_id == level.id,
            Order.status == OrderStatus.PENDING,
        )
    ).all()
    for o in olds:
        o.status = OrderStatus.CLOSED
        o.closed_at = utcnow()
    db.flush()

    order = Order(
        order_no=_new_order_no(),
        user_id=user.id,
        course_id=None,
        order_type=OrderType.MEMBER,
        level_id=level.id,
        period_type=level.period_type,
        amount_cents=level.price_cents,
        source=OrderSource.ONLINE,
    )
    db.add(order)
    db.flush()
    if level.price_cents <= 0:
        order.status = OrderStatus.PAID
        order.paid_at = utcnow()
        members.fulfill_member_order(db, order)
        db.commit()
        return order_dict_with_level(db, order, None)
    try:
        order.code_url = payments.create_native_code_url(
            order.order_no, f"{ss.site_name(db)}-{level.name}", level.price_cents
        )
    except Exception as exc:
        order.status = OrderStatus.CLOSED
        order.closed_at = utcnow()
        db.commit()
        raise api_error(502, "pay_create_failed", f"支付下单失败：{exc}")
    db.commit()
    return order_dict_with_level(db, order, None)


@router.get("/me/membership")
def my_membership(user: User = Depends(get_current_user), db: DbSession = Depends(get_db)):
    rows = list(db.scalars(
        select(UserMembership).where(UserMembership.user_id == user.id).order_by(UserMembership.id.desc()).limit(100)
    ).all())
    current = members.current_membership(db, user.id)
    return {
        "current": current,
        "memberships": [members.membership_dict(m) for m in rows],
        "entitlements": members.effective_entitlements(db, user.id),
        "beans": user.beans,
        "checkin": beans.checkin_status(db, user),
    }