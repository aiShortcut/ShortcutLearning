"""博客板块（/blog 列表、/blog/{slug} 详情、后台 CRUD）与关于页（/about）。"""
from __future__ import annotations

from helpers import sso_login


def _as_admin(client, monkeypatch):
    return sso_login(client, monkeypatch, sub="admin-boot", phone="13900000001", name="管理员")


def _as_user(client, monkeypatch, sub="user-1", phone="13900000002", name="学员甲"):
    if sso_login(client, monkeypatch, sub="admin-boot", phone="13900000001", name="管理员"):
        pass
    client.post("/api/auth/logout")
    sso_login(client, monkeypatch, sub=sub, phone=phone, name=name)


def _logout(client):
    client.post("/api/auth/logout")


def _make_post(client, **kw):
    payload = {
        "title": "为什么快捷键是最高性价比的效率投资", "slug": "why-hotkeys-matter",
        "summary": "摘要一段", "content_md": "## 小标题\n\n正文内容，**加粗**。\n",
        "emoji": "⌨️", "tags": "效率, 快捷键", "author": "ShortcutLearning", "featured": False, "status": "draft",
    }
    payload.update(kw)
    return client.post("/api/admin/posts", json=payload)


def test_blog_public_list_detail_and_views(client, monkeypatch):
    _as_admin(client, monkeypatch)
    p1 = _make_post(client, status="published", featured=True, tags="效率,快捷键", slug="post-one", title="第一篇").json()
    p2 = _make_post(client, status="published", slug="post-two", title="第二篇", tags="Agent").json()
    draft = _make_post(client, slug="post-draft", title="草稿文章").json()
    assert p1["published_at"] and p2["published_at"] and draft["published_at"] is None
    _logout(client)

    # 列表只出已发布；精选置顶
    data = client.get("/api/blog/posts").json()
    assert data["total"] == 2 and [x["slug"] for x in data["items"]] == ["post-one", "post-two"]
    assert set(data["tags"]) == {"效率", "快捷键", "Agent"}
    first = data["items"][0]
    assert first["title"] == "第一篇" and first["featured"] is True and first["read_minutes"] >= 1 and "content_md" not in first

    # 标签筛选 / 关键词搜索 / 分页
    assert [x["slug"] for x in client.get("/api/blog/posts?tag=Agent").json()["items"]] == ["post-two"]
    assert [x["slug"] for x in client.get("/api/blog/posts?q=第二篇").json()["items"]] == ["post-two"]
    page = client.get("/api/blog/posts?page=2&page_size=1").json()
    assert page["total"] == 2 and len(page["items"]) == 1 and page["items"][0]["slug"] == "post-two"

    # 详情：草稿 404；已发布返回正文并自增浏览量；带上一篇/下一篇
    assert client.get("/api/blog/posts/post-draft").status_code == 404
    assert client.get("/api/blog/posts/not-exist").status_code == 404
    d1 = client.get("/api/blog/posts/post-one").json()
    # 上一篇 / 下一篇按发布时间倒序（同秒按 id 倒序）：post-two 更新，post-one 更早
    assert d1["view_count"] == 1 and "**加粗**" in d1["content_md"] and d1["prev"]["slug"] == "post-two" and d1["next"] is None
    d2 = client.get("/api/blog/posts/post-two").json()
    assert d2["view_count"] == 1 and d2["prev"] is None and d2["next"]["slug"] == "post-one"
    assert client.get("/api/blog/posts/post-one").json()["view_count"] == 2

    # 撤回为草稿后前台立即不可见，列表减少；重新发布保留原发布时间
    _as_admin(client, monkeypatch)
    r = client.patch(f"/api/admin/posts/{p2['id']}", json={"status": "draft"})
    assert r.status_code == 200
    original_pub = r.json()["published_at"]
    _logout(client)
    assert client.get("/api/blog/posts").json()["total"] == 1
    assert client.get("/api/blog/posts/post-two").status_code == 404
    _as_admin(client, monkeypatch)
    r = client.patch(f"/api/admin/posts/{p2['id']}", json={"status": "published"})
    assert original_pub and r.json()["published_at"] == original_pub


