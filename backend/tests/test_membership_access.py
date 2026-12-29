"""P2 课程级会员免费 + 资源会员免豆下载鉴权测试。"""
from __future__ import annotations

from datetime import timedelta

from sqlalchemy import select

from app import members
from app.models import LevelEntitlement, MemberEntitlement, MemberLevel, User, UserMembership, utcnow
from helpers import (
    buy_course,
    create_article_course,
    create_video_course,
    sso_login,
    upload_file,
)


def _login(client, monkeypatch, sub="user-1", phone="13800000002", name="学员"):
    sso_login(client, monkeypatch, sub=sub, phone=phone, name=name)


def _logout(client):
    client.post("/api/auth/logout")


def _grant(db, sub: str, rank: int = 1, expired: bool = False):
    u = db.scalar(select(User).where(User.sso_sub == sub))
    assert u is not None
    level = db.scalar(select(MemberLevel).where(MemberLevel.rank == rank))
    now = utcnow()
    if level.period_type == "lifetime" and not expired:
        start, expire = now, None
    elif expired:
        start, expire = now - timedelta(days=400), now - timedelta(days=1)
    else:
        start, expire = now - timedelta(days=1), now + timedelta(days=30)
    m = UserMembership(
        user_id=u.id, level_id=level.id, level_name=level.name, rank=level.rank,
        period_type=level.period_type, start_at=start, expire_at=expire, source="online",
    )
    db.add(m)
    db.commit()
    return u


def _make_resource(client, title="资源包", price=30):
    f = upload_file(client, kind="resource", name="pack.zip", content=b"PK\x03\x04member-resource")
    r = client.post("/api/admin/resources", json={
        "title": title, "description": "d", "file_key": f["file_key"], "file_name": f["file_name"],
        "file_size": f["file_size"], "file_ext": f["file_ext"], "price_beans": price, "status": "on",
    })
    assert r.status_code == 200, r.text
    return r.json()


def test_member_free_video_requires_vip(client, monkeypatch, db):
    members.ensure_seeded(db)
    _login(client, monkeypatch, "admin-1", "13900000001", "管理员")
    course = create_video_course(client, title="会员免费视频课", price_cents=990, trial_seconds=0)
    r = client.patch(f"/api/admin/courses/{course['id']}", json={"member_free": True, "member_free_level": 1})
    assert r.status_code == 200 and r.json()["member_free"] is True and r.json()["member_free_level"] == 1
    chs = client.get(f"/api/admin/courses/{course['id']}/chapters").json()["items"]
    cid = chs[0]["id"]
    _logout(client)

    # 普通用户：列表/详情有会员免费标记，play 被 member_required 拦截
    _login(client, monkeypatch, "normal-1", "13800000001", "普通用户")
    detail = client.get(f"/api/courses/{course['id']}").json()
    assert detail["member_free"] is True and detail["member_free_level"] == 1 and detail["access_via"] is None
    assert detail["purchased"] is False
    lst = client.get("/api/courses").json()["items"]
    assert lst[0]["member_free"] is True and lst[0]["access_via"] is None
    r = client.get(f"/api/learn/chapters/{cid}/play")
    assert r.status_code == 403 and r.json()["code"] == "member_required"
    assert r.json()["min_level"] == 1
    lc = client.get(f"/api/learn/courses/{course['id']}").json()
    assert lc["access"]["member_ok"] is False and lc["access"]["purchased"] is False
    assert all(c["mode"] == "locked" for c in lc["chapters"])
    # 未购买单课：购买入口仍存在（member_required 是新增错误码）
    _logout(client)

    # VIP：直接全量观看（无需下单）
    _login(client, monkeypatch, "vip-1", "13800000003", "VIP")
    _grant(db, "vip-1", rank=1)
    r = client.get(f"/api/learn/chapters/{cid}/play")
    assert r.status_code == 200 and r.json()["mode"] == "full"
    lc = client.get(f"/api/learn/courses/{course['id']}").json()
    assert lc["access"]["purchased"] is True and lc["access"]["via"] == "member" and lc["access"]["member_ok"] is True
    assert all(c["mode"] == "full" for c in lc["chapters"])
    d = client.get(f"/api/courses/{course['id']}").json()
    assert d["purchased"] is True and d["access_via"] == "member"
    # 已购/会员免费后下单接口提示已拥有
    assert client.post("/api/orders", json={"course_id": course["id"]}).status_code == 409
    _logout(client)

    # 会员过期：失去权限
    _login(client, monkeypatch, "exp-1", "13800000004", "过期会员")
    _grant(db, "exp-1", rank=1, expired=True)
    r = client.get(f"/api/learn/chapters/{cid}/play")
    assert r.status_code == 403 and r.json()["code"] == "member_required"
    _logout(client)

    # 全局权益开关关闭 → 会员也拦截
    ent = db.get(MemberEntitlement, "member_free_course")
    ent.enabled = False
    db.commit()
    _login(client, monkeypatch, "vip-1", "13800000003", "VIP")
    r = client.get(f"/api/learn/chapters/{cid}/play")
    assert r.status_code == 403 and r.json()["code"] == "member_required"
    ent = db.get(MemberEntitlement, "member_free_course")
    ent.enabled = True
    db.commit()


