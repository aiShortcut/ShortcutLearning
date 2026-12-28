"""私有媒体存储：保存上传、MP4 结构解析（时长 + 试看字节上限）、Range 流式下发。"""
from __future__ import annotations

import shutil
import uuid
from pathlib import Path
from typing import BinaryIO, Iterator

from fastapi import Request
from fastapi.responses import Response, StreamingResponse

from .config import settings

IMAGE_EXTS = {"png", "jpg", "jpeg", "webp", "gif"}
FILE_EXTS = {
    "zip", "rar", "7z", "tar", "gz", "tgz", "pdf", "md", "txt", "json", "yaml", "yml",
    "py", "js", "ts", "csv", "doc", "docx", "xls", "xlsx", "ppt", "pptx", "png", "jpg",
    "jpeg", "webp", "mp4", "skill", "skl",
}
IMAGE_MIME = {"png": "image/png", "jpg": "image/jpeg", "jpeg": "image/jpeg", "webp": "image/webp", "gif": "image/gif", "svg": "image/svg+xml"}
FILE_MIME = {
    "pdf": "application/pdf", "zip": "application/zip", "txt": "text/plain; charset=utf-8",
    "md": "text/markdown; charset=utf-8", "json": "application/json", "mp4": "video/mp4",
}


def media_root() -> Path:
    root = settings.media_path
    for sub in ("public/images", "public/avatars", "private/videos", "private/files", "private/originals"):
        (root / sub).mkdir(parents=True, exist_ok=True)
    return root


def resolve_path(key: str) -> Path:
    root = media_root().resolve()
    target = (root / key).resolve()
    if not str(target).startswith(str(root)):
        raise ValueError("非法路径")
    return target


def save_stream(src: BinaryIO, key: str) -> int:
    target = resolve_path(key)
    target.parent.mkdir(parents=True, exist_ok=True)
    with open(target, "wb") as out:
        shutil.copyfileobj(src, out, length=1024 * 1024)
    return target.stat().st_size


# --------------------------------------------------------------------------- MP4 解析

def _iter_boxes(f: BinaryIO, start: int, end: int) -> Iterator[tuple[str, int, int]]:
    off = start
    while off + 8 <= end:
        f.seek(off)
        hdr = f.read(16)
        if len(hdr) < 8:
            break
        size = int.from_bytes(hdr[0:4], "big")
        btype = hdr[4:8].decode("latin1")
        hsize = 8
        if size == 1:
            if len(hdr) < 16:
                break
            size = int.from_bytes(hdr[8:16], "big")
            hsize = 16
        elif size == 0:
            size = end - off
        if size < hsize or off + size > end:
            break
        yield btype, off, size
        off += size


def parse_mp4(path: Path) -> dict:
    """解析顶层 box 与 moov/mvhd：返回时长、moov/mdat 位置（试看按 mdat 前段截断时放行 moov）。"""
    size = path.stat().st_size
    boxes: list[tuple[str, int, int]] = []
    with open(path, "rb") as f:
        boxes = list(_iter_boxes(f, 0, size))
        moov = next((b for b in boxes if b[0] == "moov"), None)
        mdat = next((b for b in boxes if b[0] == "mdat"), None)
        if moov is None:
            raise ValueError("不是有效的 MP4 文件（缺少 moov）")
        mvhd = next((b for b in _iter_boxes(f, moov[1] + 8, moov[1] + moov[2]) if b[0] == "mvhd"), None)
        if mvhd is None:
            raise ValueError("MP4 缺少 mvhd（无法读取时长）")
        f.seek(mvhd[1])
        data = f.read(min(mvhd[2], 64))
        if len(data) < 32:
            raise ValueError("MP4 mvhd 不完整")
        version = data[8]
        if version == 1:
            timescale = int.from_bytes(data[28:32], "big")
            duration = int.from_bytes(data[32:40], "big")
        else:
            timescale = int.from_bytes(data[20:24], "big")
            duration = int.from_bytes(data[24:28], "big")
        if timescale <= 0:
            raise ValueError("MP4 timescale 无效")
        duration_sec = duration / timescale
    return {
        "duration_sec": max(1, int(round(duration_sec))),
        "duration_exact": duration_sec,
        "size": size,
        "moov_start": moov[1],
        "moov_end": moov[1] + moov[2],
        "mdat_start": mdat[1] if mdat else moov[1] + moov[2],
        "mdat_end": (mdat[1] + mdat[2]) if mdat else size,
        "faststart": bool(mdat and moov[1] < mdat[1]),
    }


