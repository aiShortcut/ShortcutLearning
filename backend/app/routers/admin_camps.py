"""管理端：行动营、课次、作业、学员、点评、公告、结算。"""
from __future__ import annotations

import re
from datetime import datetime, timedelta, timezone

from fastapi import APIRouter, Body, Depends, Query
from sqlalchemy import func, select
from sqlalchemy.orm import Session as DbSession

from ..db import get_db
from ..deps import api_error, audit, require_admin
from ..models import (
    Camp,
    CampAnnouncement,
    CampAssignment,
    CampEnrollment,
    CampEnrollStatus,
    CampLesson,
    CampSubmission,
    ContentStatus,
    Course,
    Order,
    OrderStatus,
    OrderType,
    User,
)
from ..security import utcnow
from .camps import camp_phase, enroll_count, iso_z, progress_for

router = APIRouter(prefix="/api/admin")

SLUG_RE = re.compile(r"^[a-z0-9][a-z0-9-]{1,60}$")
HEX_RE = re.compile(r"^#[0-9A-Fa-f]{6}$")


def parse_dt(value, field: str, required: bool = False) -> datetime | None:
    if value is None or str(value).strip() == "":
        if required:
            raise api_error(400, "invalid_field", f"{field} 不能为空")
        return None
    s = str(value).strip()
    try:
        if s.endswith("Z"):
            s = s[:-1] + "+00:00"
        dt = datetime.fromisoformat(s)
    except ValueError:
        raise api_error(400, "invalid_field", f"{field} 格式不正确")
    if dt.tzinfo is not None:
        return dt.astimezone(timezone.utc).replace(tzinfo=None)
    # 无时区输入按北京时间处理
    return dt - timedelta(hours=8)


def _bool(v, default=False) -> bool:
    if v is None:
        return default
    if isinstance(v, bool):
        return v
    if isinstance(v, (int, float)):
        return bool(v)
    return str(v).strip().lower() in ("1", "true", "yes", "on")


def _int(v, field: str, default=None, min_value=None, max_value=None):
    if v is None or v == "":
        if default is not None:
            return default
        raise api_error(400, "invalid_field", f"{field} 不能为空")
    try:
        n = int(v)
    except (TypeError, ValueError):
        raise api_error(400, "invalid_field", f"{field} 必须是整数")
    if min_value is not None and n < min_value:
        raise api_error(400, "invalid_field", f"{field} 不能小于 {min_value}")
    if max_value is not None and n > max_value:
        raise api_error(400, "invalid_field", f"{field} 不能大于 {max_value}")
    return n


def _camp_admin_dict(db: DbSession, c: Camp) -> dict:
    now = utcnow()
    phase = camp_phase(c, now)
    return {
        "id": c.id, "title": c.title, "slug": c.slug, "cover": c.cover, "color": c.color,
        "summary": c.summary, "description_md": c.description_md,
        "enroll_start_at": iso_z(c.enroll_start_at), "enroll_end_at": iso_z(c.enroll_end_at),
        "start_at": iso_z(c.start_at), "end_at": iso_z(c.end_at),
        "capacity": c.capacity, "price_cents": c.price_cents,
        "member_free": bool(c.member_free), "member_free_level": c.member_free_level,
        "status": c.status, "featured": bool(c.featured), "sort": c.sort,
        "lesson_count": int(db.scalar(select(func.count()).select_from(CampLesson).where(CampLesson.camp_id == c.id)) or 0),
        "assignment_count": int(db.scalar(select(func.count()).select_from(CampAssignment).where(CampAssignment.camp_id == c.id)) or 0),
        "enrolled_count": enroll_count(db, c.id),
        "phase": phase,
        "created_at": iso_z(c.created_at), "updated_at": iso_z(c.updated_at),
    }


