"""管理端 API（role=admin）。所有写操作写 audit_log。"""
from __future__ import annotations

import re
import uuid
from datetime import datetime, timedelta, timezone

from fastapi import APIRouter, Body, Depends, File, Query, UploadFile
from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session as DbSession

from .. import beans
from .. import media as md
from .. import settings_store as ss
from ..config import settings
from ..db import get_db
from ..deps import api_error, audit, require_admin
from ..models import (
    AuditLog,
    BeanLedger,
    BizType,
    BlogPost,
    Chapter,
    ContentStatus,
    Course,
    CourseType,
    LearnProgress,
    Order,
    OrderStatus,
    Project,
    Resource,
    ResourceUnlock,
    Skill,
    SkillUnlock,
    User,
    UserStatus,
)
from ..security import CN_TZ, now_cn, today_cn, utcnow
from ..serializers import tags_list
from .orders import close_expired_orders

router = APIRouter(prefix="/api/admin")

SLUG_RE = re.compile(r"^[a-z0-9][a-z0-9-]{1,60}$")


def _int(value, field: str, default: int | None = None) -> int:
    if value is None or value == "":
        if default is not None:
            return default
        raise api_error(400, "invalid_field", f"{field} 不能为空")
    try:
        return int(value)
    except (TypeError, ValueError):
        raise api_error(400, "invalid_field", f"{field} 必须是整数")


def _opt_int(value) -> int | None:
    if value is None or value == "":
        return None
    try:
        return int(value)
    except (TypeError, ValueError):
        return None


def _apply(obj, data: dict, fields: tuple[str, ...]) -> list[str]:
    changed = []
    for f in fields:
        if f in data:
            new = data[f]
            if getattr(obj, f) != new:
                setattr(obj, f, new)
                changed.append(f)
    return changed


# --------------------------------------------------------------------------- 概览

@router.get("/overview")
def overview(_: User = Depends(require_admin), db: DbSession = Depends(get_db)):
    today = today_cn()
    # CN 当天 00:00 对应的 UTC（无时区）
    start_utc = datetime(today.year, today.month, today.day, tzinfo=CN_TZ).astimezone(timezone.utc).replace(tzinfo=None)

    paid = Order.status == OrderStatus.PAID
    today_orders = db.scalar(select(func.count()).select_from(Order).where(paid, Order.paid_at >= start_utc)) or 0
    today_revenue = db.scalar(select(func.coalesce(func.sum(Order.amount_cents), 0)).where(paid, Order.paid_at >= start_utc)) or 0
    total_revenue = db.scalar(select(func.coalesce(func.sum(Order.amount_cents), 0)).where(paid)) or 0

    days: list[dict] = []
    week_ago = start_utc - timedelta(days=6)
    rows = db.execute(select(Order.paid_at, Order.amount_cents).where(paid, Order.paid_at >= week_ago)).all()
    buckets: dict[str, int] = {}
    for paid_at, amount in rows:
        if paid_at is None:
            continue
        d = (paid_at + timedelta(hours=8)).date().isoformat()
        buckets[d] = buckets.get(d, 0) + int(amount or 0)
    for i in range(6, -1, -1):
        d = (today - timedelta(days=i)).isoformat()
        days.append({"date": d, "cents": buckets.get(d, 0)})

    beans_in = db.scalar(select(func.coalesce(func.sum(BeanLedger.delta), 0)).where(BeanLedger.delta > 0)) or 0
    beans_out = db.scalar(select(func.coalesce(func.sum(BeanLedger.delta), 0)).where(BeanLedger.delta < 0)) or 0
    today_checkins = db.scalar(
        select(func.count()).select_from(BeanLedger).where(BeanLedger.biz_type == BizType.CHECKIN, BeanLedger.biz_id == today.isoformat())
    ) or 0
    return {
        "courses_total": db.scalar(select(func.count()).select_from(Course)) or 0,
        "courses_on": db.scalar(select(func.count()).select_from(Course).where(Course.status == ContentStatus.ON)) or 0,
        "users_total": db.scalar(select(func.count()).select_from(User)) or 0,
        "today_orders": today_orders,
        "today_revenue_cents": int(today_revenue),
        "total_revenue_cents": int(total_revenue),
        "revenue_7d": days,
        "today_checkins": int(today_checkins),
        "beans_issued": int(beans_in),
        "beans_spent": int(-beans_out),
        "resource_downloads": int(db.scalar(select(func.coalesce(func.sum(Resource.download_count), 0))) or 0),
        "resources_on": db.scalar(select(func.count()).select_from(Resource).where(Resource.status == ContentStatus.ON)) or 0,
        "skills_total": db.scalar(select(func.count()).select_from(Skill)) or 0,
        "skills_published": db.scalar(select(func.count()).select_from(Skill).where(Skill.status == ContentStatus.PUBLISHED)) or 0,
        "pending_orders": db.scalar(select(func.count()).select_from(Order).where(Order.status == OrderStatus.PENDING)) or 0,
        "paid_orders": db.scalar(select(func.count()).select_from(Order).where(Order.status == OrderStatus.PAID)) or 0,
        "projects_total": db.scalar(select(func.count()).select_from(Project)) or 0,
        "projects_online": db.scalar(select(func.count()).select_from(Project).where(Project.status == ContentStatus.PUBLISHED)) or 0,
        "posts_total": db.scalar(select(func.count()).select_from(BlogPost)) or 0,
        "posts_published": db.scalar(select(func.count()).select_from(BlogPost).where(BlogPost.status == ContentStatus.PUBLISHED)) or 0,
    }


@router.post("/maintenance/close-orders")
def maintenance_close(_: User = Depends(require_admin), db: DbSession = Depends(get_db)):
    return {"closed": close_expired_orders(db)}


# --------------------------------------------------------------------------- 上传

