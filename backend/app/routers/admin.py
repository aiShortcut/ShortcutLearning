"""管理端 API（role=admin）。所有写操作写 audit_log。"""
from __future__ import annotations

import re
import uuid
from datetime import datetime, timedelta, timezone

from fastapi import APIRouter, Body, Depends, File, Query, UploadFile
from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session as DbSession

from .. import beans, members
from .. import media as md
from .. import sessions as sessions_mod
from .. import settings_store as ss
from ..skill_package import SkillPackageError, parse_skill_package
from ..config import settings
from ..db import get_db
from ..deps import api_error, audit, require_admin
from ..models import (
    AuditLog,
    BeanLedger,
    BizType,
    BlogPost,
    Chapter,
    ChapterMaterial,
    ContentStatus,
    Course,
    CourseType,
    LearnProgress,
    MaterialCategory,
    MemberLevel,
    Order,
    OrderSource,
    OrderStatus,
    OrderType,
    Project,
    Resource,
    ResourceUnlock,
    Role,
    Skill,
    SkillUnlock,
    User,
    UserMembership,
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


def _bool(value, default: bool = False) -> bool:
    if value is None:
        return default
    if isinstance(value, bool):
        return value
    return str(value).strip().lower() in ("1", "true", "on", "yes")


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
    res = {"file_key": key, "file_name": original[:255], "file_size": size, "file_ext": ext}
    if kind == "skill":
        try:
            res["detected"] = parse_skill_package(md.resolve_path(key), original)
            res["detect_error"] = None
        except SkillPackageError as exc:
            res["detected"] = None
            res["detect_error"] = str(exc)
    return res


# --------------------------------------------------------------------------- 课程

def _course_admin_dict(db: DbSession, c: Course, chapter_count: int) -> dict:
    return {
        "id": c.id, "title": c.title, "cover": c.cover, "type": c.type, "price_cents": c.price_cents,
        "member_free": bool(c.member_free), "member_free_level": int(c.member_free_level or 1),
        "intro": c.intro, "valid_days": c.valid_days, "trial_seconds": c.trial_seconds,
        "trial_chapters": c.trial_chapters,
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
    return {"items": [_course_admin_dict(db, c, counts.get(c.id, 0)) for c in rows]}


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
    member_free = _bool(payload.get("member_free"), False)
    member_free_level = _int(payload.get("member_free_level"), "member_free_level", 1)
    if member_free_level < 1:
        raise api_error(400, "invalid_member_free_level", "会员免费最低等级必须 ≥ 1")
    course = Course(
        title=title[:150],
        cover=payload.get("cover"),
        type=ctype,
        price_cents=max(0, _int(payload.get("price_cents"), "price_cents", 0)),
        member_free=member_free,
        member_free_level=member_free_level,
        intro=str(payload.get("intro") or ""),
        valid_days=max(0, _int(payload.get("valid_days"), "valid_days", 0)),
        trial_seconds=max(0, _int(payload.get("trial_seconds"), "trial_seconds", ss.trial_seconds_default(db))),
        trial_chapters=max(0, _int(payload.get("trial_chapters"), "trial_chapters", 1)),
        status=status,
        sort=_int(payload.get("sort"), "sort", 0),
    )
    db.add(course)
    db.commit()
    db.refresh(course)
    audit(db, admin, "course.create", str(course.id), title=course.title)
    return _course_admin_dict(db, course, 0)


@router.patch("/courses/{course_id}")
def update_course(course_id: int, payload: dict = Body(...), admin: User = Depends(require_admin), db: DbSession = Depends(get_db)):
    course = db.get(Course, course_id)
    if course is None:
        raise api_error(404, "course_not_found", "课程不存在")
    if "type" in payload and payload["type"] and payload["type"] != course.type:
        raise api_error(400, "type_immutable", "课程类型创建后不可修改")
    if "status" in payload and payload["status"] not in (ContentStatus.DRAFT, ContentStatus.ON, ContentStatus.OFF):
        raise api_error(400, "invalid_status", "无效状态")
    for key in ("price_cents", "valid_days", "trial_seconds", "trial_chapters", "sort"):
        if key in payload:
            payload[key] = max(0, _int(payload[key], key, 0)) if key in ("price_cents", "valid_days", "trial_seconds", "trial_chapters") else _int(payload[key], key, 0)
    if "title" in payload:
        payload["title"] = str(payload["title"] or "").strip()[:150]
        if not payload["title"]:
            raise api_error(400, "invalid_title", "课程标题不能为空")
    if "member_free" in payload:
        payload["member_free"] = _bool(payload["member_free"], False)
    if "member_free_level" in payload:
        lvl = _int(payload["member_free_level"], "member_free_level", 1)
        if lvl < 1:
            raise api_error(400, "invalid_member_free_level", "会员免费最低等级必须 ≥ 1")
        payload["member_free_level"] = lvl
    changed = _apply(course, payload, ("title", "cover", "price_cents", "intro", "valid_days", "trial_seconds",
                                       "trial_chapters", "status", "sort", "member_free", "member_free_level"))
    db.commit()
    db.refresh(course)
    if changed:
        audit(db, admin, "course.update", str(course.id), fields=changed)
    cnt = db.scalar(select(func.count()).select_from(Chapter).where(Chapter.course_id == course.id, Chapter.is_active == True)) or 0  # noqa: E712
    return _course_admin_dict(db, course, cnt)


# --------------------------------------------------------------------------- 章节

def _chapter_material_rows(db: DbSession, chapter_id: int) -> list[ChapterMaterial]:
    return list(db.scalars(
        select(ChapterMaterial).where(ChapterMaterial.chapter_id == chapter_id)
        .order_by(ChapterMaterial.sort.asc(), ChapterMaterial.id.asc())
    ).all())


def _chapter_material_dict(m: ChapterMaterial) -> dict:
    return {"id": m.id, "category": m.category, "name": m.name or "", "intro": m.intro or "",
            "url": m.url or "", "content": m.content or "", "sort": m.sort or 0}


def _sync_chapter_materials(db: DbSession, chapter_id: int, items) -> None:
    if items is None:
        items = []
    if not isinstance(items, list):
        raise api_error(400, "invalid_materials", "章节资料库数据格式不正确")
    rows: list[ChapterMaterial] = []
    for idx, x in enumerate(items):
        if not isinstance(x, dict):
            raise api_error(400, "invalid_materials", "章节资料库数据格式不正确")
        cat = str(x.get("category") or "").strip()
        if cat not in MaterialCategory.ALL:
            raise api_error(400, "invalid_material_category", "资料类型不正确")
        name = str(x.get("name") or "").strip()[:200]
        intro = str(x.get("intro") or "").strip()
        url = str(x.get("url") or "").strip()
        content = str(x.get("content") or "")
        if cat == MaterialCategory.PROMPT:
            intro, url = "", ""
            if not name and not content.strip():
                continue
            if not name:
                raise api_error(400, "invalid_material_name", "请填写提示词标题")
        else:
            content = ""
            if not name and not intro and not url:
                continue
            if not name:
                raise api_error(400, "invalid_material_name", "请填写名称")
            if url and not re.match(r"^https?://", url, re.I):
                raise api_error(400, "invalid_material_url", "链接需以 http:// 或 https:// 开头")
        rows.append(ChapterMaterial(
            chapter_id=chapter_id, category=cat, name=name, intro=intro,
            url=(url[:512] or None), content=content, sort=idx,
        ))
    for old in db.scalars(select(ChapterMaterial).where(ChapterMaterial.chapter_id == chapter_id)).all():
        db.delete(old)
    db.flush()
    db.add_all(rows)


def _chapter_admin_dict(db: DbSession, ch: Chapter) -> dict:
    return {
        "id": ch.id, "course_id": ch.course_id, "title": ch.title, "type": ch.type,
        "video_key": ch.video_key, "duration_sec": ch.duration_sec, "content_md": ch.content_md,
        "is_trial": bool(ch.is_trial), "sort": ch.sort, "updated_at": ch.updated_at.isoformat() + "Z",
        "materials": [_chapter_material_dict(m) for m in _chapter_material_rows(db, ch.id)],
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
    return {"items": [_chapter_admin_dict(db, ch) for ch in rows]}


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
    db.flush()
    if "materials" in payload:
        _sync_chapter_materials(db, ch.id, payload.get("materials"))
    db.commit()
    db.refresh(ch)
    audit(db, admin, "chapter.create", str(ch.id), course_id=course.id, title=ch.title)
    return _chapter_admin_dict(db, ch)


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
    if "materials" in payload:
        _sync_chapter_materials(db, ch.id, payload.get("materials"))
        changed.append("materials")
    db.commit()
    db.refresh(ch)
    if changed:
        audit(db, admin, "chapter.update", str(ch.id), fields=changed)
    return _chapter_admin_dict(db, ch)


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

def _resource_admin_dict(r: Resource, course: Course | None) -> dict:
    return {
        "id": r.id, "title": r.title, "description": r.description, "cover": r.cover,
        "file_key": r.file_key, "file_name": r.file_name, "file_size": r.file_size, "file_ext": r.file_ext,
        "price_beans": r.price_beans, "course_id": r.course_id, "status": r.status,
        "sort": r.sort, "download_count": r.download_count,
        "course": {"id": course.id, "title": course.title} if course else None,
        "updated_at": r.updated_at.isoformat() + "Z",
    }


@router.get("/resources")
def admin_resources(_: User = Depends(require_admin), db: DbSession = Depends(get_db)):
    rows = db.scalars(select(Resource).order_by(Resource.id.desc())).all()
    courses = {c.id: c for c in db.scalars(select(Course)).all()}
    return {"items": [_resource_admin_dict(r, courses.get(r.course_id) if r.course_id else None) for r in rows]}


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
        course_id=_opt_int(payload.get("course_id")),
        status=str(payload.get("status") or ContentStatus.DRAFT), sort=_int(payload.get("sort"), "sort", 0),
    )
    if r.status not in (ContentStatus.DRAFT, ContentStatus.ON, ContentStatus.OFF):
        raise api_error(400, "invalid_status", "无效状态")
    if r.course_id is not None and db.get(Course, r.course_id) is None:
        raise api_error(400, "invalid_course", "关联课程不存在")
    db.add(r)
    db.commit()
    db.refresh(r)
    audit(db, admin, "resource.create", str(r.id), title=r.title)
    return _resource_admin_dict(r, db.get(Course, r.course_id) if r.course_id else None)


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
    if "course_id" in payload:
        val = _opt_int(payload["course_id"])
        if val is not None and db.get(Course, val) is None:
            raise api_error(400, "invalid_ref", "course_id 指向的对象不存在")
        payload["course_id"] = val
    if "title" in payload:
        payload["title"] = str(payload["title"] or "").strip()[:150]
        if not payload["title"]:
            raise api_error(400, "invalid_title", "资源标题不能为空")
    changed = _apply(r, payload, ("title", "description", "cover", "price_beans", "course_id", "status", "sort"))
    db.commit()
    db.refresh(r)
    if changed:
        audit(db, admin, "resource.update", str(r.id), fields=changed)
    return _resource_admin_dict(r, db.get(Course, r.course_id) if r.course_id else None)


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

def _skill_admin_dict(s: Skill) -> dict:
    return {
        "id": s.id, "name": s.name, "slug": s.slug, "icon": s.icon, "cover": s.cover, "color": s.color,
        "summary": s.summary, "description_md": s.description_md, "tags": tags_list(s.tags),
        "version": s.version, "source_url": s.source_url,
        "price_beans": s.price_beans, "file_key": s.file_key, "file_name": s.file_name, "file_size": s.file_size,
        "file_ext": s.file_ext, "featured": bool(s.featured), "sort": s.sort, "status": s.status,
        "view_count": s.view_count,
        "updated_at": s.updated_at.isoformat() + "Z",
    }


@router.get("/skills")
def admin_skills(_: User = Depends(require_admin), db: DbSession = Depends(get_db)):
    rows = db.scalars(select(Skill).order_by(Skill.sort.asc(), Skill.id.desc())).all()
    return {"items": [_skill_admin_dict(s) for s in rows]}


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
    for key in ("icon", "cover", "color", "summary", "description_md", "version", "source_url"):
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
    return _skill_admin_dict(s)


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
    return _skill_admin_dict(s)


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

def _order_admin_dict(o: Order, user: User | None, course: Course | None,
                      level: MemberLevel | None = None, operator: User | None = None,
                      camp=None) -> dict:
    return {
        "order_no": o.order_no, "user_id": o.user_id,
        "user": (user.nickname or f"#{user.id}") if user else None,
        "phone": user.phone if user else None,
        "order_type": o.order_type or OrderType.COURSE,
        "course_id": o.course_id, "course": course.title if course else None,
        "camp_id": o.camp_id, "camp": camp.title if camp else None,
        "level_id": o.level_id, "level": level.name if level else None,
        "period_type": o.period_type,
        "amount_cents": o.amount_cents, "status": o.status,
        "source": o.source or OrderSource.ONLINE,
        "operator_id": o.operator_id,
        "operator": (operator.nickname or f"#{operator.id}") if operator else None,
        "remark": o.remark or "",
        "voucher_key": o.voucher_key,
        "created_at": o.created_at.isoformat() + "Z",
        "paid_at": o.paid_at.isoformat() + "Z" if o.paid_at else None,
        "closed_at": o.closed_at.isoformat() + "Z" if o.closed_at else None,
    }


@router.get("/orders")
def admin_orders(
    status: str = "",
    source: str = "",
    order_type: str = "",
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
    if source in (OrderSource.ONLINE, OrderSource.OFFLINE):
        stmt = stmt.where(Order.source == source)
    elif source:
        raise api_error(400, "invalid_source", "来源仅支持 online / offline")
    if order_type in (OrderType.COURSE, OrderType.MEMBER, OrderType.CAMP):
        stmt = stmt.where(Order.order_type == order_type)
    elif order_type:
        raise api_error(400, "invalid_order_type", "类型仅支持 course / member / camp")
    if q.strip():
        kw = f"%{q.strip()}%"
        stmt = stmt.where(or_(
            Order.order_no.like(kw),
            Order.user_id.in_(select(User.id).where(or_(User.nickname.like(kw), User.phone.like(kw)))),
        ))
    total = db.scalar(select(func.count()).select_from(stmt.subquery())) or 0
    rows = db.scalars(stmt.order_by(Order.id.desc()).offset(offset).limit(limit)).all()
    uid_set = {o.user_id for o in rows} | {o.operator_id for o in rows if o.operator_id}
    users = {u.id: u for u in db.scalars(select(User).where(User.id.in_(uid_set))).all()} if uid_set else {}
    cids = {o.course_id for o in rows if o.course_id}
    courses = {c.id: c for c in db.scalars(select(Course).where(Course.id.in_(cids))).all()} if cids else {}
    lids = {o.level_id for o in rows if o.level_id}
    levels = {l.id: l for l in db.scalars(select(MemberLevel).where(MemberLevel.id.in_(lids))).all()} if lids else {}
    from ..models import Camp as _Camp
    camp_ids = {o.camp_id for o in rows if o.camp_id}
    camps = {c.id: c for c in db.scalars(select(_Camp).where(_Camp.id.in_(camp_ids))).all()} if camp_ids else {}
    items = [
        _order_admin_dict(o, users.get(o.user_id), courses.get(o.course_id),
                          levels.get(o.level_id), users.get(o.operator_id) if o.operator_id else None,
                          camps.get(o.camp_id) if o.camp_id else None)
        for o in rows
    ]
    return {"total": total, "items": items}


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
    revoked = 0
    if (o.order_type or OrderType.COURSE) == OrderType.MEMBER:
        # 会员订单退款：同步撤销对应会员记录（不自动重算其它顺延单）
        revoked = members.revoke_memberships_for_order(db, o.id)
    db.commit()
    audit(db, admin, "order.refund", order_no, amount_cents=o.amount_cents, revoked_memberships=revoked)
    return {"ok": True, "status": o.status, "revoked_memberships": revoked}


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
        mem = members.current_membership(db, u.id)
        items.append({
            "id": u.id, "nickname": u.nickname, "phone": u.phone, "email": u.email, "avatar": u.avatar,
            "role": u.role, "beans": u.beans, "status": u.status,
            "member_rank": mem.get("rank") or 0,
            "member_level": mem.get("level_name") if (mem.get("rank") or 0) > 0 else "",
            "member_expire_at": mem.get("expire_at"),
            "member_is_lifetime": bool(mem.get("is_lifetime")),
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
    from ..models import Camp as _Camp2
    camps_map = {x.id: x for x in db.scalars(select(_Camp2)).all()}
    names = {r.id: r.title for r in db.scalars(select(Resource).where(Resource.id.in_({x.resource_id for x in unlocks}))).all()} if unlocks else {}
    sks = {s.id: s.name for s in db.scalars(select(Skill).where(Skill.id.in_({x.skill_id for x in skill_unlocks}))).all()} if skill_unlocks else {}
    membership_rows = db.scalars(
        select(UserMembership).where(UserMembership.user_id == u.id).order_by(UserMembership.id.desc()).limit(50)
    ).all()
    levels_map = {l.id: l for l in db.scalars(select(MemberLevel)).all()}
    return {
        "user": {"id": u.id, "nickname": u.nickname, "phone": u.phone, "email": u.email, "role": u.role,
                 "beans": u.beans, "status": u.status, "sso_sub": u.sso_sub,
                 "created_at": u.created_at.isoformat() + "Z",
                 "last_login_at": u.last_login_at.isoformat() + "Z" if u.last_login_at else None},
        "membership": members.current_membership(db, u.id),
        "sessions": [sessions_mod.session_dict(s) for s in sessions_mod.list_active_sessions(db, u.id)],
        "memberships": [
            {**members.membership_dict(m), "level_id": m.level_id,
             "level_name": m.level_name or (levels_map[m.level_id].name if m.level_id in levels_map else "")}
            for m in membership_rows
        ],
        "orders": [{"order_no": o.order_no, "course": courses[o.course_id].title if o.course_id in courses else None,
                    "camp": camps_map[o.camp_id].title if o.camp_id in camps_map else None,
                    "order_type": o.order_type or OrderType.COURSE,
                    "level": levels_map[o.level_id].name if o.level_id in levels_map else None,
                    "source": o.source or OrderSource.ONLINE,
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


@router.patch("/users/{user_id}/role")
def admin_user_role(user_id: int, payload: dict = Body(...), admin: User = Depends(require_admin), db: DbSession = Depends(get_db)):
    """手动调整站点角色（admin / user）。用户下次通过 SSO 登录时会以 SSO 下发的 sso_role 为准再同步。"""
    u = db.get(User, user_id)
    if u is None:
        raise api_error(404, "user_not_found", "用户不存在")
    role = payload.get("role")
    if role not in (Role.ADMIN, Role.USER):
        raise api_error(400, "invalid_role", "角色仅支持 admin / user")
    if u.id == admin.id and role != Role.ADMIN:
        raise api_error(400, "cannot_demote_self", "不能取消自己的管理员身份")
    if u.role == Role.ADMIN and role != Role.ADMIN:
        others = db.scalar(
            select(func.count()).select_from(User).where(
                User.role == Role.ADMIN, User.id != u.id, User.status == UserStatus.ACTIVE
            )
        ) or 0
        if others == 0:
            raise api_error(400, "last_admin", "至少保留一名管理员")
    u.role = role
    db.commit()
    audit(db, admin, "user.role", str(u.id), role=role)
    return {"ok": True, "role": role}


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
    if "ui_template" in payload:
        v = str(payload["ui_template"] or "").strip()
        if v not in ss.UI_TEMPLATES:
            raise api_error(400, "invalid_value", "不支持的前台 UI 模板")
        ss.set_setting(db, "ui_template", v)
        changed.append("ui_template")
    if "nav_items" in payload:
        items = payload.get("nav_items")
        if not isinstance(items, list):
            raise api_error(400, "invalid_value", "nav_items 需为数组")
        try:
            ss.save_nav_config(db, items)
        except ValueError as exc:
            raise api_error(400, "invalid_value", str(exc))
        changed.append("nav_items")
    db.commit()
    audit(db, admin, "settings.update", "", fields=changed)
    return ss.admin_settings_dict(db)


@router.get("/audit")
def admin_audit(limit: int = Query(50, ge=1, le=200), _: User = Depends(require_admin), db: DbSession = Depends(get_db)):
    rows = db.scalars(select(AuditLog).order_by(AuditLog.id.desc()).limit(limit)).all()
    return {"items": [{"id": a.id, "actor_user_id": a.actor_user_id, "action": a.action, "target": a.target,
                       "detail": a.detail, "created_at": a.created_at.isoformat() + "Z"} for a in rows]}