def _camp_values(payload: dict, existing: Camp | None = None) -> dict:
    def g(key, default=None):
        if key in payload:
            return payload.get(key)
        return getattr(existing, key, default) if existing is not None else default

    title = str(g("title") or "").strip()
    if not title:
        raise api_error(400, "invalid_field", "标题不能为空")
    slug = str(g("slug") or "").strip().lower()
    if not SLUG_RE.match(slug):
        raise api_error(400, "invalid_field", "slug 需为 2-61 位小写字母/数字/短横线")
    color = str(g("color") or "#DCEBFF").strip()
    if color and not HEX_RE.match(color):
        raise api_error(400, "invalid_field", "主题色需为 #RRGGBB 格式")
    en_s = parse_dt(g("enroll_start_at"), "报名开始时间", True)
    en_e = parse_dt(g("enroll_end_at"), "报名结束时间", True)
    st = parse_dt(g("start_at"), "开营时间", True)
    ed = parse_dt(g("end_at"), "结营时间", True)
    if not (en_s < en_e <= st < ed):
        raise api_error(400, "invalid_field", "时间需满足：报名开始 < 报名结束 ≤ 开营 < 结营")
    status = str(g("status") or ContentStatus.DRAFT).strip()
    if status not in (ContentStatus.DRAFT, ContentStatus.PUBLISHED):
        raise api_error(400, "invalid_field", "状态仅支持 draft / published")
    vals = {
        "title": title, "slug": slug, "cover": (str(g("cover") or "").strip() or None),
        "color": color, "summary": str(g("summary") or "").strip(),
        "description_md": str(g("description_md") or ""),
        "enroll_start_at": en_s, "enroll_end_at": en_e, "start_at": st, "end_at": ed,
        "capacity": _int(g("capacity"), "名额", 0, min_value=0, max_value=100000),
        "price_cents": _int(g("price_cents"), "价格", 0, min_value=0, max_value=100000000),
        "member_free": _bool(g("member_free"), False),
        "member_free_level": _int(g("member_free_level"), "会员免费等级", 1, min_value=1, max_value=99),
        "status": status, "featured": _bool(g("featured"), False),
        "sort": _int(g("sort"), "排序", 0, min_value=0, max_value=1000000),
    }
    return vals


def _lesson_dict(l: CampLesson) -> dict:
    return {
        "id": l.id, "camp_id": l.camp_id, "title": l.title, "summary": l.summary, "content_md": l.content_md,
        "start_at": iso_z(l.start_at), "course_id": l.course_id, "chapter_id": l.chapter_id,
        "link_url": l.link_url, "link_label": l.link_label, "sort": l.sort,
    }


def _assignment_dict(a: CampAssignment) -> dict:
    return {
        "id": a.id, "camp_id": a.camp_id, "lesson_id": a.lesson_id, "title": a.title,
        "description_md": a.description_md, "deliverable_hint": a.deliverable_hint,
        "due_at": iso_z(a.due_at), "required": bool(a.required), "sort": a.sort,
    }


def _announcement_dict(a: CampAnnouncement) -> dict:
    return {
        "id": a.id, "camp_id": a.camp_id, "title": a.title, "content_md": a.content_md,
        "pinned": bool(a.pinned), "status": a.status,
        "published_at": iso_z(a.published_at), "created_at": iso_z(a.created_at),
    }


def _sub_admin_dict(s: CampSubmission, user: User | None, assignment: CampAssignment | None, lesson: CampLesson | None) -> dict:
    return {
        "id": s.id, "camp_id": s.camp_id, "assignment_id": s.assignment_id,
        "assignment_title": assignment.title if assignment else "",
        "lesson_title": lesson.title if lesson else "",
        "user_id": s.user_id, "user": (user.nickname or f"#{user.id}") if user else f"#{s.user_id}",
        "content": s.content, "images": s.images or [], "link_url": s.link_url,
        "is_late": bool(s.is_late), "is_featured": bool(s.is_featured),
        "mentor_comment": s.mentor_comment or "", "commented_at": iso_z(s.commented_at),
        "created_at": iso_z(s.created_at), "updated_at": iso_z(s.updated_at),
    }


# --------------------------------------------------------------------------- 行动营 CRUD

