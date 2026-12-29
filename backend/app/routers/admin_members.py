"""管理端会员接口：会员等级卡、权益字典开关、等级权益矩阵、人工开通（线下转账）、会员记录。"""
from __future__ import annotations

from datetime import datetime

from fastapi import APIRouter, Body, Depends, Query
from sqlalchemy import select
from sqlalchemy.orm import Session as DbSession

from .. import members, sessions
from ..db import get_db
from ..deps import api_error, audit, require_admin
from ..models import (
    ContentStatus,
    Course,
    LevelEntitlement,
    MemberEntitlement,
    MemberLevel,
    Order,
    OrderSource,
    OrderStatus,
    OrderType,
    PeriodType,
    SessionRevokeReason,
    User,
    UserMembership,
)
from ..security import utcnow
from .orders import _new_order_no, order_dict_with_level

router = APIRouter(prefix="/api/admin")

PERIOD_TYPES = (PeriodType.YEARLY, PeriodType.LIFETIME)
LEVEL_STATUS = ("on", "off")


def _int_field(value, field: str, default: int | None = None) -> int:
    if value is None or value == "":
        if default is not None:
            return default
        raise api_error(400, "invalid_field", f"{field} 不能为空")
    try:
        return int(value)
    except (TypeError, ValueError):
        raise api_error(400, "invalid_field", f"{field} 必须是整数")


def _validate_level_payload(payload: dict, creating: bool) -> dict:
    out: dict = {}
    if creating or "name" in payload:
        name = str(payload.get("name") or "").strip()
        if not name:
            raise api_error(400, "invalid_name", "等级名称不能为空")
        out["name"] = name[:60]
    if creating or "rank" in payload:
        rank = _int_field(payload.get("rank"), "rank", 0 if creating else None)  # type: ignore[arg-type]
        if rank < 1 or rank > 99:
            raise api_error(400, "invalid_rank", "等级 rank 必须在 1–99 之间")
        out["rank"] = rank
    if creating or "price_cents" in payload:
        price = _int_field(payload.get("price_cents"), "price_cents", 0)  # type: ignore[arg-type]
        if price < 0:
            raise api_error(400, "invalid_price", "价格不能为负数")
        out["price_cents"] = price
    if creating or "period_type" in payload:
        period = str(payload.get("period_type") or "").strip().lower()
        if period not in PERIOD_TYPES:
            raise api_error(400, "invalid_period_type", "周期仅支持 yearly / lifetime")
        out["period_type"] = period
    if creating or "status" in payload:
        status = str(payload.get("status") or "on").strip().lower()
        if status not in LEVEL_STATUS:
            raise api_error(400, "invalid_status", "状态仅支持 on / off")
        out["status"] = status
    for key in ("subtitle", "description"):
        if creating or key in payload:
            out[key] = str(payload.get(key) or "").strip()[: (120 if key == "subtitle" else 255)]
    if creating or "sort" in payload:
        out["sort"] = _int_field(payload.get("sort"), "sort", 0)  # type: ignore[arg-type]
    return out


# --------------------------------------------------------------------------- 等级卡

@router.get("/member/levels")
def admin_member_levels(_: User = Depends(require_admin), db: DbSession = Depends(get_db)):
    rows = db.scalars(
        select(MemberLevel).order_by(MemberLevel.rank.asc(), MemberLevel.sort.asc(), MemberLevel.id.asc())
    ).all()
    return {"items": [members.level_dict(l) for l in rows]}


@router.post("/member/levels")
def admin_member_level_create(payload: dict = Body(...), admin: User = Depends(require_admin), db: DbSession = Depends(get_db)):
    data = _validate_level_payload(payload, creating=True)
    level = MemberLevel(**data)
    db.add(level)
    db.commit()
    db.refresh(level)
    audit(db, admin, "member.level.create", str(level.id), **data)
    return members.level_dict(level)


@router.patch("/member/levels/{level_id}")
def admin_member_level_update(level_id: int, payload: dict = Body(...), admin: User = Depends(require_admin), db: DbSession = Depends(get_db)):
    level = db.get(MemberLevel, level_id)
    if level is None:
        raise api_error(404, "level_not_found", "会员等级不存在")
    data = _validate_level_payload(payload, creating=False)
    changed = []
    for k, v in data.items():
        if getattr(level, k) != v:
            setattr(level, k, v)
            changed.append(k)
    db.commit()
    db.refresh(level)
    if changed:
        audit(db, admin, "member.level.update", str(level.id), fields=changed)
    return members.level_dict(level)