@router.post("/uploads")
def upload(
    kind: str = Query(..., pattern="^(image|video|resource|skill)$"),
    file: UploadFile = File(...),
    _: User = Depends(require_admin),
):
    original = (file.filename or "file").strip() or "file"
    ext = original.rsplit(".", 1)[-1].lower() if "." in original else ""
    stem = uuid.uuid4().hex[:20]
    if kind == "image":
        if ext not in md.IMAGE_EXTS:
            raise api_error(400, "invalid_file_type", "图片仅支持 png / jpg / jpeg / webp / gif")
        key = f"public/images/{stem}.{ext}"
        size = md.save_stream(file.file, key)
        return {"url": f"/api/media/image/{stem}.{ext}", "key": key, "size": size}
    if kind == "video":
        if ext != "mp4":
            raise api_error(400, "invalid_file_type", "视频仅支持 MP4")
        key = f"private/videos/{stem}.mp4"
        md.save_stream(file.file, key)
        path = md.resolve_path(key)
        try:
            meta = md.parse_mp4(path)
        except ValueError as exc:
            path.unlink(missing_ok=True)
            raise api_error(400, "invalid_video", f"视频解析失败：{exc}")
        return {"video_key": key, "duration_sec": meta["duration_sec"], "faststart": meta["faststart"], "size": meta["size"]}
    if ext not in md.FILE_EXTS:
        raise api_error(400, "invalid_file_type", f"不支持的文件类型：.{ext}")
    key = f"private/files/{stem}.{ext}"
    size = md.save_stream(file.file, key)
    return {"file_key": key, "file_name": original[:255], "file_size": size, "file_ext": ext}


# --------------------------------------------------------------------------- 课程

def _course_admin_dict(db: DbSession, c: Course, skill: Skill | None, chapter_count: int) -> dict:
    return {
        "id": c.id, "title": c.title, "cover": c.cover, "type": c.type, "price_cents": c.price_cents,
        "intro": c.intro, "valid_days": c.valid_days, "trial_seconds": c.trial_seconds,
        "trial_chapters": c.trial_chapters, "skill_id": c.skill_id,
        "skill": {"id": skill.id, "name": skill.name, "color": skill.color} if skill else None,
        "status": c.status, "sort": c.sort, "chapters": chapter_count,
        "created_at": c.created_at.isoformat() + "Z", "updated_at": c.updated_at.isoformat() + "Z",
    }


@router.get("/courses")
def admin_courses(q: str = "", _: User = Depends(require_admin), db: DbSession = Depends(get_db)):
    stmt = select(Course)
    if q.strip():
        stmt = stmt.where(Course.title.like(f"%{q.strip()}%"))
    rows = list(db.scalars(stmt.order_by(Course.id.desc())).all())
    counts = dict(db.execute(
        select(Chapter.course_id, func.count()).where(Chapter.is_active == True).group_by(Chapter.course_id)  # noqa: E712
    ).all())
    skills = {s.id: s for s in db.scalars(select(Skill)).all()}
    return {"items": [_course_admin_dict(db, c, skills.get(c.skill_id) if c.skill_id else None, counts.get(c.id, 0)) for c in rows]}


@router.post("/courses")
def create_course(payload: dict = Body(...), admin: User = Depends(require_admin), db: DbSession = Depends(get_db)):
    title = str(payload.get("title") or "").strip()
    if not title:
        raise api_error(400, "invalid_title", "课程标题不能为空")
    ctype = payload.get("type") or CourseType.VIDEO
    if ctype not in CourseType.ALL:
        raise api_error(400, "invalid_type", "课程类型仅支持 video / article")
    status = payload.get("status") or ContentStatus.DRAFT
    if status not in (ContentStatus.DRAFT, ContentStatus.ON, ContentStatus.OFF):
        raise api_error(400, "invalid_status", "无效状态")
    course = Course(
        title=title[:150],
        cover=payload.get("cover"),
        type=ctype,
        price_cents=max(0, _int(payload.get("price_cents"), "price_cents", 0)),
        intro=str(payload.get("intro") or ""),
        valid_days=max(0, _int(payload.get("valid_days"), "valid_days", 0)),
        trial_seconds=max(0, _int(payload.get("trial_seconds"), "trial_seconds", ss.trial_seconds_default(db))),
        trial_chapters=max(0, _int(payload.get("trial_chapters"), "trial_chapters", 1)),
        skill_id=_opt_int(payload.get("skill_id")),
        status=status,
        sort=_int(payload.get("sort"), "sort", 0),
    )
    if course.skill_id is not None and db.get(Skill, course.skill_id) is None:
        raise api_error(400, "invalid_skill", "关联的技能包不存在")
    db.add(course)
    db.commit()
    db.refresh(course)
    audit(db, admin, "course.create", str(course.id), title=course.title)
    return _course_admin_dict(db, course, db.get(Skill, course.skill_id) if course.skill_id else None, 0)


@router.patch("/courses/{course_id}")
def update_course(course_id: int, payload: dict = Body(...), admin: User = Depends(require_admin), db: DbSession = Depends(get_db)):
    course = db.get(Course, course_id)
    if course is None:
        raise api_error(404, "course_not_found", "课程不存在")
    if "type" in payload and payload["type"] and payload["type"] != course.type:
        raise api_error(400, "type_immutable", "课程类型创建后不可修改")
    if "status" in payload and payload["status"] not in (ContentStatus.DRAFT, ContentStatus.ON, ContentStatus.OFF):
        raise api_error(400, "invalid_status", "无效状态")
    if "skill_id" in payload:
        sid = _opt_int(payload["skill_id"])
        if sid is not None and db.get(Skill, sid) is None:
            raise api_error(400, "invalid_skill", "关联的技能包不存在")
        payload["skill_id"] = sid
    for key in ("price_cents", "valid_days", "trial_seconds", "trial_chapters", "sort"):
        if key in payload:
            payload[key] = max(0, _int(payload[key], key, 0)) if key in ("price_cents", "valid_days", "trial_seconds", "trial_chapters") else _int(payload[key], key, 0)
    if "title" in payload:
        payload["title"] = str(payload["title"] or "").strip()[:150]
        if not payload["title"]:
            raise api_error(400, "invalid_title", "课程标题不能为空")
    changed = _apply(course, payload, ("title", "cover", "price_cents", "intro", "valid_days", "trial_seconds",
                                       "trial_chapters", "skill_id", "status", "sort"))
    db.commit()
    db.refresh(course)
    if changed:
        audit(db, admin, "course.update", str(course.id), fields=changed)
    cnt = db.scalar(select(func.count()).select_from(Chapter).where(Chapter.course_id == course.id, Chapter.is_active == True)) or 0  # noqa: E712
    return _course_admin_dict(db, course, db.get(Skill, course.skill_id) if course.skill_id else None, cnt)


# --------------------------------------------------------------------------- 章节

def _chapter_admin_dict(ch: Chapter) -> dict:
    return {
        "id": ch.id, "course_id": ch.course_id, "title": ch.title, "type": ch.type,
        "video_key": ch.video_key, "duration_sec": ch.duration_sec, "content_md": ch.content_md,
        "is_trial": bool(ch.is_trial), "sort": ch.sort, "updated_at": ch.updated_at.isoformat() + "Z",
    }