def test_member_free_level_threshold_and_article(client, monkeypatch, db):
    members.ensure_seeded(db)
    _login(client, monkeypatch, "admin-1", "13900000001", "管理员")
    course = create_article_course(client, title="共创者专属图文", price_cents=500, trial_chapters=0, chapter_count=2)
    r = client.patch(f"/api/admin/courses/{course['id']}", json={"member_free": True, "member_free_level": 2})
    assert r.status_code == 200
    chapters = client.get(f"/api/learn/courses/{course['id']}").json() if False else None
    _logout(client)

    # VIP（rank=1）不满足 level=2
    _login(client, monkeypatch, "vip-2", "13800000005", "VIP")
    _grant(db, "vip-2", rank=1)
    _logout(client)
    _login(client, monkeypatch, "vip-2", "13800000005", "VIP")
    lc = client.get(f"/api/learn/courses/{course['id']}").json()
    ch_id = lc["chapters"][0]["id"]
    # 0 试看章节被拦，且提示升级共创者
    r = client.get(f"/api/learn/chapters/{ch_id}/content")
    assert r.status_code == 403 and r.json()["code"] == "member_required" and r.json()["min_level"] == 2
    _logout(client)

    # 共创者（rank=2）可读
    _login(client, monkeypatch, "co-1", "13800000006", "共创者")
    _grant(db, "co-1", rank=2)
    r = client.get(f"/api/learn/chapters/{ch_id}/content")
    assert r.status_code == 200 and r.json()["content_md"]
    lc = client.get(f"/api/learn/courses/{course['id']}").json()
    assert all(c["mode"] == "full" for c in lc["chapters"])
    _logout(client)

    # 非会员免费课程：VIP 仍需买单课（locked，而非 member_required）
    _login(client, monkeypatch, "admin-1", "13900000001", "管理员")
    plain = create_video_course(client, title="普通付费课", price_cents=990, trial_seconds=0)
    p_ch = client.get(f"/api/admin/courses/{plain['id']}/chapters").json()["items"][0]["id"]
    _logout(client)
    _login(client, monkeypatch, "vip-2", "13800000005", "VIP")
    r = client.get(f"/api/learn/chapters/{p_ch}/play")
    assert r.status_code == 403 and r.json()["code"] == "locked"
    _logout(client)


