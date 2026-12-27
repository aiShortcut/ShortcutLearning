"""Agent 技能包：免费 / 效率豆解锁 + 附件下载。"""
from __future__ import annotations

from fastapi import APIRouter, Depends
from sqlalchemy import select
from sqlalchemy.orm import Session as DbSession

from .. import beans
from ..db import get_db
from ..deps import api_error, get_current_user
from ..models import ContentStatus, Skill, SkillUnlock, User
from ..security import make_media_token

router = APIRouter(prefix="/api/skills")
FILE_TTL = 60


def _skill_or_404(db: DbSession, skill_id: int) -> Skill:
    s = db.get(Skill, skill_id)
    if s is None or s.status != ContentStatus.PUBLISHED:
        raise api_error(404, "skill_not_found", "技能包不存在或已下架")
    return s


def _unlocked(db: DbSession, user: User, s: Skill) -> bool:
    if s.price_beans <= 0:
        return True
    row = db.scalar(select(SkillUnlock).where(SkillUnlock.user_id == user.id, SkillUnlock.skill_id == s.id))
    return row is not None


@router.post("/{skill_id}/unlock")
def unlock_skill(skill_id: int, user: User = Depends(get_current_user), db: DbSession = Depends(get_db)):
    s = _skill_or_404(db, skill_id)
    try:
        unlock, newly = beans.unlock_skill(db, user, s)
    except beans.InsufficientBeans as exc:
        db.rollback()
        raise api_error(
            400, "beans_insufficient",
            f"效率豆不足，还差 {exc.shortfall} 豆（可签到领取）",
            shortfall=exc.shortfall, balance=user.beans, need=s.price_beans,
        )
    db.refresh(user)
    return {"ok": True, "newly": newly, "unlocked": True, "beans": user.beans, "cost": unlock.beans_cost if newly else 0}


@router.post("/{skill_id}/download-url")
def download_url(skill_id: int, user: User = Depends(get_current_user), db: DbSession = Depends(get_db)):
    s = _skill_or_404(db, skill_id)
    if not _unlocked(db, user, s):
        raise api_error(403, "not_unlocked", "请先解锁该技能包")
    if not s.file_key:
        raise api_error(404, "no_file", "该技能包没有可下载的附件")
    token = make_media_token("file", f"skill:{s.id}", str(user.id), ttl=FILE_TTL)
    return {"url": f"/api/media/file/skill/{s.id}?t={token}", "file_name": s.file_name, "expires_in": FILE_TTL}