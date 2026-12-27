"""项目生态（ShortcutSSO 生态已上线项目卡片）：公开列表、点击计数、后台 CRUD 与权限。"""
from __future__ import annotations

from helpers import sso_login


def _as_admin(client, monkeypatch):
    """首个登录账号自动成为管理员；后续同一 SSO 主体复用同一管理员身份。"""
    return sso_login(client, monkeypatch, sub="admin-boot", phone="13900000001", name="管理员")


def _as_user(client, monkeypatch, sub="user-1", phone="13900000002", name="学员甲"):
    # 先确保管理员已存在，避免该账号成为首个用户被提权
    if sso_login(client, monkeypatch, sub="admin-boot", phone="13900000001", name="管理员"):
        pass
    client.post("/api/auth/logout")
    sso_login(client, monkeypatch, sub=sub, phone=phone, name=name)


def _logout(client):
    client.post("/api/auth/logout")


def _make_project(client, **kw):
    payload = {
        "name": "ShortcutSSO", "tagline": "统一账号中心", "url": "https://sso.example.com",
        "emoji": "🔐", "color": "#E7E0FF", "category": "账号与安全", "tags": "OIDC, SSO", "sort": 10,
    }
    payload.update(kw)
    return client.post("/api/admin/projects", json=payload)


def test_projects_public_list_and_visit(client, monkeypatch):
    _as_admin(client, monkeypatch)
    assert _make_project(client).status_code == 200
    assert _make_project(client, name="隐藏项目", url="https://hidden.example.com", status="hidden").status_code == 200
    assert _make_project(client, name="ShortcutLearning", url="https://learn.example.com", category="知识付费", sort=20).status_code == 200
    hidden_id = [p["id"] for p in client.get("/api/admin/projects").json()["items"] if p["name"] == "隐藏项目"][0]
    _logout(client)

    # 游客可看公开项目列表，隐藏项目不出现
    lst = client.get("/api/projects")
    assert lst.status_code == 200
    data = lst.json()
    names = [p["name"] for p in data["items"]]
    assert names == ["ShortcutSSO", "ShortcutLearning"] and data["total"] == 2
    assert data["categories"] == ["账号与安全", "知识付费"]
    first = data["items"][0]
    assert first["url"] == "https://sso.example.com" and first["tags"] == ["OIDC", "SSO"] and first["click_count"] == 0

    # 点击计数 +1；隐藏项目不可计数
    r = client.post(f"/api/projects/{first['id']}/visit")
    assert r.status_code == 200 and r.json()["click_count"] == 1
    assert client.post(f"/api/projects/{first['id']}/visit").json()["click_count"] == 2
    assert client.post(f"/api/projects/{hidden_id}/visit").status_code == 404
    assert client.post("/api/projects/99999/visit").status_code == 404
    assert client.get("/api/projects").json()["items"][0]["click_count"] == 2


def test_projects_admin_crud_and_validation(client, monkeypatch):
    # 未登录不能访问管理接口
    assert client.get("/api/admin/projects").status_code == 401
    # 普通学员 403
    _as_user(client, monkeypatch)
    assert client.get("/api/admin/projects").status_code == 403
    assert client.post("/api/admin/projects", json={"name": "x", "url": "https://x.example.com"}).status_code == 403
    _logout(client)

    _as_admin(client, monkeypatch)
    # 校验：名称必填、链接必须 http(s)
    assert _make_project(client, name="").status_code == 400
    r = _make_project(client, url="javascript:alert(1)")
    assert r.status_code == 400 and r.json()["code"] == "invalid_url"
    assert _make_project(client, url="ftp://x.example.com").status_code == 400
    assert _make_project(client, url="https://a b.example.com").status_code == 400
    assert _make_project(client, status="whatever").status_code == 400

    created = _make_project(client).json()
    pid = created["id"]
    assert created["status"] == "published" and created["click_count"] == 0

    # 修改：标签用逗号（含中文逗号）分隔、emoji 为空回落默认、链接校验仍然生效
    r = client.patch(f"/api/admin/projects/{pid}", json={
        "name": "ShortcutSSO 账号中心", "tags": "OIDC，统一登录, PKCE", "emoji": "", "color": "", "tagline": "改过的标语",
    })
    assert r.status_code == 200
    d = r.json()
    assert d["name"] == "ShortcutSSO 账号中心" and d["tags"] == ["OIDC", "统一登录", "PKCE"]
    assert d["emoji"] == "🚀" and d["color"] == "#DCEBFF" and d["tagline"] == "改过的标语"
    assert client.patch(f"/api/admin/projects/{pid}", json={"url": "not-a-url"}).status_code == 400
    assert client.patch("/api/admin/projects/99999", json={"name": "x"}).status_code == 404

    # 下线后前台不可见，重新上线后恢复
    assert client.patch(f"/api/admin/projects/{pid}", json={"status": "hidden"}).status_code == 200
    _logout(client)
    assert client.get("/api/projects").json()["total"] == 0
    _as_admin(client, monkeypatch)
    assert client.patch(f"/api/admin/projects/{pid}", json={"status": "published"}).status_code == 200
    _logout(client)
    assert client.get("/api/projects").json()["total"] == 1

    # 删除
    _as_admin(client, monkeypatch)
    assert client.delete(f"/api/admin/projects/{pid}").status_code == 200
    assert client.delete(f"/api/admin/projects/{pid}").status_code == 404
    assert client.get("/api/admin/projects").json()["items"] == []


def test_projects_pages_and_admin_overview(client, monkeypatch):
    # 前台 /projects 页面可直接打开（静态 HTML），带导航脚本
    r = client.get("/projects")
    assert r.status_code == 200 and "text/html" in r.headers["content-type"]
    assert "/assets/app.js" in r.text and "SL.projectCard" in r.text
    # 导航 app.js 含「项目」入口
    js = client.get("/assets/app.js").text
    assert "['/projects', '生态']" in js and "SL.projectCard" in js
    # 顶部导航：技能包 → Skills；去掉「我的」；头像进 /me，管理后台在 ▾ 下拉里
    assert "['/skills', 'Skills']" in js and "['/me', '我的']" not in js
    assert 'class="user-chip" href="/me"' in js and 'href="/admin">🛠 管理后台' in js and "user-logout" in js
    assert "menu.addEventListener('mouseenter', openMenu)" in js and "setTimeout" in js
    assert js.count('href="/admin"') == 1 and "u.role === 'admin' ? '<a role=\"menuitem\" href=\"/admin\">🛠 管理后台</a>'" in js

    _as_admin(client, monkeypatch)
    ov = client.get("/api/admin/overview").json()
    assert ov["projects_total"] == 0 and ov["projects_online"] == 0
    _make_project(client)
    ov = client.get("/api/admin/overview").json()
    assert ov["projects_total"] == 1 and ov["projects_online"] == 1
    # 写操作已写审计日志
    actions = [a["action"] for a in client.get("/api/admin/audit").json()["items"]]
    assert "project.create" in actions