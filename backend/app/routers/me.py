"""我的：概览 / 我的课程 / 我的资源 / 我的技能包。"""
from __future__ import annotations

from fastapi import APIRouter, Depends
from sqlalchemy import select
from sqlalchemy.orm import Session as DbSession

from .. import access, beans
from ..db import get_db
from ..deps import get_current_user
from ..models import (
    CampEnrollment,
    CampEnrollStatus,
    Chapter,
    ContentStatus,
    Course,
    LearnProgress,
    Order,
    OrderStatus,
    Resource,
    ResourceUnlock,
    Skill,
    SkillUnlock,
    User,
)
from ..serializers import (
    resource_card,
    skill_brief,
    skill_card,
    unlocked_resource_ids,
    unlocked_skill_ids,
)
from .auth import user_dict

router = APIRouter(prefix="/api/me")


def _my_courses(db: DbSession, user: User) -> list[dict]:
    orders = db.scalars(
        select(Order).where(Order.user_id == user.id, Order.status == OrderStatus.PAID).order_by(Order.paid_at.desc(), Order.id.desc())
    ).all()
    seen: set[int] = set()
    result: list[dict] = []
    for o in orders:
        if o.course_id in seen:
            continue
        seen.add(o.course_id)
        course = db.get(Course, o.course_id)
        if course is None:
            continue
        state = access.access_state(db, user, course)
        chapters = access.active_chapters(db, course.id)
        ids = [c.id for c in chapters]
        done = 0
        if ids:
            done = len(db.scalars(
                select(LearnProgress.id).where(
                    LearnProgress.user_id == user.id, LearnProgress.chapter_id.in_(ids), LearnProgress.completed == True  # noqa: E712
                )
            ).all())
        total_sec = sum(c.duration_sec or 0 for c in chapters)
        watched = 0
        if ids:
            rows = db.scalars(select(LearnProgress).where(LearnProgress.user_id == user.id, LearnProgress.chapter_id.in_(ids))).all()
            watched = sum(r.max_second or 0 for r in rows)
        percent = 0
        if course.type == "article":
            percent = int(done * 100 / len(ids)) if ids else 0
        elif total_sec > 0:
            percent = min(100, int(watched * 100 / total_sec))
        elif ids:
            percent = int(done * 100 / len(ids))
        result.append({
            "id": course.id, "title": course.title, "cover": course.cover, "type": course.type,
            "chapters": len(ids), "completed_chapters": done,
            "percent": percent, "expired": state["expired"], "expires_at": state["expires_at"],
            "paid_at": o.paid_at.isoformat() + "Z" if o.paid_at else None,
        })
    return result


def _my_resources(db: DbSession, user: User) -> list[dict]:
    rows = db.scalars(
        select(ResourceUnlock).where(ResourceUnlock.user_id == user.id).order_by(ResourceUnlock.id.desc())
    ).all()
    unlocked = {r.resource_id for r in rows}
    items = []
    for u in rows:
        r = db.get(Resource, u.resource_id)
        if r is None:
            continue
        items.append({
            "id": r.id, "title": r.title, "cover": r.cover, "file_ext": r.file_ext, "file_size": r.file_size,
            "price_beans": r.price_beans, "beans_cost": u.beans_cost, "unlocked_at": u.created_at.isoformat() + "Z",
            "status": r.status, "unlocked": r.id in unlocked,
        })
    return items


def _my_skills(db: DbSession, user: User) -> list[dict]:
    rows = db.scalars(select(SkillUnlock).where(SkillUnlock.user_id == user.id).order_by(SkillUnlock.id.desc())).all()
    items = []
    for u in rows:
        s = db.get(Skill, u.skill_id)
        if s is None:
            continue
        d = skill_card(s, True)
        d["beans_cost"] = u.beans_cost
        d["unlocked_at"] = u.created_at.isoformat() + "Z"
        items.append(d)
    return items


@router.get("/overview")
def overview(user: User = Depends(get_current_user), db: DbSession = Depends(get_db)):
    my_courses = _my_courses(db, user)
    my_resources = _my_resources(db, user)
    my_skills = _my_skills(db, user)
    checkin = beans.checkin_status(db, user)
    camp_count = len(db.scalars(
        select(CampEnrollment.id).where(
            CampEnrollment.user_id == user.id, CampEnrollment.status != CampEnrollStatus.CANCELLED
        )
    ).all())
    return {
        "user": user_dict(user),
        "checkin": checkin,
        "stats": {
            "courses": len(my_courses),
            "resources": len(my_resources),
            "skills": len(my_skills),
            "camps": camp_count,
        },
        "courses": my_courses,
        "resources": my_resources,
        "skills": my_skills,
    }


@router.get("/courses")
def my_courses(user: User = Depends(get_current_user), db: DbSession = Depends(get_db)):
    return {"items": _my_courses(db, user)}


@router.get("/resources")
def my_resources(user: User = Depends(get_current_user), db: DbSession = Depends(get_db)):
    return {"items": _my_resources(db, user)}


@router.get("/skills")
def my_skills(user: User = Depends(get_current_user), db: DbSession = Depends(get_db)):
    return {"items": _my_skills(db, user)}