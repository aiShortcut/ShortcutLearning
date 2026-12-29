"""订单 + 微信支付（Native）+ 模拟支付 + 回调。"""
from __future__ import annotations

import secrets
from datetime import timedelta

from fastapi import APIRouter, Body, Depends, Request
from fastapi.responses import JSONResponse
from sqlalchemy import select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session as DbSession

from .. import access, members, payments
from .. import settings_store as ss
from ..config import settings
from ..db import get_db
from ..deps import api_error, get_current_user
from ..models import Camp, ContentStatus, Course, MemberLevel, Order, OrderSource, OrderStatus, OrderType, PayCallback, User
from ..security import now_cn, utcnow

router = APIRouter(prefix="/api")


def _new_order_no() -> str:
    return now_cn().strftime("%Y%m%d%H%M%S") + secrets.token_hex(3)


def close_expired_orders(db: DbSession) -> int:
    hours = ss.order_expire_hours(db)
    cutoff = utcnow() - timedelta(hours=hours)
    res = db.execute(
        update(Order)
        .where(Order.status == OrderStatus.PENDING, Order.created_at < cutoff)
        .values(status=OrderStatus.CLOSED, closed_at=utcnow())
    )
    db.commit()
    return int(res.rowcount or 0)


def mark_paid(db: DbSession, order: Order, trade_no: str, raw_body: str = "") -> str:
    """幂等置已付：返回 ok / duplicate / ignored。"""
    cb = PayCallback(order_no=order.order_no, trade_no=trade_no, raw_body=raw_body[:20000])
    db.add(cb)
    try:
        db.flush()
    except IntegrityError:
        db.rollback()
        return "duplicate"
    if order.status == OrderStatus.PENDING:
        order.status = OrderStatus.PAID
        order.paid_at = utcnow()
        # 会员订单：同事务履约（order_id 唯一键保证幂等；抛错则整单回滚，等待回调重试）
        if order.order_type == OrderType.MEMBER:
            members.fulfill_member_order(db, order)
        elif order.order_type == OrderType.CAMP:
            from .camps import fulfill_camp_order
            fulfill_camp_order(db, order)
        db.commit()
        return "ok"
    db.commit()
    return "ignored"


def order_dict(order: Order, course: Course | None = None, now=None, level: MemberLevel | None = None,
               camp: Camp | None = None) -> dict:
    now = now or utcnow()
    expires_at = order.created_at + timedelta(hours=48)
    return {
        "order_no": order.order_no,
        "order_type": order.order_type or OrderType.COURSE,
        "course_id": order.course_id,
        "camp_id": order.camp_id,
        "level_id": order.level_id,
        "period_type": order.period_type,
        "amount_cents": order.amount_cents,
        "status": order.status,
        "source": order.source or OrderSource.ONLINE,
        "operator_id": order.operator_id,
        "remark": order.remark or "",
        "voucher_key": order.voucher_key,
        "code_url": order.code_url,
        "created_at": order.created_at.isoformat() + "Z",
        "paid_at": order.paid_at.isoformat() + "Z" if order.paid_at else None,
        "expires_at": expires_at.isoformat() + "Z",
        "course": {"id": course.id, "title": course.title, "cover": course.cover, "type": course.type} if course else None,
        "camp": {"id": camp.id, "title": camp.title, "slug": camp.slug, "cover": camp.cover, "color": camp.color} if camp else None,
        "level": (
            {"id": level.id, "name": level.name, "rank": level.rank, "period_type": level.period_type}
            if level is not None else None
        ),
    }


def order_dict_with_level(db: DbSession, order: Order, course: Course | None = None) -> dict:
    """带会员等级信息的订单序列化（会员订单用）。"""
    level = db.get(MemberLevel, order.level_id) if order.level_id else None
    camp = db.get(Camp, order.camp_id) if order.camp_id else None
    return order_dict(order, course, level=level, camp=camp)


@router.post("/orders")
def create_order(payload: dict = Body(...), user: User = Depends(get_current_user), db: DbSession = Depends(get_db)):
    try:
        course_id = int(payload.get("course_id"))
    except (TypeError, ValueError):
        raise api_error(400, "invalid_course", "缺少 course_id")
    close_expired_orders(db)
    course = db.get(Course, course_id)
    if course is None or course.status != ContentStatus.ON:
        raise api_error(404, "course_not_found", "课程不存在或已下架")
    state = access.access_state(db, user, course)
    if state["purchased"]:
        raise api_error(409, "already_purchased", "你已购买该课程，可直接学习")

    # 同一用户同一课程只保留一条待付单：旧的直接关闭
    olds = db.scalars(
        select(Order).where(Order.user_id == user.id, Order.course_id == course.id, Order.status == OrderStatus.PENDING)
    ).all()
    for o in olds:
        o.status = OrderStatus.CLOSED
        o.closed_at = utcnow()
    db.flush()

    order = Order(
        order_no=_new_order_no(), user_id=user.id, course_id=course.id, order_type=OrderType.COURSE,
        amount_cents=course.price_cents, source=OrderSource.ONLINE,
    )
    db.add(order)
    db.flush()
    if course.price_cents <= 0:
        # 免费课程：直接按已付处理
        order.status = OrderStatus.PAID
        order.paid_at = utcnow()
        db.commit()
        return order_dict(order, course)

    try:
        order.code_url = payments.create_native_code_url(order.order_no, f"{ss.site_name(db)}-{course.title}", course.price_cents)
    except Exception as exc:  # 下单失败：关单并透出原因
        order.status = OrderStatus.CLOSED
        order.closed_at = utcnow()
        db.commit()
        raise api_error(502, "pay_create_failed", f"支付下单失败：{exc}")
    db.commit()
    return order_dict(order, course)