@router.get("/camps")
def admin_list_camps(_: User = Depends(require_admin), db: DbSession = Depends(get_db)):
    rows = db.scalars(select(Camp).order_by(Camp.sort.asc(), Camp.id.desc())).all()
    return {"items": [_camp_admin_dict(db, c) for c in rows], "total": len(rows)}


@router.post("/camps")
def admin_create_camp(payload: dict = Body(...), admin: User = Depends(require_admin), db: DbSession = Depends(get_db)):
    vals = _camp_values(payload)
    if db.scalar(select(Camp).where(Camp.slug == vals["slug"])) is not None:
        raise api_error(409, "slug_taken", "slug 已被占用")
    camp = Camp(**vals)
    db.add(camp)
    db.commit()
    db.refresh(camp)
    audit(db, admin, "camp.create", camp.slug)
    return _camp_admin_dict(db, camp)


@router.get("/camps/{camp_id}")
def admin_get_camp(camp_id: int, _: User = Depends(require_admin), db: DbSession = Depends(get_db)):
    camp = db.get(Camp, camp_id)
    if camp is None:
        raise api_error(404, "camp_not_found", "行动营不存在")
    return _camp_admin_dict(db, camp)


@router.patch("/camps/{camp_id}")
def admin_update_camp(camp_id: int, payload: dict = Body(...), admin: User = Depends(require_admin), db: DbSession = Depends(get_db)):
    camp = db.get(Camp, camp_id)
    if camp is None:
        raise api_error(404, "camp_not_found", "行动营不存在")
    vals = _camp_values(payload, camp)
    other = db.scalar(select(Camp).where(Camp.slug == vals["slug"], Camp.id != camp.id))
    if other is not None:
        raise api_error(409, "slug_taken", "slug 已被占用")
    for k, v in vals.items():
        setattr(camp, k, v)
    camp.updated_at = utcnow()
    db.commit()
    db.refresh(camp)
    audit(db, admin, "camp.update", camp.slug)
    return _camp_admin_dict(db, camp)


@router.delete("/camps/{camp_id}")
def admin_offline_camp(camp_id: int, admin: User = Depends(require_admin), db: DbSession = Depends(get_db)):
    camp = db.get(Camp, camp_id)
    if camp is None:
        raise api_error(404, "camp_not_found", "行动营不存在")
    camp.status = ContentStatus.DRAFT
    camp.updated_at = utcnow()
    db.commit()
    audit(db, admin, "camp.offline", camp.slug)
    return {"ok": True, "status": camp.status}


# --------------------------------------------------------------------------- 课次

@router.get("/camps/{camp_id}/lessons")
def admin_list_lessons(camp_id: int, _: User = Depends(require_admin), db: DbSession = Depends(get_db)):
    camp = db.get(Camp, camp_id)
    if camp is None:
        raise api_error(404, "camp_not_found", "行动营不存在")
    lessons = db.scalars(select(CampLesson).where(CampLesson.camp_id == camp_id).order_by(CampLesson.sort.asc(), CampLesson.id.asc())).all()
    out = []
    for l in lessons:
        d = _lesson_dict(l)
        if l.course_id:
            c = db.get(Course, l.course_id)
            d["course"] = {"id": c.id, "title": c.title} if c else None
        else:
            d["course"] = None
        d["assignments"] = [_assignment_dict(a) for a in db.scalars(
            select(CampAssignment).where(CampAssignment.lesson_id == l.id).order_by(CampAssignment.sort.asc(), CampAssignment.id.asc())
        ).all()]
        out.append(d)
    return {"items": out, "total": len(out)}