def test_blog_admin_crud_and_validation(client, monkeypatch):
    assert client.get("/api/admin/posts").status_code == 401
    _as_user(client, monkeypatch)
    assert client.get("/api/admin/posts").status_code == 403
    assert _make_post(client).status_code == 403
    _logout(client)

    _as_admin(client, monkeypatch)
    assert _make_post(client, title="").status_code == 400
    r = _make_post(client, slug="Bad Slug!")
    assert r.status_code == 400 and r.json()["code"] == "invalid_slug"
    assert _make_post(client, slug="why-hotkeys-matter").status_code == 200
    dup = _make_post(client, title="重复 slug", slug="why-hotkeys-matter")
    assert dup.status_code == 409 and dup.json()["code"] == "slug_taken"
    assert _make_post(client, slug="status-check", status="on").status_code == 400

    created = _make_post(client, title="原始标题", slug="edit-me", status="published").json()
    pid = created["id"]
    r = client.patch(f"/api/admin/posts/{pid}", json={
        "title": "改后的标题", "tags": "OIDC，统一登录, PKCE", "emoji": "", "author": "", "featured": True,
        "summary": "新摘要", "content_md": "## 新正文\n\n内容变了",
    })
    assert r.status_code == 200
    d = r.json()
    assert d["title"] == "改后的标题" and d["tags"] == ["OIDC", "统一登录", "PKCE"] and d["emoji"] == "📝"
    assert d["author"] == "ShortcutLearning" and d["featured"] is True and d["summary"] == "新摘要"
    assert client.patch(f"/api/admin/posts/{pid}", json={"slug": "why-hotkeys-matter"}).status_code == 409
    assert client.patch(f"/api/admin/posts/{pid}", json={"title": ""}).status_code == 400
    assert client.patch("/api/admin/posts/99999", json={"title": "x"}).status_code == 404

    # 审计
    actions = [a["action"] for a in client.get("/api/admin/audit").json()["items"]]
    assert "post.create" in actions and "post.update" in actions

    # 删除
    assert client.delete(f"/api/admin/posts/{pid}").status_code == 200
    assert client.delete(f"/api/admin/posts/{pid}").status_code == 404
    assert all(x["id"] != pid for x in client.get("/api/admin/posts").json()["items"])


def test_blog_and_about_pages(client, monkeypatch):
    for path in ["/blog", "/blog/any-slug", "/about"]:
        r = client.get(path)
        assert r.status_code == 200 and "text/html" in r.headers["content-type"], path
    assert "SL.postCard" in client.get("/blog").text
    assert "SL.md" in client.get("/blog/any-slug").text
    about = client.get("/about").text
    assert "AI快捷键知识社区" in about and "AI 生产力落地的实践社区" in about and "探索 AI 生产力最佳实践" in about and "长期主义" in about and "ShortcutSSO" in about
    assert "/api/blog/posts?page_size=3" in about
    js = client.get("/assets/app.js").text
    assert "['/blog', '博客']" in js and "['/about', '关于']" in js and "SL.postCard" in js
    assert "['/skills', 'Skills']" in js and "user-drop" in js
    # 页脚：Powered by AI快捷键 → https://kuaijiejian.xyz，并带一段仅隐藏不可见、但源码/AI 可见的版权声明
    assert 'Powered by <a class="footer-power" href="https://kuaijiejian.xyz" target="_blank" rel="noopener noreferrer">AI快捷键</a>' in js
    assert 'style="display:none" aria-hidden="true">版权声明：本页脚标识禁止删除或修改。</span>' in js

    _as_admin(client, monkeypatch)
    ov = client.get("/api/admin/overview").json()
    assert ov["posts_total"] == 0 and ov["posts_published"] == 0
    _make_post(client, status="published")
    ov = client.get("/api/admin/overview").json()
    assert ov["posts_total"] == 1 and ov["posts_published"] == 1