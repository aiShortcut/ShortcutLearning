"""资源：用效率豆解锁（买断）+ 取下载地址。"""
from __future__ import annotations

from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session as DbSession

from .. import access, beans
from ..config import settings
from ..db import get_db
from ..deps import api_error, get_current_user
from ..models import ContentStatus, Course, Resource, User
from ..security import make_media_token
from ..serializers import unlocked_resource_ids

router = APIRouter(prefix="/api/resources")


def _resource_or_404(db: DbSession, resource_id: int) -> Resource:
    r = db.get(Resource, resource_id)
    if r is None or r.status != ContentStatus.ON:
        raise api_error(404, "resource_not_found", "资源不存在或已下架")
    return r


def _has_access(db: DbSession, user: User, r: Resource) -> bool:
    if r.id in unlocked_resource_ids(db, user):
        return True
    if r.price_beans <= 0:
        return True
    if r.course_id:
        course = db.get(Course, r.course_id)
        if course is not None and access.access_state(db, user, course)["purchased"]:
            return True
    return False


@router.post("/{resource_id}/unlock")
def unlock_resource(resource_id: int, user: User = Depends(get_current_user), db: DbSession = Depends(get_db)):
    r = _resource_or_404(db, resource_id)
    if _has_access(db, user, r) and r.id not in unlocked_resource_ids(db, user):
        # 已购关联课程或免费资源：补写一条解锁记录，方便「我的资源」展示（不扣豆）
        try:
            beans.unlock_resource(db, user, r)
        except beans.InsufficientBeans:  # pragma: no cover - 免费/课程权益不会触发
            pass
        db.refresh(user)
        return {"ok": True, "newly": False, "unlocked": True, "beans": user.beans, "cost": 0}
    try:
        unlock, newly = beans.unlock_resource(db, user, r)
    except beans.InsufficientBeans as exc:
        db.rollback()
        raise api_error(
            400, "beans_insufficient",
            f"效率豆不足，还差 {exc.shortfall} 豆（可签到领取）",
            shortfall=exc.shortfall, balance=user.beans, need=r.price_beans,
        )
    db.refresh(user)
    return {"ok": True, "newly": newly, "unlocked": True, "beans": user.beans, "cost": unlock.beans_cost if newly else 0}


@router.post("/{resource_id}/download-url")
def download_url(resource_id: int, user: User = Depends(get_current_user), db: DbSession = Depends(get_db)):
    r = _resource_or_404(db, resource_id)
    if not _has_access(db, user, r):
        raise api_error(403, "not_unlocked", "请先解锁该资源")
    token = make_media_token("file", f"resource:{r.id}", str(user.id), ttl=60)
    r.download_count = (r.download_count or 0) + 1
    db.commit()
    return {"url": f"/api/media/file/resource/{r.id}?t={token}", "file_name": r.file_name, "expires_in": 60}