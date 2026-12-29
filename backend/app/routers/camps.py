"""行动营（固定班期训练营）：公开目录、报名支付、营内课次/作业/提交/作业广场。"""
from __future__ import annotations

import hashlib
import uuid
from datetime import datetime

from fastapi import APIRouter, Body, Depends, File, Query, UploadFile
from sqlalchemy import func, select
from sqlalchemy.orm import Session as DbSession

from .. import media as md
from .. import members, payments, settings_store as ss
from ..db import get_db
from ..deps import api_error, get_current_user, get_optional_user
from ..models import (
    Camp,
    CampAnnouncement,
    CampAssignment,
    CampEnrollment,
    CampEnrollStatus,
    CampLesson,
    CampSubmission,
    Chapter,
    ContentStatus,
    Course,
    Order,
    OrderSource,
    OrderStatus,
    OrderType,
    Role,
    User,
)
from ..security import utcnow

router = APIRouter(prefix="/api")

PHASE_LABELS = {
    "upcoming": "即将报名",
    "enrolling": "报名中",
    "starting": "即将开营",
    "ongoing": "进行中",
    "ended": "已结束",
}


def iso_z(dt: datetime | None) -> str | None:
    return dt.isoformat() + "Z" if dt else None


def camp_phase(camp: Camp, now: datetime | None = None) -> str:
    now = now or utcnow()
    if now < camp.enroll_start_at:
        return "upcoming"
    if now <= camp.enroll_end_at:
        return "enrolling"
    if now < camp.start_at:
        return "starting"
    if now <= camp.end_at:
        return "ongoing"
    return "ended"


def enroll_count(db: DbSession, camp_id: int) -> int:
    return int(db.scalar(
        select(func.count()).select_from(CampEnrollment).where(
            CampEnrollment.camp_id == camp_id,
            CampEnrollment.status.in_((CampEnrollStatus.ACTIVE, CampEnrollStatus.COMPLETED)),
        )
    ) or 0)


def is_full(db: DbSession, camp: Camp, extra_pending: int = 0) -> bool:
    if not camp.capacity:
        return False
    return enroll_count(db, camp.id) + extra_pending >= camp.capacity


def member_eligible(db: DbSession, camp: Camp, user: User | None) -> bool:
    if user is None or not camp.member_free:
        return False
    return members.active_rank(db, user.id) >= int(camp.member_free_level or 1)


def _enrollment(db: DbSession, camp_id: int, user_id: int | None) -> CampEnrollment | None:
    if not user_id:
        return None
    return db.scalar(select(CampEnrollment).where(CampEnrollment.camp_id == camp_id, CampEnrollment.user_id == user_id))


def _has_room_access(db: DbSession, camp: Camp, user: User | None) -> bool:
    if user is None:
        return False
    if user.role == Role.ADMIN:
        return True
    e = _enrollment(db, camp.id, user.id)
    return e is not None and e.status in (CampEnrollStatus.ACTIVE, CampEnrollStatus.COMPLETED)


def _published_camp(db: DbSession, slug: str) -> Camp:
    camp = db.scalar(select(Camp).where(Camp.slug == slug))
    if camp is None or camp.status != ContentStatus.PUBLISHED:
        raise api_error(404, "camp_not_found", "行动营不存在或已下架")
    return camp


def _user_brief(u: User | None) -> dict:
    if u is None:
        return {"id": None, "nickname": "学员", "avatar": None, "avatar_ver": ""}
    avatar = (u.avatar or "").strip()
    return {
        "id": u.id, "nickname": u.nickname or f"学员{u.id}", "avatar": avatar or None,
        "avatar_ver": hashlib.sha1(avatar.encode("utf-8")).hexdigest()[:10] if avatar else "",
    }


