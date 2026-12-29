from __future__ import annotations

from datetime import timedelta

from app.models import CampEnrollment, User, UserMembership
from app.security import utcnow

from helpers import sso_login


def _iso(dt):
    return dt.isoformat() + "Z"


def _payload(slug="camp-1", **kw):
    now = utcnow()
    base = {
        "title": "AI 提效行动营", "slug": slug, "summary": "21 天陪跑", "description_md": "# 欢迎\n\n一起行动",
        "enroll_start_at": _iso(now - timedelta(days=1)), "enroll_end_at": _iso(now + timedelta(days=1)),
        "start_at": _iso(now + timedelta(days=2)), "end_at": _iso(now + timedelta(days=10)),
        "capacity": 2, "price_cents": 0, "member_free": False, "member_free_level": 1,
        "status": "published", "featured": True, "sort": 1,
    }
    base.update(kw)
    return base


def _as_admin(client, monkeypatch):
    sso_login(client, monkeypatch, sub="admin-camp", phone="13911110001", name="营长", sso_role="admin")


def _as_user(client, monkeypatch, n=1):
    sso_login(client, monkeypatch, sub=f"stu-{n}", phone=f"1381111000{n}", name=f"学员{n}")


def _logout(client):
    client.post("/api/auth/logout")


def test_camp_crud_and_validation(client, monkeypatch):
    _as_admin(client, monkeypatch)
    r = client.post("/api/admin/camps", json=_payload("bad", start_at=_iso(utcnow() + timedelta(days=5)), end_at=_iso(utcnow() + timedelta(days=4))))
    assert r.status_code == 400
    bad_slug = client.post("/api/admin/camps", json=_payload("Bad Slug"))
    assert bad_slug.status_code == 400

    camp = client.post("/api/admin/camps", json=_payload()).json()
    assert camp["slug"] == "camp-1" and camp["status"] == "published"
    dup = client.post("/api/admin/camps", json=_payload("camp-1", title="重复"))
    assert dup.status_code == 409
    upd = client.patch(f"/api/admin/camps/{camp['id']}", json={"title": "改名行动营", "capacity": 5})
    assert upd.status_code == 200 and upd.json()["title"] == "改名行动营" and upd.json()["capacity"] == 5
    assert client.get("/api/admin/camps").json()["total"] == 1

    pub = client.get("/api/camps").json()
    assert pub["total"] == 1 and pub["items"][0]["phase"] == "enrolling"
    detail = client.get("/api/camps/camp-1").json()
    assert detail["description_md"].startswith("# 欢迎")

    off = client.delete(f"/api/admin/camps/{camp['id']}")
    assert off.status_code == 200
    assert client.get("/api/camps").json()["total"] == 0
    assert client.get("/api/camps/camp-1").status_code == 404


def test_free_camp_join_and_room_permissions(client, monkeypatch):
    _as_admin(client, monkeypatch)
    camp = client.post("/api/admin/camps", json=_payload("free-camp")).json()
    _logout(client)

    # 未登录不能报名，也看不到营内
    assert client.post(f"/api/camps/{camp['id']}/join").status_code == 401
    _as_user(client, monkeypatch, 1)
    assert client.get("/api/camps/free-camp/room").status_code == 403
    assert client.get("/api/camps/free-camp/submissions").status_code == 403

    r = client.post(f"/api/camps/{camp['id']}/join")
    assert r.status_code == 200 and r.json()["joined"] and r.json()["enrollment"]["source"] == "free"
    again = client.post(f"/api/camps/{camp['id']}/join")
    assert again.status_code == 200 and again.json()["already"] is True
    assert client.get("/api/camps/free-camp/room").status_code == 200
    mine = client.get("/api/me/camps").json()
    assert mine["total"] == 1 and mine["items"][0]["my_status"] == "active"
    assert client.get("/api/me/overview").json()["stats"]["camps"] == 1


