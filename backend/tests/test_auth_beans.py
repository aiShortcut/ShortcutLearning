"""认证（SSO OIDC 桩）+ 注册送豆 + 签到 + 账本对账。"""
from __future__ import annotations

from urllib.parse import parse_qs, urlparse

from helpers import sso_login

from app import beans as beans_mod
from app.models import BeanLedger, User


def test_first_login_creates_admin_and_grants_register_bonus(client, monkeypatch, db):
    sso_login(client, monkeypatch, sub="sub-1", phone="13800000001", name="管理员甲")
    me = client.get("/api/auth/me").json()
    assert me["user"]["role"] == "admin"
    assert me["user"]["beans"] == 50
    assert me["checkin"]["checked_in_today"] is False
    u = db.query(User).filter_by(sso_sub="sub-1").one()
    ledgers = db.query(BeanLedger).filter_by(user_id=u.id).all()
    assert len(ledgers) == 1 and ledgers[0].biz_type == "register" and ledgers[0].delta == 50
    assert beans_mod.reconciliate(db) == []


def test_second_login_is_regular_user_and_does_not_double_grant(client, monkeypatch, db):
    sso_login(client, monkeypatch, sub="sub-1", phone="13800000001", name="甲")
    client.post("/api/auth/logout")
    sso_login(client, monkeypatch, sub="sub-2", phone="13800000002", name="乙")
    assert client.get("/api/auth/me").json()["user"]["role"] == "user"
    # 再次登录同一账号：不重复发注册豆
    client.post("/api/auth/logout")
    sso_login(client, monkeypatch, sub="sub-1", phone="13800000001", name="甲")
    assert client.get("/api/auth/me").json()["user"]["beans"] == 50
    assert db.query(BeanLedger).filter_by(biz_type="register").count() == 2


def test_sso_login_and_register_entries_redirect_directly(client):
    for mode, path in (("login", "/api/auth/sso-login?next=/courses"), ("register", "/api/auth/sso-register?next=/")):
        r = client.get(path, follow_redirects=False)
        assert r.status_code == 302
        loc = r.headers["location"]
        assert loc.startswith(f"http://127.0.0.1:8000/{mode}?next=")
        nxt = parse_qs(urlparse(loc).query)["next"][0]
        assert nxt.startswith("/oauth/authorize?")
        q = parse_qs(urlparse(nxt).query)
        assert q["response_type"] == ["code"] and q["client_id"] == ["test-client-id"]
        assert q["state"][0] and q["code_challenge"][0]
        assert r.cookies.get("sl_oauth")


def test_login_requires_state_match(client, monkeypatch):
    r = client.get("/api/auth/login?next=/courses", follow_redirects=False)
    assert r.status_code == 302
    bad = client.get("/api/auth/callback?code=x&state=wrong", follow_redirects=False)
    assert bad.status_code == 302 and bad.headers["location"] == "/login?err=state_mismatch"
    # 开放重定向防护
    r = client.get("/api/auth/login?next=//evil.com", follow_redirects=False)
    state = __import__("urllib.parse").parse.parse_qs(__import__("urllib.parse").parse.urlparse(r.headers["location"]).query)["state"][0]
    from app import sso as sso_mod
    monkeypatch.setattr(sso_mod, "exchange_code", lambda c, v: {"access_token": "t"})
    monkeypatch.setattr(sso_mod, "fetch_userinfo", lambda t: {"sub": "sub-x", "name": "X"})
    cb = client.get(f"/api/auth/callback?code=c&state={state}", follow_redirects=False)
    assert cb.status_code == 302 and cb.headers["location"] == "/"


def test_checkin_once_per_day_and_streak(client, monkeypatch, db):
    sso_login(client, monkeypatch, sub="sub-1", phone="13800000001", name="甲")
    r = client.post("/api/checkin")
    assert r.status_code == 200 and r.json()["gained"] == 5 and r.json()["balance"] == 55 and r.json()["streak"] == 1
    again = client.post("/api/checkin")
    assert again.status_code == 200 and again.json()["already"] is True and again.json()["gained"] == 0
    assert again.json()["balance"] == 55
    st = client.get("/api/me/checkin").json()
    assert st["checked_in_today"] is True and st["streak"] == 1
    led = client.get("/api/me/beans").json()
    assert led["balance"] == 55 and [x["biz_type"] for x in led["items"]] == ["checkin", "register"]
    assert beans_mod.reconciliate(db) == []