def camp_card(db: DbSession, camp: Camp, user: User | None = None, now: datetime | None = None) -> dict:
    now = now or utcnow()
    phase = camp_phase(camp, now)
    e = _enrollment(db, camp.id, user.id if user else None)
    count = enroll_count(db, camp.id)
    remaining = max(0, camp.capacity - count) if camp.capacity else None
    return {
        "id": camp.id, "title": camp.title, "slug": camp.slug, "cover": camp.cover, "color": camp.color,
        "summary": camp.summary, "enroll_start_at": iso_z(camp.enroll_start_at), "enroll_end_at": iso_z(camp.enroll_end_at),
        "start_at": iso_z(camp.start_at), "end_at": iso_z(camp.end_at),
        "capacity": camp.capacity, "enrolled_count": count, "remaining": remaining,
        "price_cents": camp.price_cents, "member_free": bool(camp.member_free),
        "member_free_level": int(camp.member_free_level or 1),
        "member_free_level_name": members.level_label(db, int(camp.member_free_level or 1)) if camp.member_free else None,
        "phase": phase, "phase_label": PHASE_LABELS[phase], "featured": bool(camp.featured),
        "enrolled": bool(e and e.status in (CampEnrollStatus.ACTIVE, CampEnrollStatus.COMPLETED)),
        "enrollment_status": e.status if e else None,
    }


def progress_for(db: DbSession, camp_id: int, user_id: int) -> tuple[int, int]:
    """返回 (已完成必做数, 必做总数)。"""
    required_ids = set(db.scalars(
        select(CampAssignment.id).where(CampAssignment.camp_id == camp_id, CampAssignment.required == True)  # noqa: E712
    ).all())
    if not required_ids:
        return 0, 0
    submitted = set(db.scalars(
        select(CampSubmission.assignment_id).where(
            CampSubmission.user_id == user_id, CampSubmission.assignment_id.in_(required_ids)
        )
    ).all())
    return len(submitted), len(required_ids)


def submission_dict(s: CampSubmission, u: User | None, assignment: CampAssignment | None = None,
                    lesson: CampLesson | None = None) -> dict:
    return {
        "id": s.id, "assignment_id": s.assignment_id, "lesson_id": assignment.lesson_id if assignment else None,
        "assignment_title": assignment.title if assignment else "", "lesson_title": lesson.title if lesson else "",
        "user": _user_brief(u), "content": s.content, "images": s.images or [], "link_url": s.link_url,
        "is_late": bool(s.is_late), "is_featured": bool(s.is_featured), "mentor_comment": s.mentor_comment or "",
        "commented_at": iso_z(s.commented_at), "created_at": iso_z(s.created_at), "updated_at": iso_z(s.updated_at),
    }


# --------------------------------------------------------------------------- 公开目录

@router.get("/camps")
def list_camps(
    status: str = "",
    user: User | None = Depends(get_optional_user),
    db: DbSession = Depends(get_db),
):
    now = utcnow()
    rows = list(db.scalars(
        select(Camp).where(Camp.status == ContentStatus.PUBLISHED)
        .order_by(Camp.featured.desc(), Camp.sort.asc(), Camp.start_at.desc(), Camp.id.desc())
    ).all())
    items = []
    for c in rows:
        phase = camp_phase(c, now)
        card = camp_card(db, c, user, now)
        card["lesson_count"] = int(db.scalar(
            select(func.count()).select_from(CampLesson).where(CampLesson.camp_id == c.id)
        ) or 0)
        if status == "enrolling" and phase not in ("enrolling", "starting"):
            continue
        if status == "ongoing" and phase != "ongoing":
            continue
        if status == "ended" and phase != "ended":
            continue
        card["phase_order"] = {"ongoing": 0, "enrolling": 1, "starting": 2, "upcoming": 3, "ended": 9}.get(phase, 5)
        items.append(card)
    items.sort(key=lambda x: (x["phase_order"], x["id"]))
    return {"items": items, "total": len(items)}