def _lesson_values(payload: dict, camp_id: int, existing: CampLesson | None = None) -> dict:
    def g(key, default=None):
        return payload.get(key) if key in payload else (getattr(existing, key, default) if existing is not None else default)
    title = str(g("title") or "").strip()
    if not title:
        raise api_error(400, "invalid_field", "课次标题不能为空")
    course_id = g("course_id")
    course_id = _int(course_id, "关联课程", None, min_value=1) if course_id not in (None, "", 0, "0") else None
    chapter_id = g("chapter_id")
    chapter_id = _int(chapter_id, "关联章节", None, min_value=1) if chapter_id not in (None, "", 0, "0") else None
    if chapter_id and not course_id:
        raise api_error(400, "invalid_field", "选择章节前需先选择课程")
    return {
        "camp_id": camp_id, "title": title, "summary": str(g("summary") or "").strip(),
        "content_md": str(g("content_md") or ""), "start_at": parse_dt(g("start_at"), "课次时间", False),
        "course_id": course_id, "chapter_id": chapter_id,
        "link_url": (str(g("link_url") or "").strip() or None), "link_label": (str(g("link_label") or "").strip() or None),
        "sort": _int(g("sort"), "排序", 0, min_value=0, max_value=1000000),
    }


@router.post("/camps/{camp_id}/lessons")
def admin_create_lesson(camp_id: int, payload: dict = Body(...), admin: User = Depends(require_admin), db: DbSession = Depends(get_db)):
    camp = db.get(Camp, camp_id)
    if camp is None:
        raise api_error(404, "camp_not_found", "行动营不存在")
    vals = _lesson_values(payload, camp_id)
    _check_lesson_refs(db, vals)
    if not payload.get("sort") and payload.get("sort") != 0:
        mx = db.scalar(select(func.max(CampLesson.sort)).where(CampLesson.camp_id == camp_id))
        vals["sort"] = int(mx or 0) + 10
    l = CampLesson(**vals)
    db.add(l)
    db.commit()
    db.refresh(l)
    audit(db, admin, "camp.lesson.create", f"{camp_id}:{l.id}")
    return _lesson_dict(l)


def _check_lesson_refs(db: DbSession, vals: dict) -> None:
    if vals.get("course_id"):
        if db.get(Course, vals["course_id"]) is None:
            raise api_error(400, "invalid_field", "关联课程不存在")
    if vals.get("chapter_id"):
        from ..models import Chapter
        ch = db.get(Chapter, vals["chapter_id"])
        if ch is None or ch.course_id != vals.get("course_id"):
            raise api_error(400, "invalid_field", "关联章节不属于所选课程")
    if vals.get("link_url") and not vals["link_url"].startswith(("http://", "https://", "/")):
        raise api_error(400, "invalid_field", "外部链接需以 http:// 或 https:// 开头")


@router.patch("/lessons/{lesson_id}")
def admin_update_lesson(lesson_id: int, payload: dict = Body(...), admin: User = Depends(require_admin), db: DbSession = Depends(get_db)):
    l = db.get(CampLesson, lesson_id)
    if l is None:
        raise api_error(404, "lesson_not_found", "课次不存在")
    vals = _lesson_values(payload, l.camp_id, l)
    _check_lesson_refs(db, vals)
    for k, v in vals.items():
        setattr(l, k, v)
    db.commit()
    db.refresh(l)
    audit(db, admin, "camp.lesson.update", str(l.id))
    return _lesson_dict(l)


@router.delete("/lessons/{lesson_id}")
def admin_delete_lesson(lesson_id: int, admin: User = Depends(require_admin), db: DbSession = Depends(get_db)):
    l = db.get(CampLesson, lesson_id)
    if l is None:
        raise api_error(404, "lesson_not_found", "课次不存在")
    n = int(db.scalar(select(func.count()).select_from(CampAssignment).where(CampAssignment.lesson_id == l.id)) or 0)
    if n > 0:
        raise api_error(400, "lesson_has_assignments", f"该课次下还有 {n} 个作业，请先删除作业")
    db.delete(l)
    db.commit()
    audit(db, admin, "camp.lesson.delete", str(lesson_id))
    return {"ok": True}