# --------------------------------------------------------------------------- 权益字典 / 矩阵

@router.get("/member/entitlements")
def admin_entitlements(_: User = Depends(require_admin), db: DbSession = Depends(get_db)):
    rows = db.scalars(
        select(MemberEntitlement).order_by(MemberEntitlement.sort.asc(), MemberEntitlement.code.asc())
    ).all()
    return {"items": [members.entitlement_dict(e) for e in rows]}


@router.put("/member/entitlements")
def admin_entitlements_update(payload: dict = Body(...), admin: User = Depends(require_admin), db: DbSession = Depends(get_db)):
    items = payload.get("items")
    if not isinstance(items, list) or not items:
        raise api_error(400, "invalid_items", "items 不能为空")
    changed: list[str] = []
    by_code = {e.code: e for e in db.scalars(select(MemberEntitlement)).all()}
    for raw in items:
        if not isinstance(raw, dict):
            raise api_error(400, "invalid_items", "items 格式错误")
        code = str(raw.get("code") or "").strip()
        ent = by_code.get(code)
        if ent is None:
            raise api_error(400, "unknown_code", f"未知权益 code：{code}（新增 code 需要代码支持）")
        if "enabled" in raw:
            enabled = raw["enabled"]
            enabled = enabled if isinstance(enabled, bool) else str(enabled).strip().lower() in ("1", "true", "on", "yes")
            if ent.enabled != enabled:
                ent.enabled = enabled
                changed.append(f"{code}.enabled")
        if "name" in raw:
            name = str(raw.get("name") or "").strip()[:60]
            if not name:
                raise api_error(400, "invalid_name", "权益名称不能为空")
            if ent.name != name:
                ent.name = name
                changed.append(f"{code}.name")
        if "description" in raw:
            desc = str(raw.get("description") or "").strip()[:255]
            if ent.description != desc:
                ent.description = desc
                changed.append(f"{code}.description")
        if "sort" in raw:
            sort = _int_field(raw.get("sort"), "sort", 0)
            if ent.sort != sort:
                ent.sort = sort
                changed.append(f"{code}.sort")
    db.commit()
    if changed:
        audit(db, admin, "member.entitlement.update", "dictionary", fields=changed)
    rows = db.scalars(select(MemberEntitlement).order_by(MemberEntitlement.sort.asc(), MemberEntitlement.code.asc())).all()
    return {"items": [members.entitlement_dict(e) for e in rows]}


@router.get("/member/level-entitlements")
def admin_level_entitlements(_: User = Depends(require_admin), db: DbSession = Depends(get_db)):
    m = members.build_matrix(db)
    levels = db.scalars(select(MemberLevel).order_by(MemberLevel.rank.asc(), MemberLevel.sort.asc(), MemberLevel.id.asc())).all()
    return {
        "ranks": m["ranks"],
        "columns": m["columns"],
        "entitlements": [
            {"code": r["code"], "name": r["name"], "description": r["description"], "enabled": r["enabled"], "sort": r["sort"]}
            for r in m["rows"]
        ],
        "items": m["config"],
        "matrix": {"rows": m["rows"]},
        "levels": [members.level_dict(l) for l in levels],
    }


