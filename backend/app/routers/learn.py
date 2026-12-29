"""学习：目录 + 每章权限、视频取流（试看/完整）、图文正文、进度。"""
from __future__ import annotations

from fastapi import APIRouter, Body, Depends
from sqlalchemy import select
from sqlalchemy.orm import Session as DbSession

from .. import access, members
from ..config import settings
from ..db import get_db
from ..deps import api_error, get_current_user
from ..models import Chapter, ChapterMaterial, ContentStatus, Course, LearnProgress, Resource, Skill, User
from ..security import make_media_token, utcnow
from ..serializers import chapter_material_dict, resource_card, skill_brief, unlocked_resource_ids
from .catalog import resource_has_access

router = APIRouter(prefix="/api/learn")


def _chapter_or_404(db: DbSession, chapter_id: int) -> tuple[Chapter, Course]:
    ch = db.get(Chapter, chapter_id)
    if ch is None or not ch.is_active:
        raise api_error(404, "chapter_not_found", "章节不存在")
    course = db.get(Course, ch.course_id)
    if course is None:
        raise api_error(404, "course_not_found", "课程不存在")
    return ch, course


def _plan_for(db: DbSession, user: User, course: Course) -> tuple[list[Chapter], list[dict]]:
    chapters = access.active_chapters(db, course.id)
    return chapters, access.plan_for_chapters(db, user, course, chapters)


@router.get("/courses/{course_id}")
def learn_course(course_id: int, user: User = Depends(get_current_user), db: DbSession = Depends(get_db)):
    course = db.get(Course, course_id)
    if course is None:
        raise api_error(404, "course_not_found", "课程不存在")
    state = access.access_state(db, user, course)
    # 下架课程仅已购单课用户可见（会员免费不放宽下架可见性）
    if course.status != ContentStatus.ON and not state["order_purchased"]:
        raise api_error(404, "course_not_found", "课程不存在或已下架")
    chapters, plan = _plan_for(db, user, course)
    progress = {p.chapter_id: p for p in db.scalars(select(LearnProgress).where(LearnProgress.user_id == user.id)).all()}
    items = []
    for ch, pl in zip(chapters, plan):
        p = progress.get(ch.id)
        items.append({
            "id": ch.id, "title": ch.title, "type": ch.type, "duration_sec": ch.duration_sec,
            "is_trial": bool(ch.is_trial), "mode": pl["mode"], "trial_end": pl["trial_end"],
            "max_second": p.max_second if p else 0, "completed": bool(p.completed) if p else False,
        })
    related = []
    if state["purchased"]:
        rows = db.scalars(select(Resource).where(Resource.course_id == course.id, Resource.status == ContentStatus.ON)).all()
        unlocked = unlocked_resource_ids(db, user)
        for r in rows:
            related.append(resource_card(r, None, r.id in unlocked, True))
    return {
        "course": {
            "id": course.id, "title": course.title, "cover": course.cover, "type": course.type,
            "trial_seconds": course.trial_seconds, "trial_chapters": course.trial_chapters,
            "member_free": bool(course.member_free),
            "member_free_level": int(course.member_free_level or 1),
            "member_free_level_name": members.level_label(db, int(course.member_free_level or 1)) if course.member_free else None,
        },
        "access": state,
        "chapters": items,
        "related_resources": related,
    }


@router.get("/chapters/{chapter_id}/play")
def chapter_play(chapter_id: int, user: User = Depends(get_current_user), db: DbSession = Depends(get_db)):
    ch, course = _chapter_or_404(db, chapter_id)
    if ch.type != "video":
        raise api_error(400, "not_video_chapter", "该章节不是视频章节")
    if not ch.video_key:
        raise api_error(404, "video_not_ready", "该章节尚未上传视频")
    chapters, plan = _plan_for(db, user, course)
    idx = next((i for i, c in enumerate(chapters) if c.id == ch.id), None)
    if idx is None:
        raise api_error(404, "chapter_not_found", "章节不存在")
    pl = plan[idx]
    if pl["mode"] == "locked":
        raise access.locked_error(db, user, course, None, "观看")
    extra = f"{pl['mode']}:{pl['trial_end'] or 0}:{user.id}"
    token = make_media_token("video", str(ch.id), extra, ttl=settings.image_token_ttl_seconds or 300)
    return {
        "mode": pl["mode"],
        "trial_end": pl["trial_end"],
        "duration_sec": ch.duration_sec,
        "url": f"/api/media/video/{ch.id}?t={token}",
        "expires_in": settings.image_token_ttl_seconds or 300,
    }


@router.get("/chapters/{chapter_id}/content")
def chapter_content(chapter_id: int, user: User = Depends(get_current_user), db: DbSession = Depends(get_db)):
    ch, course = _chapter_or_404(db, chapter_id)
    chapters, plan = _plan_for(db, user, course)
    idx = next((i for i, c in enumerate(chapters) if c.id == ch.id), None)
    if idx is None:
        raise api_error(404, "chapter_not_found", "章节不存在")
    if plan[idx]["mode"] == "locked":
        raise access.locked_error(db, user, course, None, "阅读")
    return {"id": ch.id, "title": ch.title, "content_md": ch.content_md}


@router.get("/chapters/{chapter_id}/materials")
def chapter_materials(chapter_id: int, user: User = Depends(get_current_user), db: DbSession = Depends(get_db)):
    """章节资料库：仅已购课程或有效会员（会员免费课）可查看；试看/试读不算拥有权限。"""
    ch, course = _chapter_or_404(db, chapter_id)
    state = access.access_state(db, user, course)
    if not state["purchased"]:
        raise access.locked_error(db, user, course, state, "查看资料")
    rows = db.scalars(
        select(ChapterMaterial).where(ChapterMaterial.chapter_id == ch.id)
        .order_by(ChapterMaterial.sort.asc(), ChapterMaterial.id.asc())
    ).all()
    return {"items": [chapter_material_dict(m) for m in rows]}


@router.post("/progress")
def save_progress(payload: dict = Body(...), user: User = Depends(get_current_user), db: DbSession = Depends(get_db)):
    try:
        chapter_id = int(payload.get("chapter_id"))
    except (TypeError, ValueError):
        raise api_error(400, "invalid_chapter", "缺少 chapter_id")
    ch, course = _chapter_or_404(db, chapter_id)
    chapters, plan = _plan_for(db, user, course)
    idx = next((i for i, c in enumerate(chapters) if c.id == ch.id), None)
    if idx is None:
        raise api_error(404, "chapter_not_found", "章节不存在")
    if plan[idx]["mode"] == "locked":
        raise access.locked_error(db, user, course, None, "学习")
    row = db.scalar(select(LearnProgress).where(LearnProgress.user_id == user.id, LearnProgress.chapter_id == ch.id))
    if row is None:
        row = LearnProgress(user_id=user.id, chapter_id=ch.id, max_second=0, completed=False)
        db.add(row)
    max_second = payload.get("max_second")
    if max_second is not None:
        try:
            ms = max(0, int(max_second))
        except (TypeError, ValueError):
            ms = 0
        if ch.duration_sec:
            ms = min(ms, ch.duration_sec)
        # 试看模式：进度不超过试看边界
        if plan[idx]["mode"] == "trial" and plan[idx]["trial_end"] is not None:
            ms = min(ms, int(plan[idx]["trial_end"]))
        row.max_second = max(row.max_second, ms)
    if payload.get("completed"):
        row.completed = True
    row.updated_at = utcnow()
    db.commit()
    return {"ok": True, "max_second": row.max_second, "completed": bool(row.completed)}