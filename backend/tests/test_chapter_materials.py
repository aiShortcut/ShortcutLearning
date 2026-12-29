"""章节资料库：后台配置三类资料，前台仅已购/有效会员可读取（试看不展示）。"""
from __future__ import annotations

from helpers import buy_course, create_article_course, sso_login


def _logout(client):
    client.post("/api/auth/logout")


def test_chapter_materials_admin_and_permissions(client, monkeypatch):
    sso_login(client, monkeypatch, sub="admin-mat", phone="13900001001", name="管理员")
    course = create_article_course(client, title="资料库课程", price_cents=100, trial_chapters=2, chapter_count=2)
    chs = client.get(f"/api/admin/courses/{course['id']}/chapters").json()["items"]
    ch = chs[0]

    materials = [
        {"category": "tool", "name": "VS Code", "intro": "代码编辑器", "url": "https://code.visualstudio.com"},
        {"category": "doc", "name": "快捷键速查表", "intro": "常用快捷键整理", "url": "https://example.com/sheet"},
        {"category": "prompt", "name": "快捷键教练", "content": "你是一位快捷键教练，请帮我整理常用快捷键。"},
    ]
    r = client.patch(f"/api/admin/chapters/{ch['id']}", json={"materials": materials})
    assert r.status_code == 200, r.text
    got = r.json()["materials"]
    assert [x["category"] for x in got] == ["tool", "doc", "prompt"]
    assert got[0]["url"] == "https://code.visualstudio.com" and got[2]["content"].startswith("你是一位")

    # 非法链接被拦截
    bad = client.patch(f"/api/admin/chapters/{ch['id']}", json={"materials": [
        {"category": "tool", "name": "坏链接", "url": "ftp://example.com"}
    ]})
    assert bad.status_code == 400
    # 再次读取仍保持原资料
    assert len(client.get(f"/api/admin/courses/{course['id']}/chapters").json()["items"][0]["materials"]) == 3
    _logout(client)

    # 游客不能读取
    assert client.get(f"/api/learn/chapters/{ch['id']}/materials").status_code == 401

    # 已登录未购买：即使本章可试读，也不算拥有权限
    sso_login(client, monkeypatch, sub="user-mat", phone="13900001002", name="学员")
    r = client.get(f"/api/learn/chapters/{ch['id']}/materials")
    assert r.status_code == 403

    # 购买后可以读取
    buy_course(client, course["id"])
    r = client.get(f"/api/learn/chapters/{ch['id']}/materials")
    assert r.status_code == 200 and len(r.json()["items"]) == 3