@router.get("/camps/{slug}")
def camp_detail(slug: str, user: User | None = Depends(get_optional_user), db: DbSession = Depends(get_db)):
    camp = _published_camp(db, slug)
    now = utcnow()
    card = camp_card(db, camp, user, now)
    lessons = list(db.scalars(
        select(CampLesson).where(CampLesson.camp_id == camp.id).order_by(CampLesson.sort.asc(), CampLesson.id.asc())
    ).all())
    assignments = list(db.scalars(
        select(CampAssignment).where(CampAssignment.camp_id == camp.id).order_by(CampAssignment.sort.asc(), CampAssignment.id.asc())
    ).all())
    by_lesson: dict[int, list[dict]] = {}
    for a in assignments:
        by_lesson.setdefault(a.lesson_id, []).append({
            "id": a.id, "title": a.title, "required": bool(a.required), "due_at": iso_z(a.due_at), "sort": a.sort,
        })
    courses = {c.id: c for c in db.scalars(select(Course).where(Course.id.in_({l.course_id for l in lessons if l.course_id}))).all()} if any(l.course_id for l in lessons) else {}
    lesson_items = []
    for l in lessons:
        course = courses.get(l.course_id) if l.course_id else None
        lesson_items.append({
            "id": l.id, "title": l.title, "summary": l.summary, "content_md": l.content_md,
            "start_at": iso_z(l.start_at), "course_id": l.course_id, "chapter_id": l.chapter_id,
            "course": {"id": course.id, "title": course.title} if course and course.status == ContentStatus.ON else None,
            "link_url": l.link_url, "link_label": l.link_label, "sort": l.sort,
            "assignments": by_lesson.get(l.id, []),
        })
    return {
        **card,
        "description_md": camp.description_md,
        "lesson_count": len(lessons),
        "assignment_count": len(assignments),
        "required_assignment_count": sum(1 for a in assignments if a.required),
        "lessons": lesson_items,
        "member_eligible": member_eligible(db, camp, user),
        "enrollment": ({**enrollment_dict(_enrollment(db, camp.id, user.id))} if user and _enrollment(db, camp.id, user.id) and _enrollment(db, camp.id, user.id).status != CampEnrollStatus.CANCELLED else None),
    }


# --------------------------------------------------------------------------- 报名

def enrollment_dict(e: CampEnrollment) -> dict:
    return {
        "id": e.id, "camp_id": e.camp_id, "user_id": e.user_id, "order_id": e.order_id,
        "source": e.source, "status": e.status, "joined_at": iso_z(e.joined_at),
        "completed_at": iso_z(e.completed_at), "remark": e.remark or "",
    }


@router.post("/camps/{camp_id}/join")
def join_camp(camp_id: int, user: User = Depends(get_current_user), db: DbSession = Depends(get_db)):
    camp = db.get(Camp, camp_id)
    if camp is None or camp.status != ContentStatus.PUBLISHED:
        raise api_error(404, "camp_not_found", "行动营不存在或已下架")
    now = utcnow()
    e = _enrollment(db, camp.id, user.id)
    if e and e.status in (CampEnrollStatus.ACTIVE, CampEnrollStatus.COMPLETED):
        return {"joined": True, "already": True, "enrollment": enrollment_dict(e)}
    phase = camp_phase(camp, now)
    if phase != "enrolling":
        raise api_error(400, "enroll_closed", "当前不在报名时间内")
    if is_full(db, camp):
        raise api_error(400, "camp_full", "名额已满")
    source = None
    if camp.price_cents <= 0:
        source = "free"
    elif member_eligible(db, camp, user):
        source = "member"
    if source is None:
        raise api_error(409, "payment_required", "需要付费报名", price_cents=camp.price_cents)
    if e is None:
        e = CampEnrollment(camp_id=camp.id, user_id=user.id, source=source, status=CampEnrollStatus.ACTIVE, joined_at=now)
        db.add(e)
    else:
        e.status = CampEnrollStatus.ACTIVE
        e.source = source
        e.order_id = None
        e.joined_at = now
        e.completed_at = None
    db.commit()
    db.refresh(e)
    return {"joined": True, "already": False, "enrollment": enrollment_dict(e)}