def _chapter_or_404(db: DbSession, chapter_id: int) -> Chapter:
    ch = db.get(Chapter, chapter_id)
    if ch is None or not ch.is_active:
        raise api_error(404, "chapter_not_found", "章节不存在")
    return ch


@router.get("/courses/{course_id}/chapters")
def admin_chapters(course_id: int, _: User = Depends(require_admin), db: DbSession = Depends(get_db)):
    if db.get(Course, course_id) is None:
        raise api_error(404, "course_not_found", "课程不存在")
    rows = db.scalars(
        select(Chapter).where(Chapter.course_id == course_id, Chapter.is_active == True).order_by(Chapter.sort.asc(), Chapter.id.asc())  # noqa: E712
    ).all()
    return {"items": [_chapter_admin_dict(ch) for ch in rows]}


@router.post("/courses/{course_id}/chapters")
def create_chapter(course_id: int, payload: dict = Body(...), admin: User = Depends(require_admin), db: DbSession = Depends(get_db)):
    course = db.get(Course, course_id)
    if course is None:
        raise api_error(404, "course_not_found", "课程不存在")
    title = str(payload.get("title") or "").strip()
    if not title:
        raise api_error(400, "invalid_title", "章节标题不能为空")
    ch = Chapter(course_id=course.id, title=title[:200], type=course.type,
                 content_md=str(payload.get("content_md") or ""), is_trial=bool(payload.get("is_trial")),
                 sort=_int(payload.get("sort"), "sort", 0))
    if course.type == CourseType.VIDEO:
        key = payload.get("video_key")
        if not key:
            raise api_error(400, "video_required", "视频章节需要先上传视频（video_key）")
        path = md.resolve_path(str(key))
        if not path.exists():
            raise api_error(400, "video_not_found", "视频文件不存在，请重新上传")
        try:
            meta = md.parse_mp4(path)
        except ValueError as exc:
            raise api_error(400, "invalid_video", f"视频解析失败：{exc}")
        ch.video_key = str(key)
        ch.duration_sec = meta["duration_sec"]
    db.add(ch)
    db.commit()
    db.refresh(ch)
    audit(db, admin, "chapter.create", str(ch.id), course_id=course.id, title=ch.title)
    return _chapter_admin_dict(ch)


@router.patch("/chapters/{chapter_id}")
def update_chapter(chapter_id: int, payload: dict = Body(...), admin: User = Depends(require_admin), db: DbSession = Depends(get_db)):
    ch = _chapter_or_404(db, chapter_id)
    course = db.get(Course, ch.course_id)
    data: dict = {}
    if "title" in payload:
        t = str(payload["title"] or "").strip()
        if not t:
            raise api_error(400, "invalid_title", "章节标题不能为空")
        data["title"] = t[:200]
    if "is_trial" in payload:
        data["is_trial"] = bool(payload["is_trial"])
    if "sort" in payload:
        data["sort"] = _int(payload["sort"], "sort", 0)
    if course and course.type == CourseType.ARTICLE and "content_md" in payload:
        data["content_md"] = str(payload["content_md"] or "")
    if course and course.type == CourseType.VIDEO and payload.get("video_key"):
        path = md.resolve_path(str(payload["video_key"]))
        if not path.exists():
            raise api_error(400, "video_not_found", "视频文件不存在，请重新上传")
        try:
            meta = md.parse_mp4(path)
        except ValueError as exc:
            raise api_error(400, "invalid_video", f"视频解析失败：{exc}")
        data["video_key"] = str(payload["video_key"])
        data["duration_sec"] = meta["duration_sec"]
    changed = _apply(ch, data, tuple(data.keys()))
    db.commit()
    db.refresh(ch)
    if changed:
        audit(db, admin, "chapter.update", str(ch.id), fields=changed)
    return _chapter_admin_dict(ch)


@router.delete("/chapters/{chapter_id}")
def delete_chapter(chapter_id: int, admin: User = Depends(require_admin), db: DbSession = Depends(get_db)):
    ch = _chapter_or_404(db, chapter_id)
    ch.is_active = False
    db.commit()
    audit(db, admin, "chapter.delete", str(ch.id), title=ch.title)
    return {"ok": True}


@router.post("/courses/{course_id}/chapters/reorder")
def reorder_chapters(course_id: int, payload: dict = Body(...), admin: User = Depends(require_admin), db: DbSession = Depends(get_db)):
    ids = payload.get("ids") or []
    rows = db.scalars(select(Chapter).where(Chapter.course_id == course_id, Chapter.is_active == True)).all()  # noqa: E712
    by_id = {c.id: c for c in rows}
    for idx, cid in enumerate(ids):
        c = by_id.get(_opt_int(cid))
        if c is not None:
            c.sort = idx
    db.commit()
    audit(db, admin, "chapter.reorder", str(course_id), ids=ids)
    return {"ok": True}


# --------------------------------------------------------------------------- 资源

def _resource_admin_dict(r: Resource, skill: Skill | None, course: Course | None) -> dict:
    return {
        "id": r.id, "title": r.title, "description": r.description, "cover": r.cover,
        "file_key": r.file_key, "file_name": r.file_name, "file_size": r.file_size, "file_ext": r.file_ext,
        "price_beans": r.price_beans, "course_id": r.course_id, "skill_id": r.skill_id, "status": r.status,
        "sort": r.sort, "download_count": r.download_count,
        "skill": {"id": skill.id, "name": skill.name} if skill else None,
        "course": {"id": course.id, "title": course.title} if course else None,
        "updated_at": r.updated_at.isoformat() + "Z",
    }


@router.get("/resources")
def admin_resources(_: User = Depends(require_admin), db: DbSession = Depends(get_db)):
    rows = db.scalars(select(Resource).order_by(Resource.id.desc())).all()
    skills = {s.id: s for s in db.scalars(select(Skill)).all()}
    courses = {c.id: c for c in db.scalars(select(Course)).all()}
    return {"items": [_resource_admin_dict(r, skills.get(r.skill_id) if r.skill_id else None,
                                            courses.get(r.course_id) if r.course_id else None) for r in rows]}