def _own_order(db: DbSession, user: User, order_no: str) -> Order:
    order = db.scalar(select(Order).where(Order.order_no == order_no))
    if order is None or order.user_id != user.id:
        raise api_error(404, "order_not_found", "订单不存在")
    return order


@router.get("/orders/{order_no}")
def get_order(order_no: str, user: User = Depends(get_current_user), db: DbSession = Depends(get_db)):
    order = _own_order(db, user, order_no)
    course = db.get(Course, order.course_id) if order.course_id else None
    return order_dict_with_level(db, order, course)


@router.post("/orders/{order_no}/close")
def close_order(order_no: str, user: User = Depends(get_current_user), db: DbSession = Depends(get_db)):
    order = _own_order(db, user, order_no)
    if order.status != OrderStatus.PENDING:
        raise api_error(409, "order_not_pending", "只有待支付订单可以关闭")
    order.status = OrderStatus.CLOSED
    order.closed_at = utcnow()
    db.commit()
    return order_dict(order)


@router.post("/pay/mock/{order_no}")
def mock_pay(order_no: str, user: User = Depends(get_current_user), db: DbSession = Depends(get_db)):
    if not payments.is_mock():
        raise api_error(404, "not_found", "模拟支付未开启")
    order = _own_order(db, user, order_no)
    if order.status == OrderStatus.PAID:
        return {"ok": True, "status": order.status, "already": True}
    if order.status != OrderStatus.PENDING:
        raise api_error(409, "order_closed", "订单已关闭，请重新下单")
    mark_paid(db, order, trade_no=f"MOCK-{order.order_no}")
    db.refresh(order)
    return {"ok": True, "status": order.status, "already": False}


@router.post("/pay/wechat/notify")
async def wechat_notify(request: Request, db: DbSession = Depends(get_db)):
    raw = await request.body()
    headers = {k.lower(): v for k, v in request.headers.items()}
    try:
        data = payments.decrypt_notify(raw, headers)
    except Exception as exc:
        return JSONResponse(status_code=400, content={"code": "FAIL", "message": f"验签或解密失败：{exc}"})
    order_no = data.get("out_trade_no") or ""
    trade_no = data.get("transaction_id") or ""
    trade_state = data.get("trade_state") or ""
    total = (data.get("amount") or {}).get("total")
    order = db.scalar(select(Order).where(Order.order_no == order_no))
    if order is None:
        return JSONResponse(status_code=404, content={"code": "FAIL", "message": "订单不存在"})
    if trade_state != "SUCCESS":
        return JSONResponse(status_code=200, content={"code": "SUCCESS", "message": "已忽略非成功状态"})
    if total is not None and int(total) != int(order.amount_cents):
        return JSONResponse(status_code=400, content={"code": "FAIL", "message": "金额不一致"})
    mark_paid(db, order, trade_no or f"WX-{order_no}", raw.decode("utf-8", "ignore"))
    return {"code": "SUCCESS", "message": "成功"}


@router.get("/me/orders")
def my_orders(user: User = Depends(get_current_user), db: DbSession = Depends(get_db)):
    rows = list(db.scalars(select(Order).where(Order.user_id == user.id).order_by(Order.id.desc()).limit(200)).all())
    # 展示层：同一课程只保留最新一条有效单（已付优先），其它为历史；会员订单每单独立保留
    latest: dict[tuple, Order] = {}
    for o in rows:
        if o.order_type == OrderType.MEMBER:
            key = ("member", o.id)
        elif o.order_type == OrderType.CAMP:
            key = ("camp", o.camp_id)
        else:
            key = ("course", o.course_id)
        cur = latest.get(key)
        if cur is None:
            latest[key] = o
        elif cur.status != OrderStatus.PAID and o.status == OrderStatus.PAID:
            latest[key] = o
    latest_ids = {o.id for o in latest.values()}
    items = []
    for o in rows:
        course = db.get(Course, o.course_id) if o.course_id else None
        d = order_dict_with_level(db, o, course)
        d["is_latest"] = o.id in latest_ids
        items.append(d)
    return {"items": items}