def test_already_purchased_order_beats_member_free(client, monkeypatch, db):
    members.ensure_seeded(db)
    _login(client, monkeypatch, "admin-1", "13900000001", "管理员")
    course = create_video_course(client, title="会员免费但也可单买", price_cents=100, trial_seconds=0)
    client.patch(f"/api/admin/courses/{course['id']}", json={"member_free": True, "member_free_level": 2})
    ch_id = client.get(f"/api/admin/courses/{course['id']}/chapters").json()["items"][0]["id"]
    _logout(client)

    _login(client, monkeypatch, "buyer-1", "13800000007", "购买者")
    buy_course(client, course["id"])
    # 关闭会员权益开关，单课已付仍然放行（优先级：已付单课 > 会员免费）
    ent = db.get(MemberEntitlement, "member_free_course")
    ent.enabled = False
    db.commit()
    r = client.get(f"/api/learn/chapters/{ch_id}/play")
    assert r.status_code == 200 and r.json()["mode"] == "full"
    d = client.get(f"/api/courses/{course['id']}").json()
    assert d["access_via"] == "order"
    _logout(client)

    # 下架后：已购单课可见，会员免费不可见
    _login(client, monkeypatch, "admin-1", "13900000001", "管理员")
    off_course = create_video_course(client, title="下架会员课", price_cents=500, trial_seconds=0)
    client.patch(f"/api/admin/courses/{off_course['id']}", json={"member_free": True, "member_free_level": 1, "status": "off"})
    _logout(client)
    _login(client, monkeypatch, "vip-3", "13800000008", "VIP3")
    _grant(db, "vip-3", rank=1)
    assert client.get(f"/api/courses/{off_course['id']}").status_code == 404
    assert client.get(f"/api/learn/courses/{off_course['id']}").status_code == 404


def test_member_free_download_resource(client, monkeypatch, db):
    members.ensure_seeded(db)
    _login(client, monkeypatch, "admin-1", "13900000001", "管理员")
    res = _make_resource(client, title="会员免豆资源", price=30)
    _logout(client)

    # VIP：免豆解锁、0 豆记录、豆余额不变、可下载
    _login(client, monkeypatch, "vip-r", "13800000009", "VIP资源")
    _grant(db, "vip-r", rank=1)
    detail = client.get(f"/api/resources/{res['id']}").json()
    assert detail["unlocked"] is True and detail["member_free_download"] is True
    r = client.post(f"/api/resources/{res['id']}/unlock")
    assert r.status_code == 200 and r.json()["newly"] is True and r.json()["cost"] == 0 and r.json()["member_free"] is True
    assert r.json()["beans"] == 50
    mine = client.get("/api/me/resources").json()["items"]
    assert len(mine) == 1 and mine[0]["beans_cost"] == 0
    url = client.post(f"/api/resources/{res['id']}/download-url").json()["url"]
    assert client.get(url).status_code == 200
    assert client.get("/api/me/beans").json()["total"] == 1  # 只有注册豆，无扣豆流水
    _logout(client)

    # 普通用户：仍扣 30 豆
    res2 = None
    _login(client, monkeypatch, "admin-1", "13900000001", "管理员")
    res2 = _make_resource(client, title="普通资源", price=30)
    _logout(client)
    _login(client, monkeypatch, "normal-r", "13800000010", "普通")
    r = client.post(f"/api/resources/{res2['id']}/unlock")
    assert r.status_code == 200 and r.json()["cost"] == 30 and r.json()["beans"] == 20 and r.json()["member_free"] is False
    _logout(client)

    # 会员过期后：免费下载直接取地址会自动写 0 豆记录；已写入的记录到期后仍可下载
    _login(client, monkeypatch, "vip-r", "13800000009", "VIP资源")
    rows = db.scalars(select(UserMembership).where(UserMembership.user_id == mine_user_id(db, "vip-r"))).all()
    for m in rows:
        m.revoked_at = utcnow()
    db.commit()
    client.get("/api/me/overview")  # 刷新请求确认会话仍有效
    # 已解锁记录保留：仍可下载
    d = client.get(f"/api/resources/{res['id']}").json()
    assert d["unlocked"] is True and d["member_free_download"] is False
    assert client.post(f"/api/resources/{res['id']}/download-url").status_code == 200


def mine_user_id(db, sub):
    u = db.scalar(select(User).where(User.sso_sub == sub))
    return u.id if u else None