@router.post("/resources")
def create_resource(payload: dict = Body(...), admin: User = Depends(require_admin), db: DbSession = Depends(get_db)):
    title = str(payload.get("title") or "").strip()
    if not title:
        raise api_error(400, "invalid_title", "资源标题不能为空")
    file_key = str(payload.get("file_key") or "").strip()
    if not file_key:
        raise api_error(400, "file_required", "请先上传资源文件")
    r = Resource(
        title=title[:150], description=str(payload.get("description") or ""), cover=payload.get("cover"),
        file_key=file_key, file_name=str(payload.get("file_name") or file_key.rsplit("/", 1)[-1])[:255],
        file_size=_int(payload.get("file_size"), "file_size", 0), file_ext=str(payload.get("file_ext") or "")[:16],
        price_beans=max(0, _int(payload.get("price_beans"), "price_beans", 0)),
        course_id=_opt_int(payload.get("course_id")), skill_id=_opt_int(payload.get("skill_id")),
        status=str(payload.get("status") or ContentStatus.DRAFT), sort=_int(payload.get("sort"), "sort", 0),
    )
    if r.status not in (ContentStatus.DRAFT, ContentStatus.ON, ContentStatus.OFF):
        raise api_error(400, "invalid_status", "无效状态")
    if r.course_id is not None and db.get(Course, r.course_id) is None:
        raise api_error(400, "invalid_course", "关联课程不存在")
    if r.skill_id is not None and db.get(Skill, r.skill_id) is None:
        raise api_error(400, "invalid_skill", "关联技能包不存在")
    db.add(r)
    db.commit()
    db.refresh(r)
    audit(db, admin, "resource.create", str(r.id), title=r.title)
    return _resource_admin_dict(r, db.get(Skill, r.skill_id) if r.skill_id else None, db.get(Course, r.course_id) if r.course_id else None)


@router.patch("/resources/{resource_id}")
def update_resource(resource_id: int, payload: dict = Body(...), admin: User = Depends(require_admin), db: DbSession = Depends(get_db)):
    r = db.get(Resource, resource_id)
    if r is None:
        raise api_error(404, "resource_not_found", "资源不存在")
    if "status" in payload and payload["status"] not in (ContentStatus.DRAFT, ContentStatus.ON, ContentStatus.OFF):
        raise api_error(400, "invalid_status", "无效状态")
    if "price_beans" in payload:
        payload["price_beans"] = max(0, _int(payload["price_beans"], "price_beans", 0))
    if "sort" in payload:
        payload["sort"] = _int(payload["sort"], "sort", 0)
    for key in ("course_id", "skill_id"):
        if key in payload:
            val = _opt_int(payload[key])
            model = Course if key == "course_id" else Skill
            if val is not None and db.get(model, val) is None:
                raise api_error(400, "invalid_ref", f"{key} 指向的对象不存在")
            payload[key] = val
    if "title" in payload:
        payload["title"] = str(payload["title"] or "").strip()[:150]
        if not payload["title"]:
            raise api_error(400, "invalid_title", "资源标题不能为空")
    changed = _apply(r, payload, ("title", "description", "cover", "price_beans", "course_id", "skill_id", "status", "sort"))
    db.commit()
    db.refresh(r)
    if changed:
        audit(db, admin, "resource.update", str(r.id), fields=changed)
    return _resource_admin_dict(r, db.get(Skill, r.skill_id) if r.skill_id else None, db.get(Course, r.course_id) if r.course_id else None)


@router.delete("/resources/{resource_id}")
def delete_resource(resource_id: int, admin: User = Depends(require_admin), db: DbSession = Depends(get_db)):
    r = db.get(Resource, resource_id)
    if r is None:
        raise api_error(404, "resource_not_found", "资源不存在")
    r.status = ContentStatus.OFF
    db.commit()
    audit(db, admin, "resource.off", str(r.id))
    return {"ok": True}


# --------------------------------------------------------------------------- 技能包

def _skill_admin_dict(s: Skill, course_count: int, resource_count: int) -> dict:
    return {
        "id": s.id, "name": s.name, "slug": s.slug, "icon": s.icon, "cover": s.cover, "color": s.color,
        "summary": s.summary, "description_md": s.description_md, "use_cases": s.use_cases,
        "install_guide": s.install_guide, "tags": tags_list(s.tags), "version": s.version, "source_url": s.source_url,
        "price_beans": s.price_beans, "file_key": s.file_key, "file_name": s.file_name, "file_size": s.file_size,
        "file_ext": s.file_ext, "featured": bool(s.featured), "sort": s.sort, "status": s.status,
        "view_count": s.view_count, "course_count": course_count, "resource_count": resource_count,
        "updated_at": s.updated_at.isoformat() + "Z",
    }


def _skill_ref_counts(db: DbSession, skill_id: int) -> tuple[int, int]:
    c = db.scalar(select(func.count()).select_from(Course).where(Course.skill_id == skill_id)) or 0
    r = db.scalar(select(func.count()).select_from(Resource).where(Resource.skill_id == skill_id)) or 0
    return int(c), int(r)


@router.get("/skills")
def admin_skills(_: User = Depends(require_admin), db: DbSession = Depends(get_db)):
    rows = db.scalars(select(Skill).order_by(Skill.sort.asc(), Skill.id.desc())).all()
    return {"items": [_skill_admin_dict(s, *_skill_ref_counts(db, s.id)) for s in rows]}


def _clean_tags(raw) -> str:
    if isinstance(raw, list):
        parts = [str(x).strip() for x in raw]
    else:
        parts = [x.strip() for x in str(raw or "").replace("，", ",").split(",")]
    return ",".join([p for p in parts if p])[:255]