def test_streak_reward_steps(client, monkeypatch, db, app):
    sso_login(client, monkeypatch, sub="sub-1", phone="13800000001", name="甲")
    # 打开连签奖励并把阶梯写入配置（1:5,3:10,7:20）
    r = client.put("/api/admin/beans/settings", json={"checkin_streak_enabled": True})
    assert r.status_code == 200 and r.json()["checkin_streak_enabled"] is True
    from datetime import timedelta

    from app.config import settings
    from app.security import today_cn

    # 手动补 2 天前与昨天的签到流水，使今天成为连续第 3 天
    today = today_cn()
    u = db.query(User).filter_by(sso_sub="sub-1").one()
    old_steps = settings.checkin_streak_steps
    try:
        settings.checkin_streak_steps = "1:5,3:10,7:20"
        for delta_days in (2, 1):
            day = (today - timedelta(days=delta_days)).isoformat()
            beans_mod.apply_beans(db, u.id, 5, "checkin", day, "补签")
        db.commit()
        res = client.post("/api/checkin").json()
        assert res["gained"] == 10 and res["streak"] == 3
    finally:
        settings.checkin_streak_steps = old_steps


def test_admin_adjust_and_reconcile(client, monkeypatch, db):
    sso_login(client, monkeypatch, sub="sub-1", phone="13800000001", name="甲")
    client.post("/api/auth/logout")
    sso_login(client, monkeypatch, sub="sub-2", phone="13800000002", name="乙")
    uid = client.get("/api/auth/me").json()["user"]["id"]
    client.post("/api/auth/logout")
    sso_login(client, monkeypatch, sub="sub-1", phone="13800000001", name="甲")

    r = client.post("/api/admin/beans/adjust", json={"user_id": uid, "delta": 100, "remark": "活动补发"})
    assert r.status_code == 200 and r.json()["balance"] == 150
    r = client.post("/api/admin/beans/adjust", json={"user_id": uid, "delta": -9999, "remark": "超扣"})
    assert r.status_code == 400 and r.json()["code"] == "beans_insufficient"
    r = client.post("/api/admin/beans/adjust", json={"user_id": uid, "delta": 5, "remark": ""})
    assert r.status_code == 400 and r.json()["code"] == "remark_required"
    assert client.get("/api/admin/beans/reconcile").json()["ok"] is True
    ledger = client.get(f"/api/admin/beans/ledger?user_id={uid}").json()
    assert ledger["total"] == 2 and ledger["items"][0]["biz_type"] == "admin_adjust"
    assert client.get("/api/admin/overview").json()["beans_issued"] == 200  # 两个用户各 50 注册豆 + 调账 100

def test_sso_avatar_relative_path_normalized_and_proxied(client, monkeypatch, db):
    """SSO 上传头像返回相对路径：拼成 SSO 绝对地址入库，并经 /api/media/avatar 同源代理 + 本地缓存。"""
    from app.routers import media as media_router

    sso_login(client, monkeypatch, sub="sub-av-1", phone="13800000011", name="头像甲",
              picture="/assets/uploads/avatars/av1.png")
    me = client.get("/api/auth/me").json()["user"]
    assert me["avatar"] == "http://127.0.0.1:8000/assets/uploads/avatars/av1.png"
    assert me["avatar_ver"]

    calls = []

    def fake_download(url):
        calls.append(url)
        return b"<svg xmlns='http://www.w3.org/2000/svg'/>", "svg"

    monkeypatch.setattr(media_router, "_download_avatar", fake_download)
    r1 = client.get(f"/api/media/avatar/{me['id']}")
    assert r1.status_code == 200
    assert r1.headers["content-type"].startswith("image/svg+xml")
    assert r1.content.startswith(b"<svg")
    # 第二次走本地缓存，不再回源
    r2 = client.get(f"/api/media/avatar/{me['id']}")
    assert r2.status_code == 200 and calls == [me["avatar"]]
    # 换头像：回调重新同步，avatar 与版本号一起变化
    client.post("/api/auth/logout")
    sso_login(client, monkeypatch, sub="sub-av-1", phone="13800000011", name="头像甲",
              picture="https://api.dicebear.com/11.x/bottts/svg?seed=x")
    me2 = client.get("/api/auth/me").json()["user"]
    assert me2["avatar"] == "https://api.dicebear.com/11.x/bottts/svg?seed=x"
    assert me2["avatar_ver"] != me["avatar_ver"]


def test_avatar_404_when_user_has_no_avatar(client, monkeypatch, db):
    sso_login(client, monkeypatch, sub="sub-av-2", phone="13800000012", name="无头像")
    uid = client.get("/api/auth/me").json()["user"]["id"]
    assert client.get(f"/api/media/avatar/{uid}").status_code == 404
    assert client.get("/api/media/avatar/999999").status_code == 404
    # 非 http(s) 非法值不写入
    client.post("/api/auth/logout")
    sso_login(client, monkeypatch, sub="sub-av-2", phone="13800000012", name="无头像", picture="javascript:alert(1)")
    assert client.get("/api/auth/me").json()["user"]["avatar"] == ""