def test_paid_camp_order_payment_and_idempotent(client, monkeypatch):
    _as_admin(client, monkeypatch)
    camp = client.post("/api/admin/camps", json=_payload("paid-camp", price_cents=19900, capacity=1)).json()
    _logout(client)
    _as_user(client, monkeypatch, 2)
    assert client.post(f"/api/camps/{camp['id']}/join").status_code == 409

    r = client.post(f"/api/camps/{camp['id']}/orders")
    assert r.status_code == 200, r.text
    order = r.json()
    assert order["status"] == 0 and order["amount_cents"] == 19900
    # 订单详情含行动营信息
    od = client.get(f"/api/orders/{order['order_no']}").json()
    assert od["order_type"] == "camp" and od["camp"]["slug"] == "paid-camp"
    assert client.get("/api/camps/paid-camp/room").status_code == 403

    paid = client.post(f"/api/pay/mock/{order['order_no']}")
    assert paid.status_code == 200 and paid.json()["status"] == 1
    assert client.get("/api/camps/paid-camp/room").status_code == 200
    es = client.get("/api/me/camps").json()["items"]
    assert len(es) == 1 and es[0]["source"] == "paid"
    # 重复回调幂等
    assert client.post(f"/api/pay/mock/{order['order_no']}").json()["already"] is True
    assert client.post(f"/api/camps/{camp['id']}/orders").status_code == 409

    # 名额已满：另一名用户无法下单
    _logout(client)
    _as_user(client, monkeypatch, 3)
    full = client.post(f"/api/camps/{camp['id']}/orders")
    assert full.status_code == 400 and full.json()["code"] == "camp_full"


def test_member_free_camp(client, monkeypatch, db):
    _as_admin(client, monkeypatch)
    camp = client.post("/api/admin/camps", json=_payload("member-camp", price_cents=9900, member_free=True, member_free_level=2)).json()
    _logout(client)
    _as_user(client, monkeypatch, 4)
    # 非会员 → 需要付费
    assert client.post(f"/api/camps/{camp['id']}/join").status_code == 409
    u = db.query(User).filter(User.phone == "13811110004").one()
    db.add(UserMembership(user_id=u.id, level_id=1, level_name="高级会员", rank=2, period_type="yearly",
                          start_at=utcnow() - timedelta(days=1), expire_at=utcnow() + timedelta(days=30), source="offline"))
    db.commit()
    r = client.post(f"/api/camps/{camp['id']}/join")
    assert r.status_code == 200, r.text
    assert r.json()["enrollment"]["source"] == "member"
    assert client.post(f"/api/camps/{camp['id']}/orders").status_code == 409


