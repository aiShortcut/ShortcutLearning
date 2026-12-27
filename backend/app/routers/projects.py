"""项目生态：ShortcutSSO 生态中已上线项目的公开列表 + 点击计数。"""
from __future__ import annotations

from fastapi import APIRouter, Depends
from sqlalchemy import select
from sqlalchemy.orm import Session as DbSession

from ..db import get_db
from ..deps import api_error
from ..models import ContentStatus, Project
from ..serializers import project_card

router = APIRouter(prefix="/api/projects")


@router.get("")
def list_projects(db: DbSession = Depends(get_db)):
    rows = list(db.scalars(
        select(Project).where(Project.status == ContentStatus.PUBLISHED).order_by(Project.sort.asc(), Project.id.asc())
    ).all())
    categories: list[str] = []
    for p in rows:
        if p.category and p.category not in categories:
            categories.append(p.category)
    return {"items": [project_card(p) for p in rows], "total": len(rows), "categories": categories}


@router.post("/{project_id}/visit")
def visit_project(project_id: int, db: DbSession = Depends(get_db)):
    p = db.get(Project, project_id)
    if p is None or p.status != ContentStatus.PUBLISHED:
        raise api_error(404, "project_not_found", "项目不存在或已下线")
    p.click_count = (p.click_count or 0) + 1
    db.commit()
    return {"ok": True, "click_count": p.click_count}