@router.post("/camps/{camp_id}/lessons/reorder")
def admin_reorder_lessons(camp_id: int, payload: dict = Body(...), admin: User = Depends(require_admin), db: DbSession = Depends(get_db)):
    ids = payload.get("ids") or []
    if not isinstance(ids, list):
        raise api_error(400, "invalid_field", "ids 需为数组")
    lessons = {l.id: l for l in db.scalars(select(CampLesson).where(CampLesson.camp_id == camp_id)).all()}
    for idx, raw in enumerate(ids):
        l = lessons.get(int(raw)) if str(raw).isdigit() else None
        if l is not None:
            l.sort = (idx + 1) * 10
    db.commit()
    audit(db, admin, "camp.lesson.reorder", str(camp_id))
    return {"ok": True}


# --------------------------------------------------------------------------- 作业

@router.get("/camps/{camp_id}/assignments")
def admin_list_assignments(camp_id: int, _: User = Depends(require_admin), db: DbSession = Depends(get_db)):
    camp = db.get(Camp, camp_id)
    if camp is None:
        raise api_error(404, "camp_not_found", "行动营不存在")
    rows = db.scalars(select(CampAssignment).where(CampAssignment.camp_id == camp_id).order_by(CampAssignment.sort.asc(), CampAssignment.id.asc())).all()
    return {"items": [_assignment_dict(a) for a in rows], "total": len(rows)}


def _assignment_values(payload: dict, camp_id: int, existing: CampAssignment | None = None) -> dict:
    def g(key, default=None):
        return payload.get(key) if key in payload else (getattr(existing, key, default) if existing is not None else default)
    title = str(g("title") or "").strip()
    if not title:
        raise api_error(400, "invalid_field", "作业标题不能为空")
    lesson_id = _int(g("lesson_id"), "所属课次", min_value=1)
    return {
        "camp_id": camp_id, "lesson_id": lesson_id, "title": title,
        "description_md": str(g("description_md") or ""),
        "deliverable_hint": str(g("deliverable_hint") or "").strip(),
        "due_at": parse_dt(g("due_at"), "截止时间", False),
        "required": _bool(g("required"), True),
        "sort": _int(g("sort"), "排序", 0, min_value=0, max_value=1000000),
    }


@router.post("/camps/{camp_id}/assignments")
def admin_create_assignment(camp_id: int, payload: dict = Body(...), admin: User = Depends(require_admin), db: DbSession = Depends(get_db)):
    camp = db.get(Camp, camp_id)
    if camp is None:
        raise api_error(404, "camp_not_found", "行动营不存在")
    vals = _assignment_values(payload, camp_id)
    lesson = db.get(CampLesson, vals["lesson_id"])
    if lesson is None or lesson.camp_id != camp_id:
        raise api_error(400, "invalid_field", "所属课次不存在或不属于本行动营")
    if not payload.get("sort") and payload.get("sort") != 0:
        mx = db.scalar(select(func.max(CampAssignment.sort)).where(CampAssignment.camp_id == camp_id))
        vals["sort"] = int(mx or 0) + 10
    a = CampAssignment(**vals)
    db.add(a)
    db.commit()
    db.refresh(a)
    audit(db, admin, "camp.assignment.create", f"{camp_id}:{a.id}")
    return _assignment_dict(a)


@router.patch("/assignments/{assignment_id}")
def admin_update_assignment(assignment_id: int, payload: dict = Body(...), admin: User = Depends(require_admin), db: DbSession = Depends(get_db)):
    a = db.get(CampAssignment, assignment_id)
    if a is None:
        raise api_error(404, "assignment_not_found", "作业不存在")
    vals = _assignment_values(payload, a.camp_id, a)
    if vals["lesson_id"] != a.lesson_id:
        lesson = db.get(CampLesson, vals["lesson_id"])
        if lesson is None or lesson.camp_id != a.camp_id:
            raise api_error(400, "invalid_field", "所属课次不存在或不属于本行动营")
    for k, v in vals.items():
        setattr(a, k, v)
    db.commit()
    db.refresh(a)
    audit(db, admin, "camp.assignment.update", str(a.id))
    return _assignment_dict(a)


