"""博客：公开文章列表 / 详情（浏览量自增）/ 标签。"""
from __future__ import annotations

from fastapi import APIRouter, Depends, Query
from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session as DbSession

from ..db import get_db
from ..deps import api_error
from ..models import BlogPost, ContentStatus
from ..serializers import post_card, post_detail, tags_list

router = APIRouter(prefix="/api/blog")


@router.get("/posts")
def list_posts(
    q: str = "",
    tag: str = "",
    page: int = Query(1, ge=1),
    page_size: int = Query(9, ge=1, le=50),
    db: DbSession = Depends(get_db),
):
    stmt = select(BlogPost).where(BlogPost.status == ContentStatus.PUBLISHED)
    if q.strip():
        kw = f"%{q.strip()}%"
        stmt = stmt.where(or_(BlogPost.title.like(kw), BlogPost.summary.like(kw), BlogPost.tags.like(kw)))
    if tag.strip():
        stmt = stmt.where(BlogPost.tags.like(f"%{tag.strip()}%"))
    total = db.scalar(select(func.count()).select_from(stmt.subquery())) or 0
    rows = list(db.scalars(
        stmt.order_by(BlogPost.featured.desc(), BlogPost.published_at.desc(), BlogPost.id.desc())
        .offset((page - 1) * page_size).limit(page_size)
    ).all())
    # 标签云：全量已发布文章的标签计数（不受当前筛选影响）
    all_tags: dict[str, int] = {}
    for raw in db.scalars(select(BlogPost.tags).where(BlogPost.status == ContentStatus.PUBLISHED)).all():
        for t in tags_list(raw):
            all_tags[t] = all_tags.get(t, 0) + 1
    return {
        "items": [post_card(p) for p in rows],
        "total": total,
        "page": page,
        "page_size": page_size,
        "tags": list(all_tags.keys()),
    }


@router.get("/posts/{slug}")
def post_detail_view(slug: str, db: DbSession = Depends(get_db)):
    p = db.scalar(select(BlogPost).where(BlogPost.slug == slug))
    if p is None or p.status != ContentStatus.PUBLISHED:
        raise api_error(404, "post_not_found", "文章不存在或已下线")
    p.view_count = (p.view_count or 0) + 1
    db.commit()
    db.refresh(p)

    # 上一篇 / 下一篇（按发布时间倒序）
    ordered = list(db.scalars(
        select(BlogPost).where(BlogPost.status == ContentStatus.PUBLISHED)
        .order_by(BlogPost.published_at.desc(), BlogPost.id.desc())
    ).all())
    ids = [x.id for x in ordered]
    idx = ids.index(p.id)
    newer = ordered[idx - 1] if idx > 0 else None
    older = ordered[idx + 1] if idx + 1 < len(ordered) else None
    return {
        **post_detail(p),
        "prev": {"title": newer.title, "slug": newer.slug} if newer else None,
        "next": {"title": older.title, "slug": older.slug} if older else None,
    }