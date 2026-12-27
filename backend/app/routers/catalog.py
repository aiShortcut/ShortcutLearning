"""公开目录：站点信息、统计、课程列表/详情、资源列表/详情、技能包列表/详情。"""
from __future__ import annotations

from fastapi import APIRouter, Depends, Query
from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session as DbSession

from .. import access
from .. import settings_store as ss
from ..config import settings
from ..db import get_db
from ..deps import api_error, get_optional_user
from ..models import Chapter, ContentStatus, Course, Resource, Skill, User
from ..serializers import (
    chapter_brief,
    course_card,
    resource_card,
    skill_brief,
    skill_card,
    skill_file_info,
    tags_list,
    unlocked_resource_ids,
    unlocked_skill_ids,
)

router = APIRouter(prefix="/api")


def _skill_map(db: DbSession, ids: set[int]) -> dict[int, Skill]:
    ids.discard(None)  # type: ignore[arg-type]
    if not ids:
        return {}
    return {s.id: s for s in db.scalars(select(Skill).where(Skill.id.in_(ids))).all()}


def skill_unlocked(skill: Skill, user: User | None, unlocked_ids: set[int]) -> bool:
    if user is None:
        return False
    return skill.price_beans <= 0 or skill.id in unlocked_ids


def resource_has_access(db: DbSession, user: User | None, r: Resource, unlocked_ids: set[int]) -> bool:
    if user is None:
        return False
    if r.id in unlocked_ids or r.price_beans <= 0:
        return True
    if r.course_id:
        course = db.get(Course, r.course_id)
        if course is not None and access.access_state(db, user, course)["purchased"]:
            return True
    return False


@router.get("/site")
def site_info(db: DbSession = Depends(get_db)):
    return {
        "name": ss.site_name(db),
        "tagline": ss.site_tagline(db),
        "register_bonus_beans": ss.register_bonus(db),
        "checkin_bonus_beans": ss.checkin_bonus(db),
        "trial_seconds_default": ss.trial_seconds_default(db),
        "pay_mock": settings.pay_mock,
    }


@router.get("/stats")
def stats(db: DbSession = Depends(get_db)):
    return {
        "courses": db.scalar(select(func.count()).select_from(Course).where(Course.status == ContentStatus.ON)) or 0,
        "skills": db.scalar(select(func.count()).select_from(Skill).where(Skill.status == ContentStatus.PUBLISHED)) or 0,
        "resources": db.scalar(select(func.count()).select_from(Resource).where(Resource.status == ContentStatus.ON)) or 0,
        "learners": db.scalar(select(func.count()).select_from(User)) or 0,
    }


# --------------------------------------------------------------------------- 课程

@router.get("/courses")
def list_courses(
    type: str = Query("", pattern="^(video|article|)$"),
    q: str = "",
    page: int = Query(1, ge=1),
    page_size: int = Query(12, ge=1, le=50),
    user: User | None = Depends(get_optional_user),
    db: DbSession = Depends(get_db),
):
    stmt = select(Course).where(Course.status == ContentStatus.ON)
    if type:
        stmt = stmt.where(Course.type == type)
    if q.strip():
        kw = f"%{q.strip()}%"
        stmt = stmt.where(or_(Course.title.like(kw), Course.intro.like(kw)))
    total = db.scalar(select(func.count()).select_from(stmt.subquery())) or 0
    rows = list(db.scalars(stmt.order_by(Course.sort.asc(), Course.id.desc()).offset((page - 1) * page_size).limit(page_size)).all())
    skills = _skill_map(db, {c.skill_id for c in rows})
    items = []
    for c in rows:
        purchased = access.access_state(db, user, c)["purchased"] if user else False
        items.append(course_card(c, skills.get(c.skill_id) if c.skill_id else None, purchased))
    return {"items": items, "total": total, "page": page, "page_size": page_size}


@router.get("/courses/{course_id}")
def course_detail(course_id: int, user: User | None = Depends(get_optional_user), db: DbSession = Depends(get_db)):
    course = db.get(Course, course_id)
    if course is None or course.status != ContentStatus.ON:
        # 已购用户可看已下架课程
        state = access.access_state(db, user, course) if (course and user) else {"purchased": False}
        if not (course and state["purchased"]):
            raise api_error(404, "course_not_found", "课程不存在或已下架")
    state = access.access_state(db, user, course)
    chapters = access.active_chapters(db, course.id)
    skill = db.get(Skill, course.skill_id) if course.skill_id else None
    chapter_rows = [chapter_brief(ch) for ch in chapters]
    related = []
    if user is not None and state["purchased"]:
        res = db.scalars(select(Resource).where(Resource.course_id == course.id, Resource.status == ContentStatus.ON)).all()
        unlocked = unlocked_resource_ids(db, user)
        skills = _skill_map(db, {r.skill_id for r in res})
        related = [resource_card(r, skills.get(r.skill_id) if r.skill_id else None, r.id in unlocked, True) for r in res]
    return {
        "id": course.id,
        "title": course.title,
        "cover": course.cover,
        "type": course.type,
        "price_cents": course.price_cents,
        "intro": course.intro,
        "valid_days": course.valid_days,
        "trial_seconds": course.trial_seconds,
        "trial_chapters": course.trial_chapters,
        "skill": skill_brief(skill),
        "purchased": state["purchased"],
        "expired": state["expired"],
        "expires_at": state["expires_at"],
        "chapters": chapter_rows,
        "related_resources": related,
        "total_duration_sec": sum(c.duration_sec or 0 for c in chapters),
    }


