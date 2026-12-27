"""效率豆：签到、余额与明细。"""
from __future__ import annotations

from fastapi import APIRouter, Depends, Query
from sqlalchemy import func, select
from sqlalchemy.orm import Session as DbSession

from .. import beans
from .. import settings_store as ss
from ..db import get_db
from ..deps import get_current_user
from ..models import BeanLedger, User

router = APIRouter(prefix="/api")


@router.post("/checkin")
def checkin(user: User = Depends(get_current_user), db: DbSession = Depends(get_db)):
    result = beans.do_checkin(db, user)
    if result["already"]:
        return {"ok": True, "already": True, "gained": 0, "today_gained": result["gained"],
                "balance": result["balance"], "streak": result["streak"], "message": "今日已签到"}
    return {"ok": True, "already": False, "gained": result["gained"], "balance": result["balance"],
            "streak": result["streak"], "message": f"签到成功 +{result['gained']} 效率豆"}


@router.get("/me/checkin")
def checkin_status(user: User = Depends(get_current_user), db: DbSession = Depends(get_db)):
    st = beans.checkin_status(db, user)
    st["bonus_beans"] = ss.checkin_bonus(db)
    st["streak_enabled"] = ss.streak_enabled(db)
    return st


@router.get("/me/beans")
def my_beans(
    limit: int = Query(30, ge=1, le=100),
    offset: int = Query(0, ge=0),
    user: User = Depends(get_current_user),
    db: DbSession = Depends(get_db),
):
    total = db.scalar(select(func.count()).select_from(BeanLedger).where(BeanLedger.user_id == user.id)) or 0
    rows = db.scalars(
        select(BeanLedger).where(BeanLedger.user_id == user.id)
        .order_by(BeanLedger.id.desc()).offset(offset).limit(limit)
    ).all()
    return {
        "balance": user.beans,
        "total": total,
        "items": [
            {"id": r.id, "delta": r.delta, "balance_after": r.balance_after, "biz_type": r.biz_type,
             "remark": r.remark, "created_at": r.created_at.isoformat() + "Z"}
            for r in rows
        ],
    }