def _skill_fields(payload: dict, db: DbSession, existing_id: int | None = None) -> dict:
    data: dict = {}
    if "name" in payload or existing_id is None:
        name = str(payload.get("name") or "").strip()
        if not name:
            raise api_error(400, "invalid_name", "技能包名称不能为空")
        data["name"] = name[:100]
    if "slug" in payload or existing_id is None:
        slug = str(payload.get("slug") or "").strip().lower()
        if not SLUG_RE.match(slug):
            raise api_error(400, "invalid_slug", "slug 只能是小写字母、数字和连字符（2~61 位）")
        dup = db.scalar(select(Skill).where(Skill.slug == slug))
        if dup is not None and dup.id != existing_id:
            raise api_error(409, "slug_taken", "slug 已被其它技能包使用")
        data["slug"] = slug
    if "tags" in payload:
        data["tags"] = _clean_tags(payload.get("tags"))
    if "price_beans" in payload:
        data["price_beans"] = max(0, _int(payload.get("price_beans"), "price_beans", 0))
    if "sort" in payload:
        data["sort"] = _int(payload.get("sort"), "sort", 0)
    if "status" in payload:
        if payload["status"] not in (ContentStatus.DRAFT, ContentStatus.PUBLISHED):
            raise api_error(400, "invalid_status", "状态仅支持 draft / published")
        data["status"] = payload["status"]
    if "featured" in payload:
        data["featured"] = bool(payload["featured"])
    for key in ("icon", "cover", "color", "summary", "description_md", "use_cases", "install_guide", "version", "source_url"):
        if key in payload:
            data[key] = payload[key]
    # 附件（先走 /api/admin/uploads?kind=skill 上传，再把这些字段绑定到技能包）
    for key in ("file_key", "file_name", "file_ext"):
        if key in payload:
            data[key] = str(payload[key]) if payload[key] is not None else None
    if "file_size" in payload:
        data["file_size"] = max(0, _int(payload.get("file_size"), "file_size", 0))
    if "summary" in data and data["summary"] is not None:
        data["summary"] = str(data["summary"])[:120]
    if "color" in data and not data["color"]:
        data["color"] = "#DCEBFF"
    return data


@router.post("/skills")
def create_skill(payload: dict = Body(...), admin: User = Depends(require_admin), db: DbSession = Depends(get_db)):
    data = _skill_fields(payload, db)
    s = Skill(**data)
    s.status = data.get("status") or ContentStatus.DRAFT
    db.add(s)
    db.commit()
    db.refresh(s)
    audit(db, admin, "skill.create", str(s.id), slug=s.slug)
    return _skill_admin_dict(s, 0, 0)


@router.patch("/skills/{skill_id}")
def update_skill(skill_id: int, payload: dict = Body(...), admin: User = Depends(require_admin), db: DbSession = Depends(get_db)):
    s = db.get(Skill, skill_id)
    if s is None:
        raise api_error(404, "skill_not_found", "技能包不存在")
    data = _skill_fields(payload, db, existing_id=s.id)
    changed = _apply(s, data, tuple(data.keys()))
    db.commit()
    db.refresh(s)
    if changed:
        audit(db, admin, "skill.update", str(s.id), fields=changed)
    return _skill_admin_dict(s, *_skill_ref_counts(db, s.id))


@router.delete("/skills/{skill_id}")
def off_skill(skill_id: int, admin: User = Depends(require_admin), db: DbSession = Depends(get_db)):
    s = db.get(Skill, skill_id)
    if s is None:
        raise api_error(404, "skill_not_found", "技能包不存在")
    s.status = ContentStatus.DRAFT
    db.commit()
    audit(db, admin, "skill.off", str(s.id), slug=s.slug)
    return {"ok": True}


# --------------------------------------------------------------------------- 博客文章

def _post_admin_dict(p: BlogPost) -> dict:
    return {
        "id": p.id, "title": p.title, "slug": p.slug, "summary": p.summary, "content_md": p.content_md,
        "cover": p.cover, "emoji": p.emoji, "tags": tags_list(p.tags), "author": p.author,
        "status": p.status, "featured": bool(p.featured), "view_count": p.view_count,
        "published_at": p.published_at.isoformat() + "Z" if p.published_at else None,
        "created_at": p.created_at.isoformat() + "Z", "updated_at": p.updated_at.isoformat() + "Z",
    }


def _post_fields(payload: dict, db: DbSession, existing: BlogPost | None = None) -> dict:
    data: dict = {}
    existing_id = existing.id if existing else None
    if "title" in payload or existing is None:
        title = str(payload.get("title") or "").strip()
        if not title:
            raise api_error(400, "invalid_title", "文章标题不能为空")
        data["title"] = title[:150]
    if "slug" in payload or existing is None:
        slug = str(payload.get("slug") or "").strip().lower()
        if not SLUG_RE.match(slug):
            raise api_error(400, "invalid_slug", "slug 只能是小写字母、数字和连字符（2~61 位）")
        dup = db.scalar(select(BlogPost).where(BlogPost.slug == slug))
        if dup is not None and dup.id != existing_id:
            raise api_error(409, "slug_taken", "slug 已被其它文章使用")
        data["slug"] = slug
    if "summary" in payload:
        data["summary"] = str(payload.get("summary") or "").strip()[:300]
    if "content_md" in payload:
        data["content_md"] = str(payload.get("content_md") or "")
    if "cover" in payload:
        cover = payload.get("cover")
        data["cover"] = (str(cover).strip() or None) if cover else None
    if "emoji" in payload:
        data["emoji"] = (str(payload.get("emoji") or "").strip() or "📝")[:8]
    if "tags" in payload:
        data["tags"] = _clean_tags(payload.get("tags"))
    if "author" in payload:
        data["author"] = (str(payload.get("author") or "").strip() or "ShortcutLearning")[:60]
    if "featured" in payload:
        data["featured"] = bool(payload["featured"])
    if "status" in payload:
        if payload["status"] not in (ContentStatus.DRAFT, ContentStatus.PUBLISHED):
            raise api_error(400, "invalid_status", "状态仅支持 draft / published")
        data["status"] = payload["status"]
        # 首次发布时自动记录发布时间
        if payload["status"] == ContentStatus.PUBLISHED and (existing is None or existing.published_at is None):
            data["published_at"] = utcnow()
    return data


@router.get("/posts")
def admin_posts(_: User = Depends(require_admin), db: DbSession = Depends(get_db)):
    rows = db.scalars(select(BlogPost).order_by(BlogPost.id.desc())).all()
    return {"items": [_post_admin_dict(p) for p in rows]}


@router.post("/posts")
def create_post(payload: dict = Body(...), admin: User = Depends(require_admin), db: DbSession = Depends(get_db)):
    data = _post_fields(payload, db)
    p = BlogPost(**data)
    p.status = data.get("status") or ContentStatus.DRAFT
    if p.status == ContentStatus.PUBLISHED and p.published_at is None:
        p.published_at = utcnow()
    db.add(p)
    db.commit()
    db.refresh(p)
    audit(db, admin, "post.create", str(p.id), slug=p.slug, status=p.status)
    return _post_admin_dict(p)


