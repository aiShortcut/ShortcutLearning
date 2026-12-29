"""P4 三终端会话控制测试：签发 / 复用终端 / 踢最早活跃 / 拒绝新登录 / 退出 / 后台强退 / 旧 Cookie 失效 / 指定 device_id。"""
from __future__ import annotations

import time
from datetime import timedelta
from urllib.parse import parse_qs, urlparse

from fastapi.testclient import TestClient
from sqlalchemy import select

from app import sso as sso_mod
from app.config import settings
from app.models import User, UserSession, utcnow
from app.security import sign_value


def _login(c: TestClient, monkeypatch, sub: str, phone: str, name: str, next_url: str = "/me", device_id: str = "", sso_role: str | None = None):
    url = f"/api/auth/login?next={next_url}"
    if device_id:
        url += f"&device_id={device_id}"
    r = c.get(url, follow_redirects=False)
    assert r.status_code == 302, r.text
    state = parse_qs(urlparse(r.headers["location"]).query)["state"][0]
    monkeypatch.setattr(sso_mod, "exchange_code", lambda code, verifier: {"access_token": "at_test"})
    info = {"sub": sub, "phone_number": phone, "name": name}
    if sso_role:
        info["sso_role"] = sso_role
    monkeypatch.setattr(sso_mod, "fetch_userinfo", lambda token: info)
    return c.get(f"/api/auth/callback?code=test-code&state={state}", follow_redirects=False)


def _rows(db):
    db.rollback()
    return list(db.scalars(select(UserSession).order_by(UserSession.id.asc())).all())


def _user_rows(db, user_id: int):
    now = utcnow()
    return [r for r in _rows(db) if r.user_id == user_id]


def _active(db, user_id: int):
    now = utcnow()
    return [r for r in _rows(db) if r.user_id == user_id and r.revoked_at is None and r.expire_at > now]


def _uid(db, sub: str) -> int:
    db.rollback()
    u = db.scalar(select(User).where(User.sso_sub == sub))
    assert u is not None
    return u.id


def test_login_creates_session_and_same_device_reuses(app, monkeypatch, db):
    # 管理员占位
    ac = TestClient(app)
    _login(ac, monkeypatch, "admin-s", "13900000101", "管理员")
    ac.post("/api/auth/logout")

    c = TestClient(app)
    r = _login(c, monkeypatch, "sess-u1", "13800000101", "会话甲")
    assert r.headers["location"] == "/me"
    assert settings.device_cookie_name in c.cookies and settings.session_cookie_name in c.cookies
    assert ":" in c.cookies.get(settings.session_cookie_name)  # 签名 Cookie 存在
    assert c.get("/api/auth/me").json()["user"]["nickname"] == "会话甲"
    uid = _uid(db, "sess-u1")
    rows = _user_rows(db, uid)
    assert len(rows) == 1 and rows[0].user_id == uid and rows[0].revoked_at is None
    did1 = rows[0].device_id
    sid_hash1 = rows[0].sid_hash
    assert len(did1) >= 16

    # 退出：撤销当前会话
    r = c.post("/api/auth/logout")
    assert r.status_code == 200
    rows = _user_rows(db, uid)
    assert rows[0].revoked_at is not None and rows[0].revoked_reason == "logout"
    assert c.get("/api/auth/me").json()["user"] is None
    r = c.get("/api/me/membership")
    assert r.status_code == 401 and r.json()["code"] == "not_authenticated"

    # 同设备重新登录：复用同一行（不占新终端名额），换新 sid，清撤销
    c2 = TestClient(app)
    c2.cookies.set(settings.device_cookie_name, did1)
    r = _login(c2, monkeypatch, "sess-u1", "13800000101", "会话甲")
    assert r.headers["location"] == "/me"
    rows = _user_rows(db, uid)
    assert len(rows) == 1 and rows[0].device_id == did1
    assert rows[0].revoked_at is None and rows[0].revoked_reason == ""
    assert rows[0].sid_hash != sid_hash1
    assert c2.get("/api/auth/me").json()["user"]["nickname"] == "会话甲"


