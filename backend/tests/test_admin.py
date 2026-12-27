"""管理端：权限、课程/章节 CRUD、上传校验、设置、学员、审计、概览。"""
from __future__ import annotations

from helpers import create_article_course, create_video_course, sso_login, upload_file, upload_video


def _admin(client, monkeypatch):
    sso_login(client, monkeypatch, sub="admin-1", phone="13900000001", name="管理员")


def _user(client, monkeypatch):
    sso_login(client, monkeypatch, sub="user-1", phone="13900000002", name="学员")


def test_admin_requires_admin_role(client, monkeypatch):
    _admin(client, monkeypatch)
    client.post("/api/auth/logout")
    _user(client, monkeypatch)
    for method, path in [("get", "/api/admin/overview"), ("get", "/api/admin/courses"), ("post", "/api/admin/courses"),
                         ("get", "/api/admin/skills"), ("get", "/api/admin/beans/ledger"), ("get", "/api/admin/users")]:
        r = getattr(client, method)(path, json={}) if method == "post" else getattr(client, method)(path)
        assert r.status_code == 403, (method, path, r.status_code)
    assert client.get("/api/admin/overview").json()["code"] == "forbidden"


def test_course_chapter_lifecycle(client, monkeypatch):
    _admin(client, monkeypatch)
    # 创建（缺标题 / 错类型）
    assert client.post("/api/admin/courses", json={"title": " "}).status_code == 400
    assert client.post("/api/admin/courses", json={"title": "x", "type": "audio"}).status_code == 400

    c = create_video_course(client, title="课A", trial_seconds=45)
    # 类型不可改
    r = client.patch(f"/api/admin/courses/{c['id']}", json={"type": "article"})
    assert r.status_code == 400 and r.json()["code"] == "type_immutable"
    # 改价 / 试看 / 下架
    r = client.patch(f"/api/admin/courses/{c['id']}", json={"price_cents": 1990, "trial_seconds": 60, "status": "off"})
    assert r.status_code == 200 and r.json()["price_cents"] == 1990 and r.json()["status"] == "off"
    # 下架后公开列表不可见
    assert client.get("/api/courses").json()["total"] == 0
    client.patch(f"/api/admin/courses/{c['id']}", json={"status": "on"})
    assert client.get("/api/courses").json()["total"] == 1

    # 章节：视频章节必须带已上传的 video_key
    r = client.post(f"/api/admin/courses/{c['id']}/chapters", json={"title": "无视频"})
    assert r.status_code == 400 and r.json()["code"] == "video_required"
    r = client.post(f"/api/admin/courses/{c['id']}/chapters", json={"title": "假视频", "video_key": "private/videos/nope.mp4"})
    assert r.status_code == 400
    worst = client.post("/api/admin/uploads?kind=video", files={"file": ("x.mp4", b"not-an-mp4", "video/mp4")})
    assert worst.status_code == 400 and worst.json()["code"] == "invalid_video"

    chapters = client.get(f"/api/admin/courses/{c['id']}/chapters").json()["items"]
    assert [ch["title"] for ch in chapters] == ["第 1 章", "第 2 章"]
    ids = [ch["id"] for ch in chapters]
    # 重排
    r = client.post(f"/api/admin/courses/{c['id']}/chapters/reorder", json={"ids": list(reversed(ids))})
    assert r.status_code == 200
    after = client.get(f"/api/admin/courses/{c['id']}/chapters").json()["items"]
    assert [ch["id"] for ch in after] == list(reversed(ids))
    # 改标题、软删
    r = client.patch(f"/api/admin/chapters/{ids[0]}", json={"title": "改名了", "is_trial": True})
    assert r.status_code == 200 and r.json()["title"] == "改名了" and r.json()["is_trial"] is True
    assert client.delete(f"/api/admin/chapters/{ids[0]}").status_code == 200
    after = client.get(f"/api/admin/courses/{c['id']}/chapters").json()["items"]
    assert ids[0] not in [ch["id"] for ch in after]