@router.delete("/assignments/{assignment_id}")
def admin_delete_assignment(assignment_id: int, admin: User = Depends(require_admin), db: DbSession = Depends(get_db)):
    a = db.get(CampAssignment, assignment_id)
    if a is None:
        raise api_error(404, "assignment_not_found", "作业不存在")
    n = int(db.scalar(select(func.count()).select_from(CampSubmission).where(CampSubmission.assignment_id == a.id)) or 0)
    if n > 0:
        raise api_error(400, "assignment_has_submissions", f"该作业已有 {n} 份学员提交，不能删除")
    db.delete(a)
    db.commit()
    audit(db, admin, "camp.assignment.delete", str(assignment_id))
    return {"ok": True}


@router.post("/camps/{camp_id}/assignments/reorder")
def admin_reorder_assignments(camp_id: int, payload: dict = Body(...), admin: User = Depends(require_admin), db: DbSession = Depends(get_db)):
    ids = payload.get("ids") or []
    if not isinstance(ids, list):
        raise api_error(400, "invalid_field", "ids 需为数组")
    rows = {a.id: a for a in db.scalars(select(CampAssignment).where(CampAssignment.camp_id == camp_id)).all()}
    for idx, raw in enumerate(ids):
        a = rows.get(int(raw)) if str(raw).isdigit() else None
        if a is not None:
            a.sort = (idx + 1) * 10
    db.commit()
    audit(db, admin, "camp.assignment.reorder", str(camp_id))
    return {"ok": True}


# --------------------------------------------------------------------------- 学员

@router.get("/camps/{camp_id}/enrollments")
def admin_list_enrollments(camp_id: int, _: User = Depends(require_admin), db: DbSession = Depends(get_db)):
    camp = db.get(Camp, camp_id)
    if camp is None:
        raise api_error(404, "camp_not_found", "行动营不存在")
    rows = db.scalars(select(CampEnrollment).where(CampEnrollment.camp_id == camp_id).order_by(CampEnrollment.id.desc())).all()
    uids = {e.user_id for e in rows}
    users = {u.id: u for u in db.scalars(select(User).where(User.id.in_(uids))).all()} if uids else {}
    items = []
    for e in rows:
        u = users.get(e.user_id)
        done, total = progress_for(db, camp_id, e.user_id)
        items.append({
            "id": e.id, "camp_id": e.camp_id, "user_id": e.user_id,
            "user": {"id": u.id, "nickname": u.nickname or f"学员{u.id}", "phone": u.phone} if u else None,
            "source": e.source, "status": e.status, "joined_at": iso_z(e.joined_at),
            "completed_at": iso_z(e.completed_at), "remark": e.remark or "",
            "done_required": done, "total_required": total, "order_id": e.order_id,
        })
    return {"items": items, "total": len(items), "capacity": camp.capacity, "enrolled_count": enroll_count(db, camp_id)}


@router.post("/camps/{camp_id}/enrollments")
def admin_add_enrollment(camp_id: int, payload: dict = Body(...), admin: User = Depends(require_admin), db: DbSession = Depends(get_db)):
    camp = db.get(Camp, camp_id)
    if camp is None:
        raise api_error(404, "camp_not_found", "行动营不存在")
    user = None
    if payload.get("user_id") not in (None, ""):
        user = db.get(User, _int(payload.get("user_id"), "用户", min_value=1))
    elif payload.get("q"):
        q = str(payload["q"]).strip()
        user = db.scalar(select(User).where((User.phone == q) | (User.email == q) | (User.nickname == q)))
    if user is None:
        raise api_error(404, "user_not_found", "用户不存在")
    e = db.scalar(select(CampEnrollment).where(CampEnrollment.camp_id == camp_id, CampEnrollment.user_id == user.id))
    if e and e.status in (CampEnrollStatus.ACTIVE, CampEnrollStatus.COMPLETED):
        raise api_error(409, "already_enrolled", "该用户已在行动营中")
    if enroll_count(db, camp_id) >= camp.capacity and camp.capacity:
        raise api_error(400, "camp_full", "名额已满")
    now = utcnow()
    if e is None:
        e = CampEnrollment(camp_id=camp_id, user_id=user.id, source="admin", status=CampEnrollStatus.ACTIVE, joined_at=now,
                           remark=str(payload.get("remark") or "").strip()[:255])
        db.add(e)
    else:
        e.status = CampEnrollStatus.ACTIVE
        e.source = "admin"
        e.joined_at = now
        e.completed_at = None
        e.remark = str(payload.get("remark") or "").strip()[:255]
    db.commit()
    db.refresh(e)
    audit(db, admin, "camp.enrollment.add", f"{camp_id}:{user.id}")
    return {"ok": True, "id": e.id, "status": e.status}