@router.patch("/posts/{post_id}")
def update_post(post_id: int, payload: dict = Body(...), admin: User = Depends(require_admin), db: DbSession = Depends(get_db)):
    p = db.get(BlogPost, post_id)
    if p is None:
        raise api_error(404, "post_not_found", "文章不存在")
    data = _post_fields(payload, db, existing=p)
    changed = _apply(p, data, tuple(data.keys()))
    db.commit()
    db.refresh(p)
    if changed:
        audit(db, admin, "post.update", str(p.id), fields=changed)
    return _post_admin_dict(p)


@router.delete("/posts/{post_id}")
def delete_post(post_id: int, admin: User = Depends(require_admin), db: DbSession = Depends(get_db)):
    p = db.get(BlogPost, post_id)
    if p is None:
        raise api_error(404, "post_not_found", "文章不存在")
    title, slug = p.title, p.slug
    db.delete(p)
    db.commit()
    audit(db, admin, "post.delete", str(post_id), title=title, slug=slug)
    return {"ok": True}


# --------------------------------------------------------------------------- 项目生态

PROJECT_STATUS = (ContentStatus.PUBLISHED, "hidden")  # 上线 / 下线（后台隐藏）


def _project_admin_dict(p: Project) -> dict:
    return {
        "id": p.id, "name": p.name, "tagline": p.tagline, "description": p.description, "url": p.url,
        "icon": p.icon, "emoji": p.emoji, "color": p.color, "category": p.category, "tags": tags_list(p.tags),
        "status": p.status, "sort": p.sort, "click_count": p.click_count,
        "created_at": p.created_at.isoformat() + "Z", "updated_at": p.updated_at.isoformat() + "Z",
    }


def _valid_project_url(raw) -> str:
    url = str(raw or "").strip()
    if not (url.startswith("http://") or url.startswith("https://")) or len(url) > 512 or any(ch.isspace() for ch in url):
        raise api_error(400, "invalid_url", "项目链接必须是以 http:// 或 https:// 开头的完整地址")
    return url


def _project_fields(payload: dict, existing_id: int | None = None) -> dict:
    data: dict = {}
    if "name" in payload or existing_id is None:
        name = str(payload.get("name") or "").strip()
        if not name:
            raise api_error(400, "invalid_name", "项目名称不能为空")
        data["name"] = name[:100]
    if "url" in payload or existing_id is None:
        data["url"] = _valid_project_url(payload.get("url"))
    if "tagline" in payload:
        data["tagline"] = str(payload.get("tagline") or "").strip()[:160]
    if "description" in payload:
        data["description"] = str(payload.get("description") or "")
    if "icon" in payload:
        icon = payload.get("icon")
        data["icon"] = (str(icon).strip() or None) if icon else None
    if "emoji" in payload:
        data["emoji"] = (str(payload.get("emoji") or "").strip() or "🚀")[:8]
    if "color" in payload:
        data["color"] = (str(payload.get("color") or "").strip() or "#DCEBFF")[:16]
    if "category" in payload:
        data["category"] = str(payload.get("category") or "").strip()[:32]
    if "tags" in payload:
        data["tags"] = _clean_tags(payload.get("tags"))
    if "sort" in payload:
        data["sort"] = _int(payload.get("sort"), "sort", 0)
    if "status" in payload:
        if payload["status"] not in PROJECT_STATUS:
            raise api_error(400, "invalid_status", "状态仅支持 published（上线）/ hidden（下线）")
        data["status"] = payload["status"]
    return data


@router.get("/projects")
def admin_projects(_: User = Depends(require_admin), db: DbSession = Depends(get_db)):
    rows = db.scalars(select(Project).order_by(Project.sort.asc(), Project.id.asc())).all()
    return {"items": [_project_admin_dict(p) for p in rows]}


@router.post("/projects")
def create_project(payload: dict = Body(...), admin: User = Depends(require_admin), db: DbSession = Depends(get_db)):
    data = _project_fields(payload)
    p = Project(**data)
    p.status = data.get("status") or ContentStatus.PUBLISHED
    db.add(p)
    db.commit()
    db.refresh(p)
    audit(db, admin, "project.create", str(p.id), name=p.name, url=p.url)
    return _project_admin_dict(p)


@router.patch("/projects/{project_id}")
def update_project(project_id: int, payload: dict = Body(...), admin: User = Depends(require_admin), db: DbSession = Depends(get_db)):
    p = db.get(Project, project_id)
    if p is None:
        raise api_error(404, "project_not_found", "项目不存在")
    data = _project_fields(payload, existing_id=p.id)
    changed = _apply(p, data, tuple(data.keys()))
    db.commit()
    db.refresh(p)
    if changed:
        audit(db, admin, "project.update", str(p.id), fields=changed)
    return _project_admin_dict(p)


@router.delete("/projects/{project_id}")
def delete_project(project_id: int, admin: User = Depends(require_admin), db: DbSession = Depends(get_db)):
    p = db.get(Project, project_id)
    if p is None:
        raise api_error(404, "project_not_found", "项目不存在")
    name, url = p.name, p.url
    db.delete(p)
    db.commit()
    audit(db, admin, "project.delete", str(project_id), name=name, url=url)
    return {"ok": True}


# --------------------------------------------------------------------------- 效率豆

@router.get("/beans/settings")
def beans_settings(_: User = Depends(require_admin), db: DbSession = Depends(get_db)):
    return {
        "register_bonus_beans": ss.register_bonus(db),
        "checkin_bonus_beans": ss.checkin_bonus(db),
        "checkin_streak_enabled": ss.streak_enabled(db),
        "checkin_steps": settings.checkin_streak_steps,
    }


@router.put("/beans/settings")
def update_beans_settings(payload: dict = Body(...), admin: User = Depends(require_admin), db: DbSession = Depends(get_db)):
    changed = []
    if "register_bonus_beans" in payload:
        v = _int(payload["register_bonus_beans"], "register_bonus_beans", 0)
        if v < 0 or v > 100000:
            raise api_error(400, "invalid_value", "注册奖励豆数需在 0~100000 之间")
        ss.set_setting(db, "register_bonus_beans", str(v))
        changed.append("register_bonus_beans")
    if "checkin_bonus_beans" in payload:
        v = _int(payload["checkin_bonus_beans"], "checkin_bonus_beans", 0)
        if v < 0 or v > 10000:
            raise api_error(400, "invalid_value", "签到奖励豆数需在 0~10000 之间")
        ss.set_setting(db, "checkin_bonus_beans", str(v))
        changed.append("checkin_bonus_beans")
    if "checkin_streak_enabled" in payload:
        ss.set_setting(db, "checkin_streak_enabled", "1" if payload["checkin_streak_enabled"] else "0")
        changed.append("checkin_streak_enabled")
    db.commit()
    audit(db, admin, "beans.settings", "", fields=changed)
    return beans_settings(admin, db)