@router.post("/camps/{camp_id}/orders")
def create_camp_order(camp_id: int, user: User = Depends(get_current_user), db: DbSession = Depends(get_db)):
    from .orders import _new_order_no, close_expired_orders

    camp = db.get(Camp, camp_id)
    if camp is None or camp.status != ContentStatus.PUBLISHED:
        raise api_error(404, "camp_not_found", "行动营不存在或已下架")
    close_expired_orders(db)
    now = utcnow()
    e = _enrollment(db, camp.id, user.id)
    if e and e.status in (CampEnrollStatus.ACTIVE, CampEnrollStatus.COMPLETED):
        raise api_error(409, "already_joined", "你已加入该行动营")
    if camp_phase(camp, now) != "enrolling":
        raise api_error(400, "enroll_closed", "当前不在报名时间内")
    if camp.price_cents <= 0:
        raise api_error(400, "invalid_order", "免费行动营请直接加入")
    if member_eligible(db, camp, user):
        raise api_error(409, "member_free_available", "你符合会员免费条件，可直接加入")

    olds = db.scalars(select(Order).where(
        Order.user_id == user.id, Order.camp_id == camp.id, Order.order_type == OrderType.CAMP, Order.status == OrderStatus.PENDING
    )).all()
    for o in olds:
        o.status = OrderStatus.CLOSED
        o.closed_at = now
    db.flush()
    pending = int(db.scalar(
        select(func.count()).select_from(Order).where(
            Order.camp_id == camp.id, Order.order_type == OrderType.CAMP, Order.status == OrderStatus.PENDING
        )
    ) or 0)
    if is_full(db, camp, extra_pending=pending):
        raise api_error(400, "camp_full", "名额已满")

    order = Order(
        order_no=_new_order_no(), user_id=user.id, camp_id=camp.id, order_type=OrderType.CAMP,
        amount_cents=camp.price_cents, source=OrderSource.ONLINE,
    )
    db.add(order)
    db.flush()
    try:
        order.code_url = payments.create_native_code_url(order.order_no, f"{ss.site_name(db)}-{camp.title}", camp.price_cents)
    except Exception as exc:
        order.status = OrderStatus.CLOSED
        order.closed_at = utcnow()
        db.commit()
        raise api_error(502, "pay_create_failed", f"支付下单失败：{exc}")
    db.commit()
    return {
        "order_no": order.order_no, "camp_id": camp.id, "amount_cents": order.amount_cents,
        "status": order.status, "code_url": order.code_url,
        "pay_url": order.code_url if order.code_url and order.code_url.startswith(("http", "/")) else "",
    }


def fulfill_camp_order(db: DbSession, order: Order) -> None:
    """支付成功后幂等创建/恢复行动营报名（在 mark_paid 的事务中调用）。"""
    if not order.camp_id:
        return
    camp = db.get(Camp, order.camp_id)
    if camp is None:
        return
    e = _enrollment(db, camp.id, order.user_id)
    now = utcnow()
    if e is None:
        db.add(CampEnrollment(
            camp_id=camp.id, user_id=order.user_id, order_id=order.id,
            source="paid", status=CampEnrollStatus.ACTIVE, joined_at=now,
        ))
    elif e.status == CampEnrollStatus.CANCELLED:
        e.status = CampEnrollStatus.ACTIVE
        e.order_id = order.id
        e.source = "paid"
        e.joined_at = now
        e.completed_at = None


# --------------------------------------------------------------------------- 我的行动营 / 营内

@router.get("/me/camps")
def my_camps(user: User = Depends(get_current_user), db: DbSession = Depends(get_db)):
    rows = list(db.scalars(
        select(CampEnrollment).where(
            CampEnrollment.user_id == user.id, CampEnrollment.status != CampEnrollStatus.CANCELLED
        ).order_by(CampEnrollment.joined_at.desc(), CampEnrollment.id.desc())
    ).all())
    now = utcnow()
    items = []
    for e in rows:
        camp = db.get(Camp, e.camp_id)
        if camp is None:
            continue
        card = camp_card(db, camp, user, now)
        done, total = progress_for(db, camp.id, user.id)
        card.update({
            "enrollment_status": e.status, "joined_at": iso_z(e.joined_at), "completed_at": iso_z(e.completed_at),
            "source": e.source, "done_required": done, "total_required": total,
            "my_status": (
                "completed" if e.status == CampEnrollStatus.COMPLETED else
                ("unfinished" if camp_phase(camp, now) == "ended" else "active")
            ),
        })
        items.append(card)
    order = {"ongoing": 0, "starting": 1, "enrolling": 2, "upcoming": 3, "ended": 9}
    items.sort(key=lambda x: order.get(x["phase"], 5))
    return {"items": items, "total": len(items)}