@router.put("/member/level-entitlements")
def admin_level_entitlements_update(payload: dict = Body(...), admin: User = Depends(require_admin), db: DbSession = Depends(get_db)):
    items = payload.get("items")
    if not isinstance(items, list):
        raise api_error(400, "invalid_items", "items 必须是数组")
    codes = {e.code for e in db.scalars(select(MemberEntitlement)).all()}
    cleaned: list[dict] = []
    seen: set[tuple[int, str]] = set()
    for raw in items:
        if not isinstance(raw, dict):
            raise api_error(400, "invalid_items", "items 格式错误")
        rank = _int_field(raw.get("rank"), "rank", None)  # type: ignore[arg-type]
        if rank < 0 or rank > 99:
            raise api_error(400, "invalid_rank", "rank 必须在 0–99 之间")
        code = str(raw.get("code") or "").strip()
        if code not in codes:
            raise api_error(400, "unknown_code", f"未知权益 code：{code}")
        if (rank, code) in seen:
            raise api_error(400, "duplicate_cell", f"重复配置：rank={rank} code={code}")
        seen.add((rank, code))
        text_only = raw.get("text_only", True)
        text_only = text_only if isinstance(text_only, bool) else str(text_only).strip().lower() in ("1", "true", "on", "yes")
        custom_text = str(raw.get("custom_text") or "").strip()[:120]
        cleaned.append({"rank": rank, "code": code, "text_only": text_only, "custom_text": custom_text})
    for row in db.scalars(select(LevelEntitlement)).all():
        db.delete(row)
    db.flush()
    for item in cleaned:
        db.add(LevelEntitlement(**item))
    db.commit()
    audit(db, admin, "member.level_entitlement.update", "matrix", count=len(cleaned))
    return admin_level_entitlements(db=db)


# --------------------------------------------------------------------------- 人工开通（线下转账）

def _parse_paid_at(raw) -> datetime:
    if not raw:
        return utcnow()
    try:
        val = str(raw).strip().replace("Z", "+00:00")
        dt = datetime.fromisoformat(val)
        if dt.tzinfo is not None:
            from datetime import timezone

            dt = dt.astimezone(timezone.utc).replace(tzinfo=None)
        return dt
    except Exception:
        raise api_error(400, "invalid_paid_at", "paid_at 时间格式无效")


@router.post("/orders/manual")
def admin_manual_grant(payload: dict = Body(...), admin: User = Depends(require_admin), db: DbSession = Depends(get_db)):
    """线下转账人工开通：写一条 source=offline 的已支付订单并立即开权限（单课 / 会员）。"""
    user_id = _int_field(payload.get("user_id"), "user_id", None)  # type: ignore[arg-type]
    target = db.get(User, user_id)
    if target is None:
        raise api_error(404, "user_not_found", "用户不存在")
    order_type = str(payload.get("order_type") or "").strip().lower()
    if order_type not in (OrderType.COURSE, OrderType.MEMBER):
        raise api_error(400, "invalid_order_type", "开通类型仅支持 course / member")
    remark = str(payload.get("remark") or "").strip()
    if not remark:
        raise api_error(400, "remark_required", "请填写转账备注/凭证说明")
    voucher_key = payload.get("voucher_key")
    voucher_key = str(voucher_key).strip()[:255] if voucher_key else None

    if order_type == OrderType.COURSE:
        course_id = _int_field(payload.get("course_id"), "course_id", None)  # type: ignore[arg-type]
        course = db.get(Course, course_id)
        if course is None:
            raise api_error(404, "course_not_found", "课程不存在")
        amount = _int_field(payload.get("amount_cents"), "amount_cents", course.price_cents)  # type: ignore[arg-type]
        if amount < 0:
            raise api_error(400, "invalid_amount", "金额不能为负数")
        order = Order(
            order_no=_new_order_no(), user_id=target.id, course_id=course.id,
            order_type=OrderType.COURSE, amount_cents=amount, status=OrderStatus.PAID,
            source=OrderSource.OFFLINE, operator_id=admin.id, remark=remark[:255], voucher_key=voucher_key,
            paid_at=_parse_paid_at(payload.get("paid_at")),
        )
        db.add(order)
        db.flush()
        db.commit()
        db.refresh(order)
        audit(db, admin, "order.manual_grant", order.order_no, order_type="course", user_id=target.id,
              course_id=course.id, amount_cents=amount)
        return {"ok": True, "order": order_dict_with_level(db, order, course), "membership": None}

    # 会员
    level_id = _int_field(payload.get("level_id"), "level_id", None)  # type: ignore[arg-type]
    level = db.get(MemberLevel, level_id)
    members.validate_member_order(db, target, level)
    amount = _int_field(payload.get("amount_cents"), "amount_cents", level.price_cents)  # type: ignore[arg-type]
    if amount < 0:
        raise api_error(400, "invalid_amount", "金额不能为负数")
    order = Order(
        order_no=_new_order_no(), user_id=target.id, course_id=None,
        order_type=OrderType.MEMBER, level_id=level.id, period_type=level.period_type,
        amount_cents=amount, status=OrderStatus.PAID,
        source=OrderSource.OFFLINE, operator_id=admin.id, remark=remark[:255], voucher_key=voucher_key,
        paid_at=_parse_paid_at(payload.get("paid_at")),
    )
    db.add(order)
    db.flush()
    membership = members.fulfill_member_order(db, order)
    db.commit()
    db.refresh(order)
    db.refresh(membership)
    audit(db, admin, "order.manual_grant", order.order_no, order_type="member", user_id=target.id,
          level_id=level.id, amount_cents=amount, membership_id=membership.id)
    return {
        "ok": True,
        "order": order_dict_with_level(db, order, None),
        "membership": members.membership_dict(membership),
    }


