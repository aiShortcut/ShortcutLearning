"""P5 页面与前端依赖字段冒烟测试。"""
from __future__ import annotations

from app import members
from helpers import create_video_course, sso_login


def test_member_pages_served(client):
    r = client.get("/vip")
    assert r.status_code == 200 and "会员中心" in r.text and "/assets/app.js?v=" in r.text
    r = client.get("/me/membership")
    assert r.status_code == 200 and "我的会员" in r.text
    # 公共脚本包含会员导航与 401 会话失效跳转逻辑
    js = client.get("/assets/app.js").text
    assert "['/vip', '会员']" in js or '["/vip", "会员"]' in js
    assert "not_authenticated" in js and "/login?err=" in js and "我的会员" in js
    # 新前台模板样式表可访问，且脚本只在前台加载模板样式
    theme = client.get("/assets/theme-timedao.css")
    assert theme.status_code == 200 and 'html[data-theme="timedao"]' in theme.text and "--bw:1.5px" in theme.text
    assert "theme-timedao.css" in js and "SL.applyTemplate" in js


def test_admin_settings_and_learn_member_fields(client, monkeypatch, db):
    members.ensure_seeded(db)
    sso_login(client, monkeypatch, sub="admin-p5", phone="13900000099", name="管理员")
    s = client.get("/api/admin/settings").json()
    assert s["max_user_sessions"] == 3 and s["session_limit_policy"] in ("kick_oldest", "reject_new")

    course = create_video_course(client, title="页面字段课程", price_cents=500, trial_seconds=0)
    r = client.patch(f"/api/admin/courses/{course['id']}", json={"member_free": True, "member_free_level": 2})
    assert r.status_code == 200
    lc = client.get(f"/api/learn/courses/{course['id']}").json()
    assert lc["course"]["member_free"] is True and lc["course"]["member_free_level"] == 2
    assert lc["course"]["member_free_level_name"]