def test_uploads_reject_bad_types(client, monkeypatch):
    _admin(client, monkeypatch)
    r = client.post("/api/admin/uploads?kind=image", files={"file": ("x.svg", b"<svg/>", "image/svg+xml")})
    assert r.status_code == 400
    r = client.post("/api/admin/uploads?kind=resource", files={"file": ("x.exe", b"MZ", "application/octet-stream")})
    assert r.status_code == 400
    ok = upload_file(client, kind="resource", name="ok.pdf", content=b"%PDF-1.4 test")
    assert ok["file_ext"] == "pdf" and ok["file_size"] == 13 and ok["file_key"].startswith("private/files/")


def test_skill_admin_validation(client, monkeypatch):
    _admin(client, monkeypatch)
    assert client.post("/api/admin/skills", json={"name": "x", "slug": "Bad Slug!"}).status_code == 400
    r = client.post("/api/admin/skills", json={"name": "技能A", "slug": "skill-a", "price_beans": -5, "status": "published"})
    assert r.status_code == 200 and r.json()["price_beans"] == 0
    dup = client.post("/api/admin/skills", json={"name": "技能B", "slug": "skill-a"})
    assert dup.status_code == 409 and dup.json()["code"] == "slug_taken"
    d = client.delete(f"/api/admin/skills/{r.json()['id']}")
    assert d.status_code == 200
    assert client.get("/api/skills").json()["total"] == 0
    # 已下架技能包公开详情 404
    assert client.get("/api/skills/skill-a").status_code == 404


def test_settings_and_overview(client, monkeypatch):
    _admin(client, monkeypatch)
    s = client.get("/api/admin/settings").json()
    assert s["register_bonus_beans"] == 50 and s["trial_seconds_default"] == 180 and s["pay_mock"] is True
    r = client.put("/api/admin/settings", json={"site_name": "快捷键学堂", "site_tagline": "每天一个快捷键",
                                                "trial_seconds_default": 240, "order_expire_hours": 24})
    assert r.status_code == 200 and r.json()["site_name"] == "快捷键学堂" and r.json()["trial_seconds_default"] == 240
    assert client.get("/api/site").json()["name"] == "快捷键学堂"
    # 新建课程用新的默认试看秒数
    c = client.post("/api/admin/courses", json={"title": "新课", "type": "article"}).json()
    assert c["trial_seconds"] == 240
    assert client.put("/api/admin/settings", json={"site_name": ""}).status_code == 400
    assert client.put("/api/admin/settings", json={"trial_seconds_default": -1}).status_code == 400

    create_video_course(client, title="视频课", price_cents=100)
    art = create_article_course(client, title="图文课", price_cents=0)
    client.post("/api/orders", json={"course_id": art["id"]})
    client.post("/api/checkin")
    ov = client.get("/api/admin/overview").json()
    assert ov["courses_total"] == 3 and ov["courses_on"] == 2  # 「新课」默认草稿状态
    assert ov["today_orders"] == 1 and ov["today_revenue_cents"] == 0
    assert ov["today_checkins"] >= 1 and ov["paid_orders"] == 1
    assert len(ov["revenue_7d"]) == 7
    assert ov["users_total"] == 1


def test_users_admin_and_disable(client, monkeypatch):
    _admin(client, monkeypatch)
    admin_id = client.get("/api/auth/me").json()["user"]["id"]
    client.post("/api/auth/logout")
    _user(client, monkeypatch)
    uid = client.get("/api/auth/me").json()["user"]["id"]
    client.post("/api/auth/logout")
    _admin(client, monkeypatch)

    users = client.get("/api/admin/users?q=学员").json()
    assert users["total"] == 1 and users["items"][0]["id"] == uid and users["items"][0]["beans"] == 50
    detail = client.get(f"/api/admin/users/{uid}").json()
    assert detail["user"]["id"] == uid and detail["ledger"][0]["biz_type"] == "register"
    # 不能禁用自己
    assert client.patch(f"/api/admin/users/{admin_id}/status", json={"status": "disabled"}).status_code == 400
    # 禁用他人 → 对方的 Cookie 立即失效
    assert client.patch(f"/api/admin/users/{uid}/status", json={"status": "disabled"}).status_code == 200
    # 审计
    acts = [a["action"] for a in client.get("/api/admin/audit").json()["items"]]
    assert "user.status" in acts
    client.post("/api/auth/logout")
    sso_login(client, monkeypatch, sub="user-1", phone="13900000002", name="学员")
    assert client.get("/api/auth/me").json()["user"] is None  # 被禁用：会话无效
    assert client.get("/api/learn/courses/1").status_code == 401