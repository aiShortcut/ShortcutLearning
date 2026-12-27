"""媒体下发：公开图片、视频（试看按 mdat 字节截断 + 放行 moov）、资源/技能包附件（签名 URL）。"""
from __future__ import annotations

import re

from fastapi import APIRouter, Depends, Request
from fastapi.responses import FileResponse
from sqlalchemy.orm import Session as DbSession

from .. import media as md
from ..db import get_db
from ..deps import api_error
from ..models import Chapter, Resource, Skill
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