# --------------------------------------------------------------------------- 资源

@router.get("/resources")
def list_resources(
    q: str = "",
    page: int = Query(1, ge=1),
    page_size: int = Query(12, ge=1, le=50),
    user: User | None = Depends(get_optional_user),
    db: DbSession = Depends(get_db),
):
    stmt = select(Resource).where(Resource.status == ContentStatus.ON)
    if q.strip():
        kw = f"%{q.strip()}%"
        stmt = stmt.where(or_(Resource.title.like(kw), Resource.description.like(kw)))
    total = db.scalar(select(func.count()).select_from(stmt.subquery())) or 0
    rows = list(db.scalars(stmt.order_by(Resource.sort.asc(), Resource.id.desc()).offset((page - 1) * page_size).limit(page_size)).all())
    skills = _skill_map(db, {r.skill_id for r in rows})
    unlocked = unlocked_resource_ids(db, user)
    items = [resource_card(r, skills.get(r.skill_id) if r.skill_id else None, r.id in unlocked,
                           resource_has_access(db, user, r, unlocked)) for r in rows]
    return {"items": items, "total": total, "page": page, "page_size": page_size}


def _resource_or_404(db: DbSession, resource_id: int) -> Resource:
    r = db.get(Resource, resource_id)
    if r is None or r.status != ContentStatus.ON:
        raise api_error(404, "resource_not_found", "资源不存在或已下架")
    return r


@router.get("/resources/{resource_id}")
def resource_detail(resource_id: int, user: User | None = Depends(get_optional_user), db: DbSession = Depends(get_db)):
    r = _resource_or_404(db, resource_id)
    unlocked = unlocked_resource_ids(db, user)
    has_access = resource_has_access(db, user, r, unlocked)
    skill = db.get(Skill, r.skill_id) if r.skill_id else None
    course = db.get(Course, r.course_id) if r.course_id else None
    return {
        "id": r.id,
        "title": r.title,
        "description": r.description,
        "cover": r.cover,
        "file_ext": r.file_ext,
        "file_size": r.file_size,
        "price_beans": r.price_beans,
        "download_count": r.download_count,
        "unlocked": has_access,
        "skill": skill_brief(skill),
        "course": {"id": course.id, "title": course.title} if course and course.status == ContentStatus.ON else None,
        "beans_balance": user.beans if user else None,
    }


# --------------------------------------------------------------------------- 技能包

@router.get("/skills")
def list_skills(
    q: str = "",
    tag: str = "",
    user: User | None = Depends(get_optional_user),
    db: DbSession = Depends(get_db),
):
    stmt = select(Skill).where(Skill.status == ContentStatus.PUBLISHED)
    if q.strip():
        kw = f"%{q.strip()}%"
        stmt = stmt.where(or_(Skill.name.like(kw), Skill.summary.like(kw), Skill.tags.like(kw)))
    rows = list(db.scalars(stmt.order_by(Skill.featured.desc(), Skill.sort.asc(), Skill.id.desc())).all())
    unlocked = unlocked_skill_ids(db, user)
    items = [skill_card(s, skill_unlocked(s, user, unlocked)) for s in rows]
    if tag.strip():
        items = [s for s in items if tag.strip() in s["tags"]]
    tags: list[str] = []
    for s in items:
        for t in s["tags"]:
            if t not in tags:
                tags.append(t)
    return {"items": items, "total": len(items), "tags": tags}


@router.get("/skills/{slug}")
def skill_detail(slug: str, user: User | None = Depends(get_optional_user), db: DbSession = Depends(get_db)):
    skill = db.scalar(select(Skill).where(Skill.slug == slug))
    if skill is None or skill.status != ContentStatus.PUBLISHED:
        raise api_error(404, "skill_not_found", "技能包不存在或已下架")
    unlocked_ids = unlocked_skill_ids(db, user)
    unlocked = skill_unlocked(skill, user, unlocked_ids)
    skill.view_count = (skill.view_count or 0) + 1
    db.commit()

    courses = list(db.scalars(
        select(Course).where(Course.skill_id == skill.id, Course.status == ContentStatus.ON).order_by(Course.sort.asc(), Course.id.desc())
    ).all())
    resources = list(db.scalars(
        select(Resource).where(Resource.skill_id == skill.id, Resource.status == ContentStatus.ON).order_by(Resource.sort.asc(), Resource.id.desc())
    ).all())
    unlocked_res = unlocked_resource_ids(db, user)

    return {
        "id": skill.id,
        "name": skill.name,
        "slug": skill.slug,
        "icon": skill.icon,
        "cover": skill.cover,
        "color": skill.color,
        "summary": skill.summary,
        "tags": tags_list(skill.tags),
        "version": skill.version,
        "source_url": skill.source_url,
        "price_beans": skill.price_beans,
        "featured": bool(skill.featured),
        "view_count": skill.view_count,
        "need_login": user is None,
        "unlocked": unlocked,
        "description_md": skill.description_md if user is not None else None,
        "use_cases": [x.strip() for x in (skill.use_cases or "").splitlines() if x.strip()] if user is not None else None,
        "install_guide": skill.install_guide if unlocked else None,
        "file": skill_file_info(skill) if unlocked else None,
        "related_courses": [course_card(c, skill, access.access_state(db, user, c)["purchased"] if user else False) for c in courses],
        "related_resources": [resource_card(r, skill, r.id in unlocked_res, resource_has_access(db, user, r, unlocked_res)) for r in resources],
    }