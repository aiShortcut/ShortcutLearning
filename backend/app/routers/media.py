"""媒体下发：公开图片、视频（试看按 mdat 字节截断 + 放行 moov）、资源/技能包附件（签名 URL）、SSO 头像代理缓存。"""
from __future__ import annotations

import hashlib
import os
import re
from pathlib import Path

import httpx
from fastapi import APIRouter, Depends, Request
from fastapi.responses import FileResponse, RedirectResponse
from sqlalchemy.orm import Session as DbSession

from .. import media as md
from ..db import get_db
from ..deps import api_error
from ..models import Chapter, Resource, Skill, User
from ..security import verify_media_token

router = APIRouter(prefix="/api/media")

IMAGE_NAME_RE = re.compile(r"^[a-zA-Z0-9_-]{4,64}\.(png|jpg|jpeg|webp|gif)$")
MIME = {**md.IMAGE_MIME, **md.FILE_MIME}
TRIAL_MAX_BYTES = 128 * 1024 * 1024


@router.get("/image/{name}")
def get_image(name: str):
    if not IMAGE_NAME_RE.match(name):
        raise api_error(404, "not_found", "图片不存在")
    path = md.resolve_path(f"public/images/{name}")
    if not path.exists():
        raise api_error(404, "not_found", "图片不存在")
    ext = name.rsplit(".", 1)[1].lower()
    return FileResponse(path, media_type=md.IMAGE_MIME.get(ext, "application/octet-stream"))


# --------------------------------------------------------------------------- 用户头像（SSO 头像同源代理 + 本地缓存）

AVATAR_MAX_BYTES = 2 * 1024 * 1024
AVATAR_TIMEOUT = 6.0
# content-type → 存储扩展名（只接受图片，防止把任意内容当头像缓存下发）
AVATAR_EXT = {
    "image/svg+xml": "svg", "image/png": "png", "image/jpeg": "jpg",
    "image/jpg": "jpg", "image/webp": "webp", "image/gif": "gif",
}


def _download_avatar(url: str) -> tuple[bytes, str]:
    """抓取 SSO（或其上传目录 / DiceBear）头像，超限/非图片抛错。"""
    with httpx.stream("GET", url, timeout=AVATAR_TIMEOUT, follow_redirects=True,
                      headers={"User-Agent": "ShortcutLearning-avatar/1.0"}) as resp:
        if resp.status_code != 200:
            raise ValueError(f"HTTP {resp.status_code}")
        ctype = (resp.headers.get("content-type") or "").split(";", 1)[0].strip().lower()
        if ctype not in AVATAR_EXT:
            raise ValueError("not image")
        buf = bytearray()
        for chunk in resp.iter_bytes(64 * 1024):
            buf.extend(chunk)
            if len(buf) > AVATAR_MAX_BYTES:
                raise ValueError("too large")
    if not buf:
        raise ValueError("empty")
    return bytes(buf), AVATAR_EXT[ctype]


@router.get("/avatar/{user_id}")
def get_avatar(user_id: int, db: DbSession = Depends(get_db)):
    """同源头像：返回 users.avatar 对应图片。

    上游（ShortcutSSO / DiceBear）可能是相对路径或外链且加载慢，这里按「源 URL 哈希」缓存到本地磁盘后下发，
    前端统一用 /api/media/avatar/{id}?v={avatar_ver} 引用；源 URL 变化时哈希变化，自然重新抓取。
    """
    user = db.get(User, user_id)
    src = ((user.avatar if user else "") or "").strip()
    if not src.startswith(("http://", "https://")):
        raise api_error(404, "not_found", "未设置头像")
    key = hashlib.sha1(src.encode("utf-8")).hexdigest()[:24]
    for ext in ("svg", "png", "jpg", "webp", "gif"):
        path = md.resolve_path(f"public/avatars/{key}.{ext}")
        if path.exists() and path.stat().st_size > 0:
            return FileResponse(path, media_type=md.IMAGE_MIME[ext], headers={"Cache-Control": "public, max-age=86400"})
    try:
        data, ext = _download_avatar(src)
    except Exception:
        raise api_error(404, "not_found", "头像获取失败")
    path = md.resolve_path(f"public/avatars/{key}.{ext}")
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(f".{path.name}.{os.getpid()}.tmp")
    try:
        tmp.write_bytes(data)
        os.replace(tmp, path)
    finally:
        if tmp.exists():
            try:
                tmp.unlink()
            except OSError:
                pass
    return FileResponse(path, media_type=md.IMAGE_MIME[ext], headers={"Cache-Control": "public, max-age=86400"})


@router.get("/video/{chapter_id}")
def get_video(chapter_id: int, request: Request, t: str = "", db: DbSession = Depends(get_db)):
    extra = verify_media_token(t, "video", str(chapter_id))
    if extra is None:
        raise api_error(403, "invalid_token", "播放地址无效或已过期")
    parts = extra.split(":")
    if len(parts) != 3:
        raise api_error(403, "invalid_token", "播放地址无效")
    mode, trial_end_s, _uid = parts
    ch = db.get(Chapter, chapter_id)
    if ch is None or not ch.is_active or not ch.video_key:
        raise api_error(404, "video_not_found", "视频不存在")
    path = md.resolve_path(ch.video_key)
    if not path.exists():
        raise api_error(404, "video_not_found", "视频文件不存在")

    max_byte = None
    allow_box = None
    if mode != "full":
        try:
            meta = md.parse_mp4(path)
        except ValueError:
            meta = None
        if meta is not None:
            dur = float(ch.duration_sec or meta["duration_sec"] or 1)
            te = float(trial_end_s or 0)
            if te < dur:
                mdat_len = max(1, meta["mdat_end"] - meta["mdat_start"])
                # 试看字节上限：按时长比例折算（+3% 余量），并封顶 128MB，防止高码率长视频的试看把磁盘/带宽打满
                allowed = min(int(mdat_len * (te / dur) * 1.03) + 1024, TRIAL_MAX_BYTES)
                max_byte = meta["mdat_start"] + allowed
                allow_box = (meta["moov_start"], meta["moov_end"])
    return md.range_response(
        request, path, content_type="video/mp4", inline=True, max_byte=max_byte, allow_box=allow_box
    )


@router.get("/file/{kind}/{ref_id}")
def get_file(kind: str, ref_id: int, request: Request, t: str = "", db: DbSession = Depends(get_db)):
    if kind not in ("resource", "skill"):
        raise api_error(404, "not_found", "文件不存在")
    extra = verify_media_token(t, "file", f"{kind}:{ref_id}")
    if extra is None:
        raise api_error(403, "invalid_token", "下载地址无效或已过期")
    if kind == "resource":
        obj = db.get(Resource, ref_id)
        if obj is None:
            raise api_error(404, "not_found", "资源不存在")
        key, name = obj.file_key, obj.file_name
    else:
        obj = db.get(Skill, ref_id)
        if obj is None or not obj.file_key:
            raise api_error(404, "not_found", "技能包附件不存在")
        key, name = obj.file_key, obj.file_name or f"{obj.slug}.zip"
    path = md.resolve_path(key)
    if not path.exists():
        raise api_error(404, "not_found", "文件不存在")
    ext = (name.rsplit(".", 1)[-1] if "." in name else "").lower()
    return md.range_response(
        request, path, content_type=MIME.get(ext, "application/octet-stream"), filename=name, inline=False
    )