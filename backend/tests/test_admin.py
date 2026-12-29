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
    assert s["ui_template"] == "classic"
    r = client.put("/api/admin/settings", json={"site_name": "快捷键学堂", "site_tagline": "每天一个快捷键",
                                                "trial_seconds_default": 240, "order_expire_hours": 24,
                                                "ui_template": "timedao"})
    assert r.status_code == 200 and r.json()["site_name"] == "快捷键学堂" and r.json()["trial_seconds_default"] == 240
    assert r.json()["ui_template"] == "timedao"
    site = client.get("/api/site").json()
    assert site["name"] == "快捷键学堂" and site["ui_template"] == "timedao"
    me = client.get("/api/auth/me").json()
    assert me["site"]["ui_template"] == "timedao"
    assert client.put("/api/admin/settings", json={"ui_template": "unknown-theme"}).status_code == 400
    # 新建课程用新的默认试看秒数
    c = client.post("/api/admin/courses", json={"title": "新课", "type": "article"}).json()
    assert c["trial_seconds"] == 240
    assert client.put("/api/admin/settings", json={"site_name": ""}).status_code == 400
    assert client.put("/api/admin/settings", json={"trial_seconds_default": -1}).status_code == 400

    # 自定义导航：默认全部展示；可隐藏部分项目，并在 /api/site 与 /api/auth/me 下发
    nav = {x["key"]: x for x in s["nav_items"]}
    assert len(nav) == 9 and all(x["visible"] for x in nav.values())
    rn = client.put("/api/admin/settings", json={"nav_items": [
        {"key": "camps", "visible": False}, {"key": "blog", "visible": False},
    ]})
    assert rn.status_code == 200
    nav2 = {x["key"]: x["visible"] for x in rn.json()["nav_items"]}
    assert nav2["camps"] is False and nav2["blog"] is False and nav2["home"] is True and nav2["courses"] is True
    site_nav = {x["key"]: x["visible"] for x in client.get("/api/site").json()["nav"]}
    assert site_nav["camps"] is False and site_nav["skills"] is True
    me_nav = {x["key"]: x["visible"] for x in client.get("/api/auth/me").json()["site"]["nav"]}
    assert me_nav["blog"] is False
    # 只改基础设置不会覆盖导航配置
    client.put("/api/admin/settings", json={"site_tagline": "新标语"})
    assert {x["key"]: x["visible"] for x in client.get("/api/site").json()["nav"]}["camps"] is False
    assert client.put("/api/admin/settings", json={"nav_items": [{"key": "unknown", "visible": True}]}).status_code == 400
    assert client.put("/api/admin/settings", json={"nav_items": "bad"}).status_code == 400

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


def test_sso_admin_role_sync(client, monkeypatch):
    """长效机制：SSO 系统管理员（sso_role=admin）即使不是首登用户，也自动成为本站管理员。"""
    _admin(client, monkeypatch)  # 首登用户 admin-1（不带 sso_role）→ 首登即管理员
    assert client.get("/api/auth/me").json()["user"]["role"] == "admin"
    client.post("/api/auth/logout")

    # 普通用户（sso_role=user）→ 只是普通用户
    sso_login(client, monkeypatch, sub="user-1", phone="13900000002", name="学员", sso_role="user")
    assert client.get("/api/auth/me").json()["user"]["role"] == "user"
    assert client.get("/api/admin/overview").status_code == 403
    client.post("/api/auth/logout")

    # SSO 系统管理员（非首登用户）登录 → 自动升为本站管理员，可进后台
    sso_login(client, monkeypatch, sub="sso-admin-1", phone="13900000005", name="SSO系统管理员", sso_role="admin")
    assert client.get("/api/auth/me").json()["user"]["role"] == "admin"
    assert client.get("/api/admin/overview").status_code == 200
    client.post("/api/auth/logout")

    # 开发者（sso_role=developer）不授予管理员
    sso_login(client, monkeypatch, sub="dev-1", phone="13900000004", name="开发者", sso_role="developer")
    assert client.get("/api/auth/me").json()["user"]["role"] == "user"
    assert client.get("/api/admin/overview").status_code == 403
    client.post("/api/auth/logout")

    # 审计里有 user.role_sync
    sso_login(client, monkeypatch, sub="sso-admin-1", phone="13900000005", name="SSO系统管理员", sso_role="admin")
    acts = [a["action"] for a in client.get("/api/admin/audit").json()["items"]]
    assert "user.role_sync" in acts


def test_sso_role_downgrade_and_last_admin_guard(client, monkeypatch):
    """以 SSO 为准同步：不再是 SSO 管理员 → 降回普通用户；但会保留最后一名本站管理员。"""
    sso_login(client, monkeypatch, sub="admin-1", phone="13900000001", name="SSO管理员", sso_role="admin")
    client.post("/api/auth/logout")
    # 只有这一名管理员时，不要降级（防止站点无管理员）
    sso_login(client, monkeypatch, sub="admin-1", phone="13900000001", name="SSO管理员", sso_role="developer")
    assert client.get("/api/auth/me").json()["user"]["role"] == "admin"
    client.post("/api/auth/logout")
    # 加入第二名 SSO 管理员后，被撤掉管理员的人再登录 → 降回普通用户
    sso_login(client, monkeypatch, sub="admin-2", phone="13900000003", name="SSO管理员2", sso_role="admin")
    client.post("/api/auth/logout")
    sso_login(client, monkeypatch, sub="admin-1", phone="13900000001", name="SSO管理员", sso_role="user")
    assert client.get("/api/auth/me").json()["user"]["role"] == "user"
    assert client.get("/api/admin/overview").status_code == 403


def test_admin_change_user_role(client, monkeypatch):
    """后台可手动设/取消管理员，带自降与非法角色校验。"""
    _admin(client, monkeypatch)
    admin_id = client.get("/api/auth/me").json()["user"]["id"]
    client.post("/api/auth/logout")
    _user(client, monkeypatch)
    uid = client.get("/api/auth/me").json()["user"]["id"]
    client.post("/api/auth/logout")
    _admin(client, monkeypatch)

    # 设为管理员
    r = client.patch(f"/api/admin/users/{uid}/role", json={"role": "admin"})
    assert r.status_code == 200 and r.json()["role"] == "admin"
    assert next(u for u in client.get("/api/admin/users").json()["items"] if u["id"] == uid)["role"] == "admin"
    # 非法角色
    assert client.patch(f"/api/admin/users/{uid}/role", json={"role": "root"}).status_code == 400
    # 不能取消自己的管理员
    r = client.patch(f"/api/admin/users/{admin_id}/role", json={"role": "user"})
    assert r.status_code == 400 and r.json()["code"] == "cannot_demote_self"
    # 取消他人管理员
    r = client.patch(f"/api/admin/users/{uid}/role", json={"role": "user"})
    assert r.status_code == 200 and r.json()["role"] == "user"
    acts = [a["action"] for a in client.get("/api/admin/audit").json()["items"]]
    assert "user.role" in acts