@router.get("/beans/ledger")
def beans_ledger(
    user_id: int | None = Query(None),
    biz_type: str = "",
    limit: int = Query(50, ge=1, le=200),
    offset: int = Query(0, ge=0),
    _: User = Depends(require_admin),
    db: DbSession = Depends(get_db),
):
    stmt = select(BeanLedger)
    if user_id:
        stmt = stmt.where(BeanLedger.user_id == user_id)
    if biz_type:
        stmt = stmt.where(BeanLedger.biz_type == biz_type)
    total = db.scalar(select(func.count()).select_from(stmt.subquery())) or 0
    rows = db.scalars(stmt.order_by(BeanLedger.id.desc()).offset(offset).limit(limit)).all()
    users = {u.id: u for u in db.scalars(select(User).where(User.id.in_({r.user_id for r in rows}))).all()} if rows else {}
    return {
        "total": total,
        "items": [
            {
                "id": r.id, "user_id": r.user_id,
                "user": (users[r.user_id].nickname or f"#{r.user_id}") if r.user_id in users else f"#{r.user_id}",
                "phone": users[r.user_id].phone if r.user_id in users else None,
                "delta": r.delta, "balance_after": r.balance_after, "biz_type": r.biz_type, "biz_id": r.biz_id,
                "remark": r.remark, "created_at": r.created_at.isoformat() + "Z",
            }
            for r in rows
        ],
    }


@router.post("/beans/adjust")
def beans_adjust(payload: dict = Body(...), admin: User = Depends(require_admin), db: DbSession = Depends(get_db)):
    uid = _int(payload.get("user_id"), "user_id")
    delta = _int(payload.get("delta"), "delta")
    remark = str(payload.get("remark") or "").strip()
    if delta == 0:
        raise api_error(400, "invalid_delta", "调账数量不能为 0")
    if not remark:
        raise api_error(400, "remark_required", "手动调账必须填写备注")
    user = db.get(User, uid)
    if user is None:
        raise api_error(404, "user_not_found", "用户不存在")
    try:
        ledger = beans.admin_adjust(db, user, delta, remark)
    except beans.InsufficientBeans as exc:
        db.rollback()
        raise api_error(400, "beans_insufficient", f"扣减后余额为负（当前 {user.beans}，最多可扣 {user.beans}）")
    audit(db, admin, "beans.adjust", str(uid), delta=delta, remark=remark)
    return {"ok": True, "balance": user.beans, "ledger_id": ledger.id}


@router.get("/beans/reconcile")
def beans_reconcile(_: User = Depends(require_admin), db: DbSession = Depends(get_db)):
    bad = beans.reconciliate(db)
    return {"ok": len(bad) == 0, "mismatches": bad}


# --------------------------------------------------------------------------- 订单

def _order_admin_dict(o: Order, user: User | None, course: Course | None) -> dict:
    return {
        "order_no": o.order_no, "user_id": o.user_id,
        "user": (user.nickname or f"#{user.id}") if user else None,
        "phone": user.phone if user else None,
        "course_id": o.course_id, "course": course.title if course else None,
        "amount_cents": o.amount_cents, "status": o.status,
        "created_at": o.created_at.isoformat() + "Z",
        "paid_at": o.paid_at.isoformat() + "Z" if o.paid_at else None,
        "closed_at": o.closed_at.isoformat() + "Z" if o.closed_at else None,
    }


@router.get("/orders")
def admin_orders(
    status: str = "",
    q: str = "",
    limit: int = Query(50, ge=1, le=200),
    offset: int = Query(0, ge=0),
    _: User = Depends(require_admin),
    db: DbSession = Depends(get_db),
):
    close_expired_orders(db)
    stmt = select(Order)
    if status != "":
        try:
            stmt = stmt.where(Order.status == int(status))
        except ValueError:
            raise api_error(400, "invalid_status", "状态必须是 0/1/2/3")
    if q.strip():
        stmt = stmt.where(Order.order_no.like(f"%{q.strip()}%"))
    total = db.scalar(select(func.count()).select_from(stmt.subquery())) or 0
    rows = db.scalars(stmt.order_by(Order.id.desc()).offset(offset).limit(limit)).all()
    users = {u.id: u for u in db.scalars(select(User).where(User.id.in_({o.user_id for o in rows}))).all()} if rows else {}
    courses = {c.id: c for c in db.scalars(select(Course).where(Course.id.in_({o.course_id for o in rows}))).all()} if rows else {}
    return {"total": total, "items": [_order_admin_dict(o, users.get(o.user_id), courses.get(o.course_id)) for o in rows]}


@router.post("/orders/{order_no}/close")
def admin_close_order(order_no: str, admin: User = Depends(require_admin), db: DbSession = Depends(get_db)):
    o = db.scalar(select(Order).where(Order.order_no == order_no))
    if o is None:
        raise api_error(404, "order_not_found", "订单不存在")
    if o.status != OrderStatus.PENDING:
        raise api_error(409, "order_not_pending", "只有待支付订单可以关闭")
    o.status = OrderStatus.CLOSED
    o.closed_at = utcnow()
    db.commit()
    audit(db, admin, "order.close", order_no)
    return {"ok": True, "status": o.status}


@router.post("/orders/{order_no}/refund")
def admin_refund_order(order_no: str, admin: User = Depends(require_admin), db: DbSession = Depends(get_db)):
    o = db.scalar(select(Order).where(Order.order_no == order_no))
    if o is None:
        raise api_error(404, "order_not_found", "订单不存在")
    if o.status != OrderStatus.PAID:
        raise api_error(409, "order_not_paid", "只有已支付订单可以退款标记")
    o.status = OrderStatus.REFUNDED
    db.commit()
    audit(db, admin, "order.refund", order_no, amount_cents=o.amount_cents)
    return {"ok": True, "status": o.status}


# --------------------------------------------------------------------------- 学员