@router.get("/camps/{slug}/room")
def camp_room(slug: str, user: User = Depends(get_current_user), db: DbSession = Depends(get_db)):
    camp = db.scalar(select(Camp).where(Camp.slug == slug))
    if camp is None or (camp.status != ContentStatus.PUBLISHED and user.role != Role.ADMIN):
        raise api_error(404, "camp_not_found", "行动营不存在或已下架")
    is_admin = user.role == Role.ADMIN
    e = _enrollment(db, camp.id, user.id)
    if not is_admin and (e is None or e.status not in (CampEnrollStatus.ACTIVE, CampEnrollStatus.COMPLETED)):
        raise api_error(403, "not_enrolled", "请先报名加入该行动营")

    now = utcnow()
    lessons = list(db.scalars(
        select(CampLesson).where(CampLesson.camp_id == camp.id).order_by(CampLesson.sort.asc(), CampLesson.id.asc())
    ).all())
    assignments = list(db.scalars(
        select(CampAssignment).where(CampAssignment.camp_id == camp.id).order_by(CampAssignment.sort.asc(), CampAssignment.id.asc())
    ).all())
    my_subs = {s.assignment_id: s for s in db.scalars(
        select(CampSubmission).where(CampSubmission.camp_id == camp.id, CampSubmission.user_id == user.id)
    ).all()}
    assignments_by_lesson: dict[int, list[CampAssignment]] = {}
    for a in assignments:
        assignments_by_lesson.setdefault(a.lesson_id, []).append(a)
    course_ids = {l.course_id for l in lessons if l.course_id}
    courses = {c.id: c for c in db.scalars(select(Course).where(Course.id.in_(course_ids))).all()} if course_ids else {}
    chapter_ids = {l.chapter_id for l in lessons if l.chapter_id}
    chapters = {c.id: c for c in db.scalars(select(Chapter).where(Chapter.id.in_(chapter_ids))).all()} if chapter_ids else {}

    lesson_items = []
    for l in lessons:
        course = courses.get(l.course_id) if l.course_id else None
        chapter = chapters.get(l.chapter_id) if l.chapter_id else None
        alist = []
        for a in assignments_by_lesson.get(l.id, []):
            sub = my_subs.get(a.id)
            alist.append({
                "id": a.id, "lesson_id": a.lesson_id, "title": a.title, "description_md": a.description_md,
                "deliverable_hint": a.deliverable_hint, "due_at": iso_z(a.due_at),
                "required": bool(a.required), "sort": a.sort,
                "submission": submission_dict(sub, user, a, l) if sub else None,
            })
        lesson_items.append({
            "id": l.id, "title": l.title, "summary": l.summary, "content_md": l.content_md,
            "start_at": iso_z(l.start_at), "course_id": l.course_id, "chapter_id": l.chapter_id,
            "course": {"id": course.id, "title": course.title} if course and course.status == ContentStatus.ON else None,
            "chapter": {"id": chapter.id, "title": chapter.title} if chapter else None,
            "link_url": l.link_url, "link_label": l.link_label, "sort": l.sort,
            "assignments": alist,
        })
    announcements = list(db.scalars(
        select(CampAnnouncement).where(
            CampAnnouncement.camp_id == camp.id, CampAnnouncement.status == ContentStatus.PUBLISHED
        ).order_by(CampAnnouncement.pinned.desc(), CampAnnouncement.published_at.desc(), CampAnnouncement.id.desc())
    ).all())
    done, total = progress_for(db, camp.id, user.id)
    all_req_ids = {a.id for a in assignments if a.required}
    completed = all_req_ids.issubset(set(my_subs.keys()))
    return {
        "camp": {**camp_card(db, camp, user, now), "description_md": camp.description_md},
        "access": {"is_admin": is_admin, "enrolled": bool(e and e.status != CampEnrollStatus.CANCELLED)},
        "enrollment": enrollment_dict(e) if e else None,
        "lessons": lesson_items,
        "progress": {"done_required": done, "total_required": total, "completed": completed},
        "announcements": [
            {"id": a.id, "title": a.title, "content_md": a.content_md, "pinned": bool(a.pinned),
             "published_at": iso_z(a.published_at), "created_at": iso_z(a.created_at)}
            for a in announcements
        ],
        "can_submit": now <= camp.end_at and e is not None and e.status != CampEnrollStatus.CANCELLED,
        "server_now": iso_z(now),
    }


@router.put("/camps/{slug}/assignments/{assignment_id}/submission")
def submit_assignment(slug: str, assignment_id: int, payload: dict = Body(...), user: User = Depends(get_current_user), db: DbSession = Depends(get_db)):
    camp = _published_camp(db, slug)
    e = _enrollment(db, camp.id, user.id)
    if e is None or e.status not in (CampEnrollStatus.ACTIVE, CampEnrollStatus.COMPLETED):
        raise api_error(403, "not_enrolled", "请先报名加入该行动营")
    now = utcnow()
    if now > camp.end_at:
        raise api_error(400, "camp_ended", "行动营已结营，不能再提交作业")
    a = db.get(CampAssignment, assignment_id)
    if a is None or a.camp_id != camp.id:
        raise api_error(404, "assignment_not_found", "作业不存在")
    content = str(payload.get("content") or "").strip()
    if not content:
        raise api_error(400, "content_required", "请填写作业内容")
    if len(content) > 5000:
        raise api_error(400, "content_too_long", "作业内容不能超过 5000 字")
    raw_images = payload.get("images") or []
    if not isinstance(raw_images, list) or len(raw_images) > 6:
        raise api_error(400, "invalid_images", "最多上传 6 张图片")
    images = []
    for u in raw_images:
        s = str(u or "").strip()
        if not s.startswith(("/api/media/image/", "/api/media/", "http://", "https://")):
            raise api_error(400, "invalid_image", "图片地址不合法")
        images.append(s[:512])
    link_url = str(payload.get("link_url") or "").strip()
    if link_url and not link_url.startswith(("http://", "https://")):
        raise api_error(400, "invalid_link", "链接必须以 http:// 或 https:// 开头")
    sub = db.scalar(select(CampSubmission).where(CampSubmission.assignment_id == a.id, CampSubmission.user_id == user.id))
    if sub is None:
        sub = CampSubmission(camp_id=camp.id, assignment_id=a.id, user_id=user.id, created_at=now)
        db.add(sub)
    sub.content = content
    sub.images = images
    sub.link_url = link_url or None
    sub.is_late = bool(a.due_at and now > a.due_at)
    sub.updated_at = now
    db.commit()
    db.refresh(sub)
    lesson = db.get(CampLesson, a.lesson_id)
    return {"ok": True, "submission": submission_dict(sub, user, a, lesson)}


@router.get("/camps/{slug}/submissions")
def camp_submissions(slug: str, filter: str = Query("latest", pattern="^(latest|featured)$"),
                     user: User = Depends(get_current_user), db: DbSession = Depends(get_db)):
    camp = db.scalar(select(Camp).where(Camp.slug == slug))
    if camp is None or (camp.status != ContentStatus.PUBLISHED and user.role != Role.ADMIN):
        raise api_error(404, "camp_not_found", "行动营不存在或已下架")
    if not _has_room_access(db, camp, user):
        raise api_error(403, "not_enrolled", "请先报名加入该行动营")
    stmt = (select(CampSubmission, CampAssignment, CampLesson, User)
            .join(CampAssignment, CampAssignment.id == CampSubmission.assignment_id)
            .join(CampLesson, CampLesson.id == CampAssignment.lesson_id)
            .join(User, User.id == CampSubmission.user_id)
            .where(CampSubmission.camp_id == camp.id))
    if filter == "featured":
        stmt = stmt.where(CampSubmission.is_featured == True)  # noqa: E712
    rows = db.execute(stmt.order_by(CampSubmission.updated_at.desc(), CampSubmission.id.desc()).limit(100)).all()
    items = [submission_dict(s, u, a, l) for s, a, l, u in rows]
    return {"items": items, "total": len(items)}


CAMP_IMAGE_EXTS = {"png", "jpg", "jpeg", "webp", "gif"}
CAMP_IMAGE_MAX_BYTES = 5 * 1024 * 1024


@router.post("/camps/{slug}/images")
async def upload_camp_image(slug: str, file: UploadFile = File(...), user: User = Depends(get_current_user), db: DbSession = Depends(get_db)):
    camp = db.scalar(select(Camp).where(Camp.slug == slug))
    if camp is None or (camp.status != ContentStatus.PUBLISHED and user.role != Role.ADMIN):
        raise api_error(404, "camp_not_found", "行动营不存在或已下架")
    if not _has_room_access(db, camp, user):
        raise api_error(403, "not_enrolled", "请先报名加入该行动营")
    original = (file.filename or "image.png").strip()
    ext = original.rsplit(".", 1)[-1].lower() if "." in original else "png"
    if ext not in CAMP_IMAGE_EXTS:
        raise api_error(400, "invalid_file_type", "仅支持 png / jpg / jpeg / webp / gif 图片")
    data = await file.read(CAMP_IMAGE_MAX_BYTES + 1)
    if len(data) > CAMP_IMAGE_MAX_BYTES:
        raise api_error(400, "file_too_large", "单张图片不能超过 5MB")
    stem = uuid.uuid4().hex[:20]
    path = md.resolve_path(f"public/images/{stem}.{ext}")
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(data)
    return {"url": f"/api/media/image/{stem}.{ext}", "size": len(data)}