def test_lessons_assignments_submission_feed_review(client, monkeypatch, db):
    _as_admin(client, monkeypatch)
    camp = client.post("/api/admin/camps", json=_payload("act-camp")).json()
    cid = camp["id"]
    l1 = client.post(f"/api/admin/camps/{cid}/lessons", json={"title": "第 1 课", "content_md": "先看课"}).json()
    l2 = client.post(f"/api/admin/camps/{cid}/lessons", json={"title": "第 2 课"}).json()
    assert client.post("/api/admin/camps/99999/lessons", json={"title": "x"}).status_code == 404
    a1 = client.post(f"/api/admin/camps/{cid}/assignments", json={
        "lesson_id": l1["id"], "title": "作业一", "description_md": "写一段", "due_at": _iso(utcnow() - timedelta(hours=1)), "required": True,
    }).json()
    a2 = client.post(f"/api/admin/camps/{cid}/assignments", json={
        "lesson_id": l1["id"], "title": "选做", "required": False,
    }).json()
    # 课次下有作业不能删
    assert client.delete(f"/api/admin/lessons/{l1['id']}").status_code == 400
    # 排序
    assert client.post(f"/api/admin/camps/{cid}/lessons/reorder", json={"ids": [l2["id"], l1["id"]]}).status_code == 200
    ls = client.get(f"/api/admin/camps/{cid}/lessons").json()["items"]
    assert [x["id"] for x in ls] == [l2["id"], l1["id"]]

    _logout(client)
    _as_user(client, monkeypatch, 5)
    assert client.post(f"/api/camps/{cid}/join").status_code == 200
    # 提交校验
    assert client.put(f"/api/camps/act-camp/assignments/{a1['id']}/submission", json={"content": "  "}).status_code == 400
    assert client.put(f"/api/camps/act-camp/assignments/{a1['id']}/submission", json={"content": "ok", "images": ["/x.png"]}).status_code == 400
    assert client.put(f"/api/camps/act-camp/assignments/{a1['id']}/submission", json={"content": "ok", "images": ["/api/media/image/a.png"] * 7}).status_code == 400
    assert client.put(f"/api/camps/act-camp/assignments/{a1['id']}/submission", json={"content": "ok", "link_url": "javascript:alert(1)"}).status_code == 400
    # 跨营作业
    assert client.put(f"/api/camps/act-camp/assignments/999999/submission", json={"content": "ok"}).status_code == 404
    # 图片上传
    png = b"\x89PNG\r\n\x1a\n" + b"0" * 20
    up = client.post("/api/camps/act-camp/images", files={"file": ("a.png", png, "image/png")})
    assert up.status_code == 200 and up.json()["url"].startswith("/api/media/image/")
    assert client.post("/api/camps/act-camp/images", files={"file": ("a.exe", png, "application/octet-stream")}).status_code == 400

    sub = client.put(f"/api/camps/act-camp/assignments/{a1['id']}/submission", json={
        "content": "这是我的作业", "images": [up.json()["url"]], "link_url": "https://example.com/out",
    })
    assert sub.status_code == 200, sub.text
    assert sub.json()["submission"]["is_late"] is True
    # 覆盖更新（不新增）
    sub2 = client.put(f"/api/camps/act-camp/assignments/{a1['id']}/submission", json={"content": "更新后的作业"})
    assert sub2.status_code == 200 and sub2.json()["submission"]["id"] == sub.json()["submission"]["id"]
    room = client.get("/api/camps/act-camp/room").json()
    assert room["progress"] == {"done_required": 1, "total_required": 1, "completed": True}
    assert room["lessons"][1 if room["lessons"][0]["id"] == l2["id"] else 0]["assignments"][0]["submission"]["content"] == "更新后的作业"

    feed = client.get("/api/camps/act-camp/submissions?filter=latest").json()
    assert feed["total"] == 1 and feed["items"][0]["content"] == "更新后的作业"
    assert feed["items"][0]["user"]["nickname"] == "学员5" and "phone" not in feed["items"][0]["user"]
    assert client.get("/api/camps/act-camp/submissions?filter=featured").json()["total"] == 0

    # 非学员不能看广场
    _logout(client)
    _as_user(client, monkeypatch, 6)
    assert client.get("/api/camps/act-camp/submissions").status_code == 403
    _logout(client)

    # 助教点评 + 精选 + 公告
    _as_admin(client, monkeypatch)
    sid = feed["items"][0]["id"]
    rv = client.patch(f"/api/admin/submissions/{sid}", json={"mentor_comment": "很棒", "is_featured": True})
    assert rv.status_code == 200
    _logout(client)
    _as_user(client, monkeypatch, 5)
    ff = client.get("/api/camps/act-camp/submissions?filter=featured").json()
    assert ff["total"] == 1 and ff["items"][0]["mentor_comment"] == "很棒" and ff["items"][0]["is_featured"] is True
    _logout(client)

    _as_admin(client, monkeypatch)
    ann = client.post(f"/api/admin/camps/{cid}/announcements", json={"title": "开营通知", "content_md": "明天开营", "pinned": True, "status": "published"})
    assert ann.status_code == 200
    client.post(f"/api/admin/camps/{cid}/announcements", json={"title": "草稿", "content_md": "未发布", "status": "draft"})
    _logout(client)
    _as_user(client, monkeypatch, 5)
    room = client.get("/api/camps/act-camp/room").json()
    assert len(room["announcements"]) == 1 and room["announcements"][0]["title"] == "开营通知"

    # 管理员手动添加/取消学员
    _logout(client)
    _as_admin(client, monkeypatch)
    enr = client.get(f"/api/admin/camps/{cid}/enrollments").json()
    assert enr["total"] == 1
    add = client.post(f"/api/admin/camps/{cid}/enrollments", json={"q": "13811110006", "remark": "线下报名"})
    assert add.status_code == 200
    enr2 = client.get(f"/api/admin/camps/{cid}/enrollments").json()
    assert enr2["total"] == 2
    cancel = client.delete(f"/api/admin/enrollments/{add.json()['id']}")
    assert cancel.status_code == 200 and cancel.json()["status"] == "cancelled"