@router.delete("/enrollments/{enrollment_id}")
def admin_cancel_enrollment(enrollment_id: int, admin: User = Depends(require_admin), db: DbSession = Depends(get_db)):
    e = db.get(CampEnrollment, enrollment_id)
    if e is None:
        raise api_error(404, "enrollment_not_found", "报名记录不存在")
    if e.status == CampEnrollStatus.CANCELLED:
        return {"ok": True, "status": e.status}
    e.status = CampEnrollStatus.CANCELLED
    db.commit()
    audit(db, admin, "camp.enrollment.cancel", str(enrollment_id))
    return {"ok": True, "status": e.status}


# --------------------------------------------------------------------------- 作业提交与点评

@router.get("/camps/{camp_id}/submissions")
def admin_list_submissions(camp_id: int, filter: str = Query("all", pattern="^(all|latest|featured)$"),
                           _: User = Depends(require_admin), db: DbSession = Depends(get_db)):
    camp = db.get(Camp, camp_id)
    if camp is None:
        raise api_error(404, "camp_not_found", "行动营不存在")
    stmt = (select(CampSubmission, CampAssignment, CampLesson, User)
            .join(CampAssignment, CampAssignment.id == CampSubmission.assignment_id)
            .join(CampLesson, CampLesson.id == CampAssignment.lesson_id)
            .join(User, User.id == CampSubmission.user_id)
            .where(CampSubmission.camp_id == camp_id))
    if filter == "featured":
        stmt = stmt.where(CampSubmission.is_featured == True)  # noqa: E712
    rows = db.execute(stmt.order_by(CampSubmission.updated_at.desc(), CampSubmission.id.desc()).limit(300)).all()
    items = [_sub_admin_dict(s, u, a, l) for s, a, l, u in rows]
    return {"items": items, "total": len(items)}


@router.patch("/submissions/{submission_id}")
def admin_review_submission(submission_id: int, payload: dict = Body(...), admin: User = Depends(require_admin), db: DbSession = Depends(get_db)):
    s = db.get(CampSubmission, submission_id)
    if s is None:
        raise api_error(404, "submission_not_found", "作业提交不存在")
    if "mentor_comment" in payload:
        s.mentor_comment = str(payload.get("mentor_comment") or "").strip()
        s.commented_by = admin.id
        s.commented_at = utcnow()
    if "is_featured" in payload:
        s.is_featured = _bool(payload.get("is_featured"), False)
    s.updated_at = utcnow()
    db.commit()
    audit(db, admin, "camp.submission.review", str(s.id))
    return {"ok": True}


# --------------------------------------------------------------------------- 公告

@router.get("/camps/{camp_id}/announcements")
def admin_list_announcements(camp_id: int, _: User = Depends(require_admin), db: DbSession = Depends(get_db)):
    camp = db.get(Camp, camp_id)
    if camp is None:
        raise api_error(404, "camp_not_found", "行动营不存在")
    rows = db.scalars(select(CampAnnouncement).where(CampAnnouncement.camp_id == camp_id)
                      .order_by(CampAnnouncement.pinned.desc(), CampAnnouncement.id.desc())).all()
    return {"items": [_announcement_dict(a) for a in rows], "total": len(rows)}