@router.get("/users")
def admin_users(q: str = "", limit: int = Query(50, ge=1, le=200), offset: int = Query(0, ge=0),
                _: User = Depends(require_admin), db: DbSession = Depends(get_db)):
    stmt = select(User)
    if q.strip():
        kw = f"%{q.strip()}%"
        stmt = stmt.where(or_(User.nickname.like(kw), User.phone.like(kw), User.email.like(kw), User.sso_sub.like(kw)))
    total = db.scalar(select(func.count()).select_from(stmt.subquery())) or 0
    rows = db.scalars(stmt.order_by(User.id.desc()).offset(offset).limit(limit)).all()
    ids = [u.id for u in rows]
    paid_counts = dict(db.execute(select(Order.user_id, func.count()).where(Order.user_id.in_(ids), Order.status == OrderStatus.PAID).group_by(Order.user_id)).all()) if ids else {}
    items = []
    for u in rows:
        items.append({
            "id": u.id, "nickname": u.nickname, "phone": u.phone, "email": u.email, "avatar": u.avatar,
            "role": u.role, "beans": u.beans, "status": u.status,
            "created_at": u.created_at.isoformat() + "Z",
            "last_login_at": u.last_login_at.isoformat() + "Z" if u.last_login_at else None,
            "paid_orders": int(paid_counts.get(u.id, 0)),
        })
    return {"total": total, "items": items}


@router.get("/users/{user_id}")
def admin_user_detail(user_id: int, _: User = Depends(require_admin), db: DbSession = Depends(get_db)):
    u = db.get(User, user_id)
    if u is None:
        raise api_error(404, "user_not_found", "用户不存在")
    orders = db.scalars(select(Order).where(Order.user_id == u.id).order_by(Order.id.desc()).limit(20)).all()
    ledgers = db.scalars(select(BeanLedger).where(BeanLedger.user_id == u.id).order_by(BeanLedger.id.desc()).limit(20)).all()
    unlocks = db.scalars(select(ResourceUnlock).where(ResourceUnlock.user_id == u.id).order_by(ResourceUnlock.id.desc()).limit(50)).all()
    skill_unlocks = db.scalars(select(SkillUnlock).where(SkillUnlock.user_id == u.id).order_by(SkillUnlock.id.desc()).limit(50)).all()
    courses = {c.id: c for c in db.scalars(select(Course)).all()}
    names = {r.id: r.title for r in db.scalars(select(Resource).where(Resource.id.in_({x.resource_id for x in unlocks}))).all()} if unlocks else {}
    sks = {s.id: s.name for s in db.scalars(select(Skill).where(Skill.id.in_({x.skill_id for x in skill_unlocks}))).all()} if skill_unlocks else {}
    return {
        "user": {"id": u.id, "nickname": u.nickname, "phone": u.phone, "email": u.email, "role": u.role,
                 "beans": u.beans, "status": u.status, "sso_sub": u.sso_sub,
                 "created_at": u.created_at.isoformat() + "Z",
                 "last_login_at": u.last_login_at.isoformat() + "Z" if u.last_login_at else None},
        "orders": [{"order_no": o.order_no, "course": courses[o.course_id].title if o.course_id in courses else None,
                    "amount_cents": o.amount_cents, "status": o.status,
                    "created_at": o.created_at.isoformat() + "Z"} for o in orders],
        "ledger": [{"delta": x.delta, "balance_after": x.balance_after, "biz_type": x.biz_type, "remark": x.remark,
                    "created_at": x.created_at.isoformat() + "Z"} for x in ledgers],
        "resource_unlocks": [{"resource_id": x.resource_id, "title": names.get(x.resource_id, ""), "beans_cost": x.beans_cost,
                              "created_at": x.created_at.isoformat() + "Z"} for x in unlocks],
        "skill_unlocks": [{"skill_id": x.skill_id, "title": sks.get(x.skill_id, ""), "beans_cost": x.beans_cost,
                           "created_at": x.created_at.isoformat() + "Z"} for x in skill_unlocks],
    }


@router.patch("/users/{user_id}/status")
def admin_user_status(user_id: int, payload: dict = Body(...), admin: User = Depends(require_admin), db: DbSession = Depends(get_db)):
    u = db.get(User, user_id)
    if u is None:
        raise api_error(404, "user_not_found", "用户不存在")
    status = payload.get("status")
    if status not in (UserStatus.ACTIVE, UserStatus.DISABLED):
        raise api_error(400, "invalid_status", "状态仅支持 active / disabled")
    if u.id == admin.id and status == UserStatus.DISABLED:
        raise api_error(400, "cannot_disable_self", "不能禁用自己")
    u.status = status
    db.commit()
    audit(db, admin, "user.status", str(u.id), status=status)
    return {"ok": True, "status": status}


# --------------------------------------------------------------------------- 站点设置 / 审计

@router.get("/settings")
def get_admin_settings(_: User = Depends(require_admin), db: DbSession = Depends(get_db)):
    return ss.admin_settings_dict(db)


@router.put("/settings")
def put_admin_settings(payload: dict = Body(...), admin: User = Depends(require_admin), db: DbSession = Depends(get_db)):
    changed = []
    if "site_name" in payload:
        v = str(payload["site_name"] or "").strip()
        if not v:
            raise api_error(400, "invalid_value", "站点名称不能为空")
        ss.set_setting(db, "site_name", v[:64])
        changed.append("site_name")
    if "site_tagline" in payload:
        ss.set_setting(db, "site_tagline", str(payload["site_tagline"] or "")[:120])
        changed.append("site_tagline")
    if "trial_seconds_default" in payload:
        v = _int(payload["trial_seconds_default"], "trial_seconds_default", 180)
        if v < 0 or v > 36000:
            raise api_error(400, "invalid_value", "默认试看秒数需在 0~36000 之间")
        ss.set_setting(db, "trial_seconds_default", str(v))
        changed.append("trial_seconds_default")
    if "order_expire_hours" in payload:
        v = _int(payload["order_expire_hours"], "order_expire_hours", 48)
        if v < 1 or v > 720:
            raise api_error(400, "invalid_value", "订单过期小时数需在 1~720 之间")
        ss.set_setting(db, "order_expire_hours", str(v))
        changed.append("order_expire_hours")
    db.commit()
    audit(db, admin, "settings.update", "", fields=changed)
    return ss.admin_settings_dict(db)


@router.get("/audit")
def admin_audit(limit: int = Query(50, ge=1, le=200), _: User = Depends(require_admin), db: DbSession = Depends(get_db)):
    rows = db.scalars(select(AuditLog).order_by(AuditLog.id.desc()).limit(limit)).all()
    return {"items": [{"id": a.id, "actor_user_id": a.actor_user_id, "action": a.action, "target": a.target,
                       "detail": a.detail, "created_at": a.created_at.isoformat() + "Z"} for a in rows]}