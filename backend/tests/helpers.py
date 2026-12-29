"""测试辅助：模拟 ShortcutSSO OIDC 登录、造最小 MP4、常用建数据。"""
from __future__ import annotations

import struct
from urllib.parse import parse_qs, urlparse

from app import sso as sso_mod


def _box(btype: bytes, payload: bytes) -> bytes:
    return struct.pack(">I", 8 + len(payload)) + btype + payload


def make_mp4(duration_sec: int = 100, timescale: int = 1000, mdat_size: int = 50000, faststart: bool = True) -> bytes:
    """最小可解析 MP4：ftyp + moov(mvhd) + mdat，仅用于时长解析与 Range 试看测试。"""
    ftyp = _box(b"ftyp", b"isom" + struct.pack(">I", 512) + b"isomiso2mp41")
    duration = duration_sec * timescale
    mvhd_payload = (
        struct.pack(">I", 0)  # version + flags
        + struct.pack(">I", 0)  # creation
        + struct.pack(">I", 0)  # modification
        + struct.pack(">I", timescale)
        + struct.pack(">I", duration)
        + struct.pack(">I", 0x00010000)  # rate
        + struct.pack(">H", 0x0100)  # volume
        + b"\x00" * 10  # reserved
        + b"\x00" * 36  # matrix
        + b"\x00" * 24  # pre_defined
        + struct.pack(">I", 2)  # next_track_ID
    )
    moov = _box(b"moov", _box(b"mvhd", mvhd_payload))
    mdat = _box(b"mdat", b"\x11" * mdat_size)
    if faststart:
        return ftyp + moov + mdat
    return ftyp + mdat + moov


def sso_login(client, monkeypatch, sub: str = "sso-user-1", phone: str = "13800000001", name: str = "测试学员",
              picture: str | None = None, sso_role: str | None = None):
    """走完整 /api/auth/login → /api/auth/callback，只把 SSO 换令牌与 userinfo 打桩。

    sso_role=None 表示 userinfo 不带 sso_role 声明（兼容旧行为）；"admin"/"developer"/"user" 用于验证角色同步。
    """
    resp = client.get("/api/auth/login?next=/me", follow_redirects=False)
    assert resp.status_code == 302, resp.text
    loc = resp.headers["location"]
    assert loc.startswith("http://127.0.0.1:8000/oauth/authorize") or "/oauth/authorize" in loc
    state = parse_qs(urlparse(loc).query)["state"][0]
    monkeypatch.setattr(sso_mod, "exchange_code", lambda code, verifier: {"access_token": "at_test"})
    info = {"sub": sub, "phone_number": phone, "name": name}
    if picture is not None:
        info["picture"] = picture
    if sso_role is not None:
        info["sso_role"] = sso_role
    monkeypatch.setattr(sso_mod, "fetch_userinfo", lambda token: info)
    r = client.get(f"/api/auth/callback?code=test-code&state={state}", follow_redirects=False)
    assert r.status_code == 302, r.text
    assert r.headers["location"] == "/me"
    return r


def upload_image(client) -> str:
    png = (
        b"\x89PNG\r\n\x1a\n\x00\x00\x00\rIHDR\x00\x00\x00\x01\x00\x00\x00\x01\x08\x06\x00\x00\x00\x1f\x15\xc4\x89"
        b"\x00\x00\x00\rIDATx\x9cc\xf8\xcf\xc0\xf0\x1f\x00\x05\x00\x01\xff\x89\x99=\x1d\x00\x00\x00\x00IEND\xaeB`\x82"
    )
    r = client.post("/api/admin/uploads?kind=image", files={"file": ("cover.png", png, "image/png")})
    assert r.status_code == 200, r.text
    return r.json()["url"]


def upload_file(client, kind: str = "resource", name: str = "pack.zip", content: bytes = b"PK\x03\x04testdata") -> dict:
    r = client.post(f"/api/admin/uploads?kind={kind}", files={"file": (name, content, "application/octet-stream")})
    assert r.status_code == 200, r.text
    return r.json()


def upload_video(client, duration_sec: int = 100, faststart: bool = True) -> dict:
    data = make_mp4(duration_sec=duration_sec, faststart=faststart)
    r = client.post("/api/admin/uploads?kind=video", files={"file": ("demo.mp4", data, "video/mp4")})
    assert r.status_code == 200, r.text
    return r.json()


def create_video_course(client, title: str = "VS Code 快捷键速成", price_cents: int = 990, trial_seconds: int = 30,
                        duration_sec: int = 100, chapter_count: int = 2, skill_id: int | None = None, status: str = "on") -> dict:
    course = client.post("/api/admin/courses", json={
        "title": title, "type": "video", "price_cents": price_cents, "trial_seconds": trial_seconds,
        "trial_chapters": 0, "intro": "视频课程简介", "status": status, "skill_id": skill_id, "valid_days": 0,
    }).json()
    for i in range(chapter_count):
        v = upload_video(client, duration_sec=duration_sec)
        r = client.post(f"/api/admin/courses/{course['id']}/chapters", json={
            "title": f"第 {i + 1} 章", "video_key": v["video_key"], "is_trial": False, "sort": i,
        })
        assert r.status_code == 200, r.text
    return course


def create_article_course(client, title: str = "Vim 图文课", price_cents: int = 500, trial_chapters: int = 1,
                          chapter_count: int = 3, status: str = "on") -> dict:
    course = client.post("/api/admin/courses", json={
        "title": title, "type": "article", "price_cents": price_cents, "trial_chapters": trial_chapters,
        "trial_seconds": 0, "intro": "图文课程简介", "status": status,
    }).json()
    for i in range(chapter_count):
        r = client.post(f"/api/admin/courses/{course['id']}/chapters", json={
            "title": f"第 {i + 1} 节", "content_md": f"# 第 {i + 1} 节正文\n\n这是 **第 {i + 1} 节** 的内容。", "sort": i,
        })
        assert r.status_code == 200, r.text
    return course


def buy_course(client, course_id: int) -> dict:
    r = client.post("/api/orders", json={"course_id": course_id})
    assert r.status_code == 200, r.text
    order = r.json()
    if order["status"] == 0:
        r = client.post(f"/api/pay/mock/{order['order_no']}")
        assert r.status_code == 200, r.text
        order["status"] = r.json()["status"]
    return order