def test_settle_and_ended_rules(client, monkeypatch, db):
    _as_admin(client, monkeypatch)
    now = utcnow()
    camp = client.post("/api/admin/camps", json=_payload(
        "end-camp", enroll_start_at=_iso(now - timedelta(days=10)), enroll_end_at=_iso(now - timedelta(days=8)),
        start_at=_iso(now - timedelta(days=7)), end_at=_iso(now - timedelta(days=1)), status="draft",
    )).json()
    cid = camp["id"]
    # 未到结营时间：免费营（未来结营）可结算校验
    future = client.post("/api/admin/camps", json=_payload(
        "future-camp", enroll_start_at=_iso(now - timedelta(days=1)), enroll_end_at=_iso(now + timedelta(days=1)),
        start_at=_iso(now + timedelta(days=2)), end_at=_iso(now + timedelta(days=5)),
    )).json()
    assert client.post(f"/api/admin/camps/{future['id']}/settle").status_code == 400

    # 已结营营：手动加两名学员，学员 1 提交必做作业
    l = client.post(f"/api/admin/camps/{cid}/lessons", json={"title": "课"}).json()
    a = client.post(f"/api/admin/camps/{cid}/assignments", json={"lesson_id": l["id"], "title": "必做", "required": True}).json()
    client.post(f"/api/admin/camps/{cid}/assignments", json={"lesson_id": l["id"], "title": "选做", "required": False})
    client.patch(f"/api/admin/camps/{cid}", json={"status": "published"})
    _logout(client)
    _as_user(client, monkeypatch, 7)
    _logout(client)
    _as_user(client, monkeypatch, 8)
    _logout(client)
    _as_admin(client, monkeypatch)
    r1 = client.post(f"/api/admin/camps/{cid}/enrollments", json={"q": "13811110007"})
    r2 = client.post(f"/api/admin/camps/{cid}/enrollments", json={"q": "13811110008"})
    assert r1.status_code == 200 and r2.status_code == 200
    _logout(client)
    _as_user(client, monkeypatch, 7)
    # 已结营不能再提交
    ended_sub = client.put(f"/api/camps/end-camp/assignments/{a['id']}/submission", json={"content": "迟交"})
    assert ended_sub.status_code == 400 and ended_sub.json()["code"] == "camp_ended"
    _logout(client)

    _as_admin(client, monkeypatch)
    settle = client.post(f"/api/admin/camps/{cid}/settle")
    assert settle.status_code == 200
    # 无必做提交 → 0 人完成
    assert settle.json()["completed"] == 0

    # 构造学员 7 在结营前已提交：直接写库再结算
    u7 = db.query(User).filter(User.phone == "13811110007").one()
    from app.models import CampSubmission
    db.add(CampSubmission(camp_id=cid, assignment_id=a["id"], user_id=u7.id, content="完成", images=[]))
    db.commit()
    settle2 = client.post(f"/api/admin/camps/{cid}/settle")
    assert settle2.status_code == 200 and settle2.json()["completed"] == 1
    # 幂等：再次结算不再重复计数
    settle3 = client.post(f"/api/admin/camps/{cid}/settle")
    assert settle3.status_code == 200 and settle3.json()["completed"] == 0