# --------------------------------------------------------------------------- 会员记录

@router.get("/memberships")
def admin_memberships(user_id: int = 0, status: str = "", limit: int = Query(100, ge=1, le=300),
                      _: User = Depends(require_admin), db: DbSession = Depends(get_db)):
    stmt = select(UserMembership).order_by(UserMembership.id.desc())
    if user_id:
        stmt = stmt.where(UserMembership.user_id == user_id)
    rows = list(db.scalars(stmt.limit(300)).all())
    now = utcnow()
    users = {u.id: u for u in db.scalars(select(User).where(User.id.in_({m.user_id for m in rows}))).all()} if rows else {}
    items = []
    for m in rows:
        active = m.revoked_at is None and m.start_at <= now and (m.expire_at is None or m.expire_at > now)
        st = "revoked" if m.revoked_at is not None else ("active" if active else ("scheduled" if m.start_at > now else "expired"))
        if status and st != status:
            continue
        d = members.membership_dict(m)
        u = users.get(m.user_id)
        d.update({
            "status": st,
            "user": {"id": u.id, "nickname": u.nickname, "phone": u.phone} if u else None,
        })
        items.append(d)
    return {"items": items[:limit], "total": len(items)}


@router.post("/memberships/{membership_id}/revoke")
def admin_membership_revoke(membership_id: int, admin: User = Depends(require_admin), db: DbSession = Depends(get_db)):
    m = db.get(UserMembership, membership_id)
    if m is None:
        raise api_error(404, "membership_not_found", "会员记录不存在")
    if m.revoked_at is None:
        m.revoked_at = utcnow()
        db.commit()
    audit(db, admin, "membership.revoke", str(m.id), user_id=m.user_id)
    db.refresh(m)
    return {"ok": True, "membership": members.membership_dict(m)}


# --------------------------------------------------------------------------- 在线终端（user_sessions）

@router.get("/sessions")
def admin_sessions(user_id: int = 0, _: User = Depends(require_admin), db: DbSession = Depends(get_db)):
    rows = sessions.list_active_sessions(db, user_id or None)
    users = {u.id: u for u in db.scalars(select(User).where(User.id.in_({s.user_id for s in rows}))).all()} if rows else {}
    return {"items": [sessions.session_dict(s, users.get(s.user_id)) for s in rows], "total": len(rows)}


@router.post("/sessions/{session_id}/kick")
def admin_session_kick(session_id: int, admin: User = Depends(require_admin), db: DbSession = Depends(get_db)):
    row = sessions.revoke_session(db, session_id, SessionRevokeReason.KICKED_ADMIN)
    if row is None:
        raise api_error(404, "session_not_found", "会话不存在")
    audit(db, admin, "session.kick", str(row.id), user_id=row.user_id)
    return {"ok": True, "session": sessions.session_dict(row)}


@router.post("/sessions/kick-user")
def admin_kick_user(payload: dict = Body(...), admin: User = Depends(require_admin), db: DbSession = Depends(get_db)):
    user_id = _int_field(payload.get("user_id"), "user_id", None)  # type: ignore[arg-type]
    target = db.get(User, user_id)
    if target is None:
        raise api_error(404, "user_not_found", "用户不存在")
    n = sessions.revoke_user_sessions(db, user_id, SessionRevokeReason.KICKED_ADMIN)
    audit(db, admin, "session.kick_user", str(user_id), revoked=n)
    return {"ok": True, "revoked": n}