# --------------------------------------------------------------------------- HTTP Range 下发

def _parse_range(header: str, size: int) -> tuple[int, int] | None:
    if not header.startswith("bytes="):
        return None
    spec = header[6:].split(",", 1)[0].strip()
    if "-" not in spec:
        return None
    a, _, b = spec.partition("-")
    try:
        if a == "":
            n = int(b)
            if n <= 0:
                return None
            return max(0, size - n), size - 1
        start = int(a)
        end = int(b) if b else size - 1
    except ValueError:
        return None
    if start < 0 or start >= size or end < start:
        return None
    return start, min(end, size - 1)


def _file_iter(path: Path, start: int, end: int, chunk: int = 1024 * 1024) -> Iterator[bytes]:
    with open(path, "rb") as f:
        f.seek(start)
        remaining = end - start + 1
        while remaining > 0:
            data = f.read(min(chunk, remaining))
            if not data:
                break
            remaining -= len(data)
            yield data


def range_response(
    request: Request,
    path: Path,
    *,
    content_type: str,
    filename: str | None = None,
    inline: bool = True,
    max_byte: int | None = None,
    allow_box: tuple[int, int] | None = None,
) -> Response:
    """支持 Range 的文件下发。

    max_byte: 只允许读取 [0, max_byte) 字节（试看）；allow_box: 额外放行的 (start, end) 区间（如 moov）。
    """
    size = path.stat().st_size
    if size <= 0:
        return Response(status_code=404)
    headers = {"Accept-Ranges": "bytes"}
    if filename:
        disp = "inline" if inline else "attachment"
        from urllib.parse import quote

        headers["Content-Disposition"] = f"{disp}; filename*=UTF-8''{quote(filename)}"

    def allowed(start: int) -> bool:
        if max_byte is None or max_byte >= size:
            return True
        if start < max_byte:
            return True
        if allow_box and allow_box[0] <= start < allow_box[1]:
            return True
        return False

    def clip_end(start: int, end: int) -> int:
        if max_byte is None or max_byte >= size:
            return end
        if start < max_byte:
            return min(end, max_byte - 1)
        if allow_box and allow_box[0] <= start < allow_box[1]:
            return min(end, allow_box[1] - 1)
        return end

    rng = request.headers.get("range")
    if rng is None:
        if max_byte is not None and max_byte < size:
            end = max_byte - 1
            headers["Content-Range"] = f"bytes 0-{end}/{size}"
            headers["Content-Length"] = str(end + 1)
            return StreamingResponse(_file_iter(path, 0, end), status_code=206, media_type=content_type, headers=headers)
        headers["Content-Length"] = str(size)
        return StreamingResponse(_file_iter(path, 0, size - 1), status_code=200, media_type=content_type, headers=headers)

    parsed = _parse_range(rng, size)
    if parsed is None or not allowed(parsed[0]):
        headers["Content-Range"] = f"bytes */{size}"
        return Response(status_code=416, headers=headers)
    start, end = parsed[0], clip_end(parsed[0], parsed[1])
    headers["Content-Range"] = f"bytes {start}-{end}/{size}"
    headers["Content-Length"] = str(end - start + 1)
    return StreamingResponse(_file_iter(path, start, end), status_code=206, media_type=content_type, headers=headers)