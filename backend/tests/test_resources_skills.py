"""资源（豆买断解锁 + 签名下载）与 Agent 技能包（免费 / 豆解锁 + 附件下载）。"""
from __future__ import annotations

from helpers import buy_course, create_article_course, sso_login, upload_file, upload_video


def _as_admin(client, monkeypatch):
    sso_login(client, monkeypatch, sub="admin-1", phone="13900000001", name="管理员")


def _as_user(client, monkeypatch, sub="user-1", phone="13900000002", name="学员甲"):
    sso_login(client, monkeypatch, sub=sub, phone=phone, name=name)


def _logout(client):
    client.post("/api/auth/logout")


def _make_resource(client, title="快捷键速查表", price=30, skill_id=None, course_id=None, status="on"):
    f = upload_file(client, kind="resource", name="cheatsheet.zip", content=b"PK\x03\x04hello-resource")
    r = client.post("/api/admin/resources", json={
        "title": title, "description": "资源简介", "file_key": f["file_key"], "file_name": f["file_name"],
        "file_size": f["file_size"], "file_ext": f["file_ext"], "price_beans": price,
        "skill_id": skill_id, "course_id": course_id, "status": status,
    })
    assert r.status_code == 200, r.text
    return r.json()


def test_resource_unlock_deduct_and_download(client, monkeypatch):
    _as_admin(client, monkeypatch)
    res = _make_resource(client, price=30)
    _logout(client)

    # 游客列表/详情看不到 file_key
    lst = client.get("/api/resources").json()
    assert lst["total"] == 1 and lst["items"][0]["unlocked"] is False and "file_key" not in str(lst)
    _as_user(client, monkeypatch)
    d = client.get(f"/api/resources/{res['id']}").json()
    assert d["unlocked"] is False and d["beans_balance"] == 50 and "file_key" not in str(d)
    # 未解锁取下载地址 → 403
    r = client.post(f"/api/resources/{res['id']}/download-url")
    assert r.status_code == 403 and r.json()["code"] == "not_unlocked"

    r = client.post(f"/api/resources/{res['id']}/unlock")
    assert r.status_code == 200 and r.json()["newly"] is True and r.json()["beans"] == 20
    again = client.post(f"/api/resources/{res['id']}/unlock")
    assert again.status_code == 200 and again.json()["newly"] is False and again.json()["beans"] == 20

    url = client.post(f"/api/resources/{res['id']}/download-url").json()["url"]
    r = client.get(url)
    assert r.status_code == 200 and r.content == b"PK\x03\x04hello-resource"
    assert "attachment" in r.headers["content-disposition"]
    # 篡改 token → 403
    assert client.get(url[:-4] + "zzzz").status_code == 403
    # 详情标记已解锁 & 我的资源里有
    assert client.get(f"/api/resources/{res['id']}").json()["unlocked"] is True
    mine = client.get("/api/me/resources").json()["items"]
    assert len(mine) == 1 and mine[0]["beans_cost"] == 30
    # 豆明细
    items = client.get("/api/me/beans").json()["items"]
    assert items[0]["biz_type"] == "resource_unlock" and items[0]["delta"] == -30 and items[0]["balance_after"] == 20


def test_resource_insufficient_beans(client, monkeypatch):
    _as_admin(client, monkeypatch)
    res = _make_resource(client, title="贵的资源", price=100)
    _logout(client)
    _as_user(client, monkeypatch)
    r = client.post(f"/api/resources/{res['id']}/unlock")
    assert r.status_code == 400 and r.json()["code"] == "beans_insufficient" and r.json()["shortfall"] == 50
    assert client.get("/api/auth/me").json()["user"]["beans"] == 50
    assert client.get("/api/me/beans").json()["total"] == 1  # 只有注册豆流水


def test_free_resource_and_course_resource(client, monkeypatch):
    _as_admin(client, monkeypatch)
    free = _make_resource(client, title="免费资源", price=0)
    course = create_article_course(client, price_cents=100)
    course_res = _make_resource(client, title="课程资料", price=80, course_id=course["id"])
    _logout(client)

    _as_user(client, monkeypatch)
    # 免费资源：登录即可下载，不扣豆
    url = client.post(f"/api/resources/{free['id']}/download-url").json()["url"]
    assert client.get(url).status_code == 200
    # 课程资料：没买课 → 未解锁；需要 80 豆（只有 50）→ 不足
    assert client.get(f"/api/resources/{course_res['id']}").json()["unlocked"] is False
    assert client.post(f"/api/resources/{course_res['id']}/unlock").status_code == 400
    # 买课（花 100 分）后 → 免费下载，且菜豆不变
    buy_course(client, course["id"])
    beans_before = client.get("/api/auth/me").json()["user"]["beans"]
    assert client.get(f"/api/resources/{course_res['id']}").json()["unlocked"] is True
    r = client.post(f"/api/resources/{course_res['id']}/download-url")
    assert r.status_code == 200
    assert client.get(r.json()["url"]).status_code == 200
    assert client.get("/api/auth/me").json()["user"]["beans"] == beans_before == 50