def test_fourth_terminal_kicks_oldest(app, monkeypatch, db):
    ac = TestClient(app)
    _login(ac, monkeypatch, "admin-s", "13900000101", "管理员")
    ac.post("/api/auth/logout")

    clients = [TestClient(app) for _ in range(4)]
    for i, c in enumerate(clients[:3]):
        r = _login(c, monkeypatch, "sess-u2", "13800000102", "终端乙")
        assert r.headers["location"] == "/me", r.headers
        time.sleep(0.01)
    uid = _uid(db, "sess-u2")
    assert len(_active(db, uid)) == 3
    for c in clients[:3]:
        assert c.get("/api/me/membership").status_code == 200

    # 第 4 个终端：踢掉最早活跃的那个并提示
    r = _login(clients[3], monkeypatch, "sess-u2", "13800000102", "终端乙")
    assert r.headers["location"] == "/me"
    active = _active(db, uid)
    assert len(active) == 3
    rows = _user_rows(db, uid)
    kicked = [x for x in rows if x.revoked_at is not None]
    assert len(kicked) == 1 and kicked[0].revoked_reason == "kicked_limit"
    # 最早活跃的 c1 被踢 → 401 session_kicked；其余 3 个正常
    r = clients[0].get("/api/me/membership")
    assert r.status_code == 401 and r.json()["code"] == "session_kicked"
    assert "其他设备" in r.json()["message"]
    for c in clients[1:]:
        assert c.get("/api/me/membership").status_code == 200
    assert clients[0].get("/api/auth/me").json()["user"] is None


def test_same_device_relogin_does_not_consume_extra_slot(app, monkeypatch, db):
    ac = TestClient(app)
    _login(ac, monkeypatch, "admin-s", "13900000101", "管理员")
    ac.post("/api/auth/logout")

    c1 = TestClient(app)
    _login(c1, monkeypatch, "sess-u3", "13800000103", "终端丙")
    c1.post("/api/auth/logout")
    _login(c1, monkeypatch, "sess-u3", "13800000103", "终端丙")  # 同设备重登
    uid = _uid(db, "sess-u3")
    assert len(_active(db, uid)) == 1

    c2, c3 = TestClient(app), TestClient(app)
    _login(c2, monkeypatch, "sess-u3", "13800000103", "终端丙")
    _login(c3, monkeypatch, "sess-u3", "13800000103", "终端丙")
    assert len(_active(db, uid)) == 3
    assert not any(r.revoked_at is not None for r in _user_rows(db, uid))
    assert all(c.get("/api/me/membership").status_code == 200 for c in (c1, c2, c3))


def test_relogin_revoked_device_still_respects_limit(app, monkeypatch, db):
    """已退出的旧设备重新登录等同新终端，不能绕过 3 终端上限。"""
    ac = TestClient(app)
    _login(ac, monkeypatch, "admin-s", "13900000101", "管理员")
    ac.post("/api/auth/logout")

    c1, c2, c3, c4 = (TestClient(app) for _ in range(4))
    _login(c1, monkeypatch, "sess-u6", "13800000106", "终端己")
    uid = _uid(db, "sess-u6")
    did1 = _user_rows(db, uid)[0].device_id
    c1.post("/api/auth/logout")
    time.sleep(0.01)
    _login(c2, monkeypatch, "sess-u6", "13800000106", "终端己")
    _login(c3, monkeypatch, "sess-u6", "13800000106", "终端己")
    _login(c4, monkeypatch, "sess-u6", "13800000106", "终端己")
    assert len(_active(db, uid)) == 3  # c2/c3/c4 占满 3 个名额

    # c1 这台已退出的旧设备重新登录：应踢掉最早活跃终端，而不是让活跃数变 4
    re = TestClient(app)
    re.cookies.set(settings.device_cookie_name, did1)
    r = _login(re, monkeypatch, "sess-u6", "13800000106", "终端己")
    assert r.headers["location"] == "/me"
    active = _active(db, uid)
    assert len(active) == 3
    assert re.get("/api/me/membership").status_code == 200
    assert c2.get("/api/me/membership").json()["code"] == "session_kicked"


def test_reject_new_policy_blocks_fourth_login(app, monkeypatch, db):
    ac = TestClient(app)
    _login(ac, monkeypatch, "admin-s", "13900000101", "管理员")
    ac.post("/api/auth/logout")

    clients = [TestClient(app) for _ in range(4)]
    for c in clients[:3]:
        assert _login(c, monkeypatch, "sess-u4", "13800000104", "终端丁").headers["location"] == "/me"
    uid = _uid(db, "sess-u4")
    assert len(_active(db, uid)) == 3

    monkeypatch.setattr(settings, "session_limit_policy", "reject_new")
    r = _login(clients[3], monkeypatch, "sess-u4", "13800000104", "终端丁")
    assert r.status_code == 302
    assert "err=session_limit_exceeded" in r.headers["location"]
    assert len(_active(db, uid)) == 3
    assert clients[3].get("/api/auth/me").json()["user"] is None
    assert all(c.get("/api/me/membership").status_code == 200 for c in clients[:3])

    # 受限时同设备重登仍然允许（复用已有名额）
    did = _active(db, uid)[0].device_id
    c_same = TestClient(app)
    c_same.cookies.set(settings.device_cookie_name, did)
    r = _login(c_same, monkeypatch, "sess-u4", "13800000104", "终端丁")
    assert r.headers["location"] == "/me"
    assert len(_active(db, uid)) == 3


