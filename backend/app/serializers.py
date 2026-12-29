"""接口响应序列化（统一字段与价格/时长格式）。"""
from __future__ import annotations

from sqlalchemy import select
from sqlalchemy.orm import Session as DbSession

from .models import BlogPost, Chapter, Course, Project, Resource, ResourceUnlock, Skill, SkillUnlock, User


def skill_brief(skill: Skill | None) -> dict | None:
    if skill is None:
        return None
    return {
        "id": skill.id,
        "name": skill.name,
        "slug": skill.slug,
        "icon": skill.icon,
        "color": skill.color,
        "summary": skill.summary,
    }


def tags_list(raw: str | None) -> list[str]:
    if not raw:
        return []
    return [t.strip() for t in raw.replace("，", ",").split(",") if t.strip()]


def skill_card(skill: Skill, unlocked: bool) -> dict:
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
        "price_beans": skill.price_beans,
        "featured": bool(skill.featured),
        "unlocked": unlocked,
        "has_file": bool(skill.file_key),
        "view_count": skill.view_count,
    }


def course_card(course: Course, skill: Skill | None, purchased: bool = False, access_via: str | None = None) -> dict:
    return {
        "id": course.id,
        "title": course.title,
        "cover": course.cover,
        "type": course.type,
        "price_cents": course.price_cents,
        "member_free": bool(getattr(course, "member_free", False)),
        "member_free_level": int(getattr(course, "member_free_level", 1) or 1),
        "access_via": access_via,
        "intro": course.intro[:120],
        "valid_days": course.valid_days,
        "trial_seconds": course.trial_seconds,
        "trial_chapters": course.trial_chapters,
        "purchased": purchased,
    }


def chapter_brief(ch: Chapter) -> dict:
    return {
        "id": ch.id,
        "title": ch.title,
        "type": ch.type,
        "duration_sec": ch.duration_sec,
        "is_trial": bool(ch.is_trial),
        "sort": ch.sort,
    }


def chapter_material_dict(m) -> dict:
    return {
        "id": m.id,
        "category": m.category,
        "name": m.name or "",
        "intro": m.intro or "",
        "url": m.url or "",
        "content": m.content or "",
        "sort": m.sort or 0,
    }


def resource_card(r: Resource, skill: Skill | None, unlocked: bool, has_access: bool) -> dict:
    return {
        "id": r.id,
        "title": r.title,
        "cover": r.cover,
        "file_ext": r.file_ext,
        "file_size": r.file_size,
        "price_beans": r.price_beans,
        "course_id": r.course_id,
        "unlocked": unlocked or has_access,
        "download_count": r.download_count,
    }


def unlocked_resource_ids(db: DbSession, user: User | None) -> set[int]:
    if user is None:
        return set()
    rows = db.scalars(select(ResourceUnlock.resource_id).where(ResourceUnlock.user_id == user.id)).all()
    return set(rows)


def unlocked_skill_ids(db: DbSession, user: User | None) -> set[int]:
    if user is None:
        return set()
    rows = db.scalars(select(SkillUnlock.skill_id).where(SkillUnlock.user_id == user.id)).all()
    return set(rows)


def project_card(p: Project) -> dict:
    return {
        "id": p.id,
        "name": p.name,
        "tagline": p.tagline,
        "description": p.description,
        "url": p.url,
        "icon": p.icon,
        "emoji": p.emoji or "🚀",
        "color": p.color or "#DCEBFF",
        "category": p.category,
        "tags": tags_list(p.tags),
        "click_count": p.click_count,
    }


def _iso(dt) -> str | None:
    return dt.isoformat() + "Z" if dt else None


def read_minutes(content_md: str) -> int:
    """按中文阅读速度约 400 字/分钟估算阅读时长（至少 1 分钟）。"""
    text = "".join((content_md or "").split())
    return max(1, round(len(text) / 400))


def post_card(p: BlogPost) -> dict:
    return {
        "id": p.id,
        "title": p.title,
        "slug": p.slug,
        "summary": p.summary,
        "cover": p.cover,
        "emoji": p.emoji or "📝",
        "tags": tags_list(p.tags),
        "author": p.author,
        "featured": bool(p.featured),
        "view_count": p.view_count,
        "read_minutes": read_minutes(p.content_md),
        "published_at": _iso(p.published_at),
    }


def post_detail(p: BlogPost) -> dict:
    return {
        **post_card(p),
        "content_md": p.content_md,
        "created_at": _iso(p.created_at),
        "updated_at": _iso(p.updated_at),
    }


def skill_file_info(skill: Skill) -> dict | None:
    if not skill.file_key:
        return None
    return {"file_name": skill.file_name, "file_size": skill.file_size, "file_ext": skill.file_ext}