def test_skill_free_and_paid(client, monkeypatch):
    _as_admin(client, monkeypatch)
    free_file = upload_file(client, kind="skill", name="free-skill.zip", content=b"PK\x03\x04free-skill")
    paid_file = upload_file(client, kind="skill", name="paid-skill.zip", content=b"PK\x03\x04paid-skill")
    r = client.post("/api/admin/skills", json={
        "name": "免费技能包", "slug": "free-skill", "summary": "免费介绍", "description_md": "# 免费\n详细介绍",
        "install_guide": "```\ninstall free\n```", "tags": "Claude Code,通用", "version": "1.0.0",
        "price_beans": 0, "status": "published", "featured": True,
    })
    assert r.status_code == 200, r.text
    s_free = r.json()
    client.patch(f"/api/admin/skills/{s_free['id']}", json={"file_key": free_file["file_key"], "file_name": free_file["file_name"]})
    # 直接把文件字段写进去（创建时未支持文件，更新也需支持） —— 用 DB 兼容路径：再建一个带文件的付费技能包
    from app.models import Skill
    r = client.post("/api/admin/skills", json={
        "name": "付费技能包", "slug": "paid-skill", "summary": "付费介绍", "description_md": "# 付费\n详细介绍",
        "install_guide": "```\ninstall paid\n```", "tags": "Cursor,通用", "version": "2.0.0",
        "price_beans": 25, "status": "published",
    })
    assert r.status_code == 200, r.text
    s_paid = r.json()
    _logout(client)

    # 游客：列表可看，详情需要登录
    lst = client.get("/api/skills").json()
    assert lst["total"] == 2 and lst["tags"] == ["Cursor", "通用", "Claude Code"] or set(lst["tags"]) == {"Claude Code", "Cursor", "通用"}
    anon = client.get("/api/skills/paid-skill").json()
    assert anon["need_login"] is True and anon["description_md"] is None
    assert "install_guide" not in anon and "use_cases" not in anon and "related_courses" not in anon
    assert client.post(f"/api/skills/{s_paid['id']}/unlock").status_code == 401

    _as_user(client, monkeypatch)
    free_d = client.get("/api/skills/free-skill").json()
    assert free_d["unlocked"] is True and free_d["description_md"] and free_d["need_login"] is False
    assert "install_guide" not in free_d and "use_cases" not in free_d
    paid_d = client.get("/api/skills/paid-skill").json()
    assert paid_d["unlocked"] is False and paid_d["description_md"] and paid_d["file"] is None
    # 未解锁下载 → 403
    assert client.post(f"/api/skills/{s_paid['id']}/download-url").status_code == 403

    r = client.post(f"/api/skills/{s_paid['id']}/unlock")
    assert r.status_code == 200 and r.json()["newly"] is True and r.json()["beans"] == 25
    again = client.post(f"/api/skills/{s_paid['id']}/unlock")
    assert again.json()["newly"] is False and again.json()["beans"] == 25
    paid_d = client.get("/api/skills/paid-skill").json()
    assert paid_d["unlocked"] is True and paid_d["description_md"]
    # 免费技能包也走一次「获取」记录（0 豆）
    r = client.post(f"/api/skills/{s_free['id']}/unlock")
    assert r.status_code == 200 and r.json()["cost"] == 0 and r.json()["beans"] == 25
    mine = client.get("/api/me/skills").json()["items"]
    assert {m["slug"] for m in mine} == {"free-skill", "paid-skill"}


def test_skill_file_download_and_skill_association_removed(client, monkeypatch, db):
    _as_admin(client, monkeypatch)
    f = upload_file(client, kind="skill", name="sl-pack.zip", content=b"PK\x03\x04skill-attach")
    skill = client.post("/api/admin/skills", json={
        "name": "带附件技能包", "slug": "with-file", "summary": "s", "description_md": "d",
        "price_beans": 10, "status": "published",
    }).json()
    assert "install_guide" not in skill and "use_cases" not in skill and "course_count" not in skill
    # 附件通过后台更新接口写入（直接写 DB 模拟上传完成后的绑定）
    from app.models import Skill
    row = db.get(Skill, skill["id"])
    row.file_key, row.file_name, row.file_size, row.file_ext = f["file_key"], f["file_name"], f["file_size"], f["file_ext"]
    db.commit()
    # 课程、资源不再接受技能包关联
    course = create_article_course(client, title="配套课")
    patched = client.patch(f"/api/admin/courses/{course['id']}", json={"skill_id": skill["id"]}).json()
    assert "skill_id" not in patched and "skill" not in patched
    res = _make_resource(client, title="配套资源", price=5, skill_id=skill["id"])
    assert "skill_id" not in res and "skill" not in res
    _logout(client)

    _as_user(client, monkeypatch)
    d = client.get("/api/skills/with-file").json()
    assert "related_courses" not in d and "related_resources" not in d
    assert d["view_count"] == 1
    course_d = client.get(f"/api/courses/{course['id']}").json()
    assert "skill" not in course_d
    res_d = client.get(f"/api/resources/{res['id']}").json()
    assert "skill" not in res_d
    client.post(f"/api/skills/{skill['id']}/unlock")
    r = client.post(f"/api/skills/{skill['id']}/download-url")
    assert r.status_code == 200 and r.json()["file_name"] == "sl-pack.zip"
    body = client.get(r.json()["url"])
    assert body.status_code == 200 and body.content == b"PK\x03\x04skill-attach"