def test_admin_list_and_kick_sessions(app, monkeypatch, db):
    ac = TestClient(app)
    _login(ac, monkeypatch, "admin-s", "13900000101", "管理员", sso_role="admin")

    c1, c2 = TestClient(app), TestClient(app)
    _login(c1, monkeypatch, "sess-u5", "13800000105", "终端戊")
    _login(c2, monkeypatch, "sess-u5", "13800000105", "终端戊")
    uid = _uid(db, "sess-u5")
    # 普通用户无权访问
    assert c1.get("/api/admin/sessions").status_code == 403

    lst = ac.get(f"/api/admin/sessions?user_id={uid}").json()
    assert lst["total"] == 2
    for it in lst["items"]:
        assert it["user"]["id"] == uid and it["device_label"] and it["expire_at"] and it["last_active_at"]
    # 单条强退
    target_id = lst["items"][0]["id"]
    r = ac.post(f"/api/admin/sessions/{target_id}/kick")
    assert r.status_code == 200 and r.json()["session"]["revoked_reason"] == "kicked_admin"
    codes = {c1.get("/api/me/membership").status_code, c2.get("/api/me/membership").status_code}
    assert codes == {200, 401}
    kicked = c1 if c1.get("/api/me/membership").status_code == 401 else c2
    assert kicked.get("/api/me/membership").json()["code"] == "session_kicked"
    # 按用户全部强退
    alive = c2 if kicked is c1 else c1
    assert alive.get("/api/me/membership").status_code == 200
    r = ac.post("/api/admin/sessions/kick-user", json={"user_id": uid})
    assert r.status_code == 200 and r.json()["revoked"] == 1
    assert alive.get("/api/me/membership").status_code == 401
    assert ac.get(f"/api/admin/sessions?user_id={uid}").json()["total"] == 0
    # 用户详情带在线终端字段
    ac_c1 = TestClient(app)
    _login(ac_c1, monkeypatch, "sess-u5", "13800000105", "终端戊")
    detail = ac.get(f"/api/admin/users/{uid}").json()
    assert len(detail["sessions"]) == 1 and detail["sessions"][0]["user_id"] == uid


def test_legacy_cookie_and_expired_session_rejected(app, monkeypatch, db):
    ac = TestClient(app)
    _login(ac, monkeypatch, "admin-s", "13900000101", "管理员")
    ac.post("/api/auth/logout")
    c = TestClient(app)
    _login(c, monkeypatch, "sess-u6", "13800000106", "终端己")
    uid = _uid(db, "sess-u6")

    # 旧两段式 Cookie（uid:exp.sig）→ 失效
    legacy = TestClient(app)
    legacy.cookies.set(settings.session_cookie_name, sign_value(f"{uid}:{int(time.time()) + 3600}"))
    r = legacy.get("/api/me/membership")
    assert r.status_code == 401 and r.json()["code"] == "session_expired"

    # 未登录
    anon = TestClient(app)
    r = anon.get("/api/me/membership")
    assert r.status_code == 401 and r.json()["code"] == "not_authenticated"

    # 服务端会话过期
    db.rollback()
    rows = _active(db, uid)
    rows[0].expire_at = utcnow() - timedelta(seconds=1)
    db.commit()
    r = c.get("/api/me/membership")
    assert r.status_code == 401 and r.json()["code"] == "session_expired"


def test_custom_device_id_for_non_web_clients(app, monkeypatch, db):
    ac = TestClient(app)
    _login(ac, monkeypatch, "admin-s", "13900000101", "管理员")
    ac.post("/api/auth/logout")
    c = TestClient(app)
    r = _login(c, monkeypatch, "sess-u7", "13800000107", "小程序端", device_id="mini-program-001")
    assert r.headers["location"] == "/me"
    uid = _uid(db, "sess-u7")
    rows = _active(db, uid)
    assert len(rows) == 1 and rows[0].device_id == "mini-program-001"
    # 同一 device_id 重登仍复用
    c2 = TestClient(app)
    _login(c2, monkeypatch, "sess-u7", "13800000107", "小程序端", device_id="mini-program-001")
    rows = _active(db, uid)
    assert len(rows) == 1 and rows[0].device_id == "mini-program-001"