def _announcement_values(payload: dict, existing: CampAnnouncement | None = None) -> dict:
    def g(key, default=None):
        return payload.get(key) if key in payload else (getattr(existing, key, default) if existing is not None else default)
    title = str(g("title") or "").strip()
    if not title:
        raise api_error(400, "invalid_field", "公告标题不能为空")
    status = str(g("status") or ContentStatus.PUBLISHED).strip()
    if status not in (ContentStatus.DRAFT, ContentStatus.PUBLISHED):
        raise api_error(400, "invalid_field", "状态仅支持 draft / published")
    return {"title": title, "content_md": str(g("content_md") or ""), "pinned": _bool(g("pinned"), False), "status": status}


@router.post("/camps/{camp_id}/announcements")
def admin_create_announcement(camp_id: int, payload: dict = Body(...), admin: User = Depends(require_admin), db: DbSession = Depends(get_db)):
    camp = db.get(Camp, camp_id)
    if camp is None:
        raise api_error(404, "camp_not_found", "行动营不存在")
    vals = _announcement_values(payload)
    a = CampAnnouncement(camp_id=camp_id, **vals)
    if vals["status"] == ContentStatus.PUBLISHED:
        a.published_at = utcnow()
    db.add(a)
    db.commit()
    db.refresh(a)
    audit(db, admin, "camp.announcement.create", f"{camp_id}:{a.id}")
    return _announcement_dict(a)


@router.patch("/announcements/{announcement_id}")
def admin_update_announcement(announcement_id: int, payload: dict = Body(...), admin: User = Depends(require_admin), db: DbSession = Depends(get_db)):
    a = db.get(CampAnnouncement, announcement_id)
    if a is None:
        raise api_error(404, "announcement_not_found", "公告不存在")
    old_status = a.status
    vals = _announcement_values(payload, a)
    for k, v in vals.items():
        setattr(a, k, v)
    if vals["status"] == ContentStatus.PUBLISHED and (old_status != ContentStatus.PUBLISHED or not a.published_at):
        a.published_at = utcnow()
    db.commit()
    db.refresh(a)
    audit(db, admin, "camp.announcement.update", str(a.id))
    return _announcement_dict(a)


@router.delete("/announcements/{announcement_id}")
def admin_delete_announcement(announcement_id: int, admin: User = Depends(require_admin), db: DbSession = Depends(get_db)):
    a = db.get(CampAnnouncement, announcement_id)
    if a is None:
        raise api_error(404, "announcement_not_found", "公告不存在")
    db.delete(a)
    db.commit()
    audit(db, admin, "camp.announcement.delete", str(announcement_id))
    return {"ok": True}


# --------------------------------------------------------------------------- 结营结算

@router.post("/camps/{camp_id}/settle")
def admin_settle_camp(camp_id: int, admin: User = Depends(require_admin), db: DbSession = Depends(get_db)):
    camp = db.get(Camp, camp_id)
    if camp is None:
        raise api_error(404, "camp_not_found", "行动营不存在")
    now = utcnow()
    if now <= camp.end_at:
        raise api_error(400, "camp_not_ended", "行动营尚未到达结营时间，暂不能结算")
    required_ids = set(db.scalars(
        select(CampAssignment.id).where(CampAssignment.camp_id == camp.id, CampAssignment.required == True)  # noqa: E712
    ).all())
    enrollments = list(db.scalars(
        select(CampEnrollment).where(
            CampEnrollment.camp_id == camp.id, CampEnrollment.status == CampEnrollStatus.ACTIVE
        )
    ).all())
    completed = 0
    for e in enrollments:
        if required_ids:
            submitted = set(db.scalars(select(CampSubmission.assignment_id).where(
                CampSubmission.user_id == e.user_id, CampSubmission.assignment_id.in_(required_ids)
            )).all())
            if not required_ids.issubset(submitted):
                continue
        e.status = CampEnrollStatus.COMPLETED
        e.completed_at = now
        completed += 1
    db.commit()
    audit(db, admin, "camp.settle", str(camp_id), completed=completed)
    return {"ok": True, "completed": completed, "remaining": len(enrollments) - completed}
