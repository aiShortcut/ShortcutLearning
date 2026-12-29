"""P3 会员订单 / 支付履约 / 续费顺延 / 终身 / 退款撤销 / 线下人工开通 / 后台等级与权益矩阵接口。"""
from __future__ import annotations

from datetime import timedelta

from sqlalchemy import func, select

from app import members
from app.models import (
    MemberLevel,
    Order,
    PayCallback,
    UserMembership,
)
from helpers import create_video_course, sso_login


def _login(client, monkeypatch, sub="user-1", phone="13800000002", name="学员"):
    sso_login(client, monkeypatch, sub=sub, phone=phone, name=name)


def _logout(client):
    client.post("/api/auth/logout")


def _admin_first(client, monkeypatch):
    """首次 SSO 登录会成为本站管理员，先让管理员占位，避免普通用户测试账号拿到 admin 角色。"""
    _login(client, monkeypatch, "admin-1", "13900000001", "管理员")
    _logout(client)


def _seed_and_levels(db):
    members.ensure_seeded(db)
    vip = db.scalar(select(MemberLevel).where(MemberLevel.rank == 1))
    co = db.scalar(select(MemberLevel).where(MemberLevel.rank == 2))
    ids = (vip.id, co.id)
    db.rollback()
    return ids


def _order_member(client, level_id: int):
    r = client.post("/api/member/orders", json={"level_id": level_id})
    assert r.status_code == 200, r.text
    return r.json()


def test_member_order_mock_pay_and_fulfill_once(client, monkeypatch, db):
    _admin_first(client, monkeypatch)
    vip_id, co_id = _seed_and_levels(db)
    _login(client, monkeypatch, "m-user-1", "13800000021", "会员甲")

    plans = client.get("/api/member/plans").json()
    assert plans["current"]["rank"] == 0
    assert any(c["rank"] == 1 and c["cards"][0]["price_cents"] == 29900 for c in plans["columns"])

    order = _order_member(client, vip_id)
    assert order["order_type"] == "member" and order["status"] == 0
    assert order["amount_cents"] == 29900 and order["level"]["rank"] == 1
    assert order["order_no"] in order["code_url"] and "/pay/mock" in order["code_url"]

    # 待支付订单详情
    d = client.get(f"/api/orders/{order['order_no']}").json()
    assert d["order_type"] == "member" and d["level"]["name"] == "VIP会员"

    # 重复下同等级会员单：旧待付单被关闭
    order2 = _order_member(client, vip_id)
    assert order2["order_no"] != order["order_no"]
    assert client.get(f"/api/orders/{order['order_no']}").json()["status"] == 3

    r = client.post(f"/api/pay/mock/{order2['order_no']}")
    assert r.status_code == 200 and r.json()["status"] == 1 and r.json()["already"] is False
    # 幂等：重复支付不产生第二条会员记录
    r = client.post(f"/api/pay/mock/{order2['order_no']}")
    assert r.status_code == 200 and r.json()["already"] is True

    me = client.get("/api/me/membership").json()
    assert me["current"]["rank"] == 1 and me["current"]["level_name"] == "VIP会员"
    assert me["current"]["is_lifetime"] is False and me["current"]["expire_at"]
    assert len(me["memberships"]) == 1
    codes = {e["code"] for e in me["entitlements"]}
    assert {"member_free_course", "free_download", "signin_beans"} <= codes
    # 订单列表含会员单
    orders = client.get("/api/me/orders").json()["items"]
    assert orders[0]["order_no"] == order2["order_no"] and orders[0]["order_type"] == "member"
    # 直接再次履约：幂等
    row = db.scalar(select(Order).where(Order.order_no == order2["order_no"]))
    again = members.fulfill_member_order(db, row)
    db.commit()
    assert db.scalar(select(func.count()).select_from(UserMembership).where(UserMembership.user_id == row.user_id)) == 1
    assert again.order_id == row.id


def test_renewal_stacks_from_expire_at(client, monkeypatch, db):
    _admin_first(client, monkeypatch)
    vip_id, _ = _seed_and_levels(db)
    _login(client, monkeypatch, "m-user-2", "13800000022", "续费甲")
    first = _order_member(client, vip_id)
    client.post(f"/api/pay/mock/{first['order_no']}")
    first_exp = db.scalar(select(UserMembership.expire_at).where(UserMembership.order_id == db.scalar(
        select(Order.id).where(Order.order_no == first["order_no"]))))
    db.rollback()

    second = _order_member(client, vip_id)
    client.post(f"/api/pay/mock/{second['order_no']}")
    rows = db.scalars(select(UserMembership).order_by(UserMembership.id.asc())).all()
    assert len(rows) == 2
    r1, r2 = rows[0], rows[1]
    assert r2.start_at == r1.expire_at == first_exp
    assert r2.expire_at == members.add_years(r1.expire_at)
    # 续费记录 start_at 在未来（顺延），但当前会员展示应已体现顺延后的最晚到期日
    me = client.get("/api/me/membership").json()
    assert me["current"]["expire_at"] == r2.expire_at.isoformat() + "Z"
    db.rollback()
    db.expire_all()
    assert members.active_rank(db, r1.user_id) == 1


def test_lifetime_not_renewable_and_downgrade_rejected(client, monkeypatch, db):
    _admin_first(client, monkeypatch)
    vip_id, co_id = _seed_and_levels(db)
    _login(client, monkeypatch, "m-user-3", "13800000023", "终身甲")
    # 先买 VIP（年卡），再升级共创者终身（允许）
    o1 = _order_member(client, vip_id)
    client.post(f"/api/pay/mock/{o1['order_no']}")
    o2 = _order_member(client, co_id)
    assert o2["amount_cents"] == 199900
    client.post(f"/api/pay/mock/{o2['order_no']}")
    me = client.get("/api/me/membership").json()
    assert me["current"]["rank"] == 2 and me["current"]["is_lifetime"] is True and me["current"]["expire_at"] is None

    # 终身卡不可续费；已有更高终身会员也不能买低等级
    r = client.post("/api/member/orders", json={"level_id": co_id})
    assert r.status_code == 409 and r.json()["code"] == "already_lifetime"
    r = client.post("/api/member/orders", json={"level_id": vip_id})
    assert r.status_code == 409 and r.json()["code"] == "already_lifetime"

    # 下架等级不可下单；不存在 404
    client.post("/api/auth/logout")
    _login(client, monkeypatch, "admin-1", "13900000001", "管理员")
    r = client.patch(f"/api/admin/member/levels/{vip_id}", json={"status": "off"})
    assert r.status_code == 200 and r.json()["status"] == "off"
    plans = client.get("/api/member/plans").json()
    assert all(c["rank"] != 1 for c in plans["columns"])
    client.post("/api/auth/logout")

    _login(client, monkeypatch, "m-user-4", "13800000024", "下单乙")
    r = client.post("/api/member/orders", json={"level_id": vip_id})
    assert r.status_code == 404 and r.json()["code"] == "level_not_found"
    r = client.post("/api/member/orders", json={"level_id": 99999})
    assert r.status_code == 404 and r.json()["code"] == "level_not_found"


def test_refund_member_order_revokes_membership(client, monkeypatch, db):
    _admin_first(client, monkeypatch)
    vip_id, _ = _seed_and_levels(db)
    _login(client, monkeypatch, "m-user-5", "13800000025", "退款甲")
    o = _order_member(client, vip_id)
    client.post(f"/api/pay/mock/{o['order_no']}")
    _logout(client)

    _login(client, monkeypatch, "admin-1", "13900000001", "管理员")
    lst = client.get("/api/admin/orders?order_type=member&source=online").json()
    assert lst["total"] == 1 and lst["items"][0]["order_no"] == o["order_no"]
    assert lst["items"][0]["order_type"] == "member" and lst["items"][0]["level"] == "VIP会员"
    assert client.get("/api/admin/orders?source=offline").json()["total"] == 0
    r = client.post(f"/api/admin/orders/{o['order_no']}/refund")
    assert r.status_code == 200 and r.json()["revoked_memberships"] == 1
    _logout(client)

    _login(client, monkeypatch, "m-user-5", "13800000025", "退款甲")
    me = client.get("/api/me/membership").json()
    assert me["current"]["rank"] == 0
    assert me["memberships"][0]["revoked_at"] is not None


def test_manual_grant_member_and_course(client, monkeypatch, db):
    _admin_first(client, monkeypatch)
    vip_id, co_id = _seed_and_levels(db)
    # 普通用户先登录拿 user_id
    _login(client, monkeypatch, "m-user-6", "13800000026", "线下甲")
    uid = client.get("/api/auth/me").json()["user"]["id"]
    _logout(client)

    _login(client, monkeypatch, "admin-1", "13900000001", "管理员")
    course = create_video_course(client, title="线下开通课", price_cents=990, trial_seconds=0)
    ch_id = client.get(f"/api/admin/courses/{course['id']}/chapters").json()["items"][0]["id"]

    # 参数校验
    r = client.post("/api/admin/orders/manual", json={"user_id": uid, "order_type": "member", "level_id": vip_id})
    assert r.status_code == 400 and r.json()["code"] == "remark_required"
    r = client.post("/api/admin/orders/manual", json={"user_id": uid, "order_type": "bad", "remark": "x"})
    assert r.status_code == 400

    # 人工开通会员（线下转账）：写 PAID offline 订单 + 立即生效 + 不写 pay_callbacks
    r = client.post("/api/admin/orders/manual", json={
        "user_id": uid, "order_type": "member", "level_id": co_id,
        "amount_cents": 188800, "remark": "微信转账 1888 元，凭证见附件", "voucher_key": "private/images/voucher.png",
    })
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["order"]["source"] == "offline" and body["order"]["status"] == 1
    assert body["order"]["amount_cents"] == 188800 and body["order"]["operator_id"] is not None
    assert body["order"]["remark"].startswith("微信转账")
    assert body["membership"]["rank"] == 2 and body["membership"]["source"] == "offline"
    manual_no = body["order"]["order_no"]
    assert db.scalar(select(func.count()).select_from(PayCallback).where(PayCallback.order_no == manual_no)) == 0

    # 人工开通单课（默认金额取课程价）
    r = client.post("/api/admin/orders/manual", json={
        "user_id": uid, "order_type": "course", "course_id": course["id"], "remark": "对公转账",
    })
    assert r.status_code == 200 and r.json()["order"]["source"] == "offline" and r.json()["order"]["amount_cents"] == 990
    # 后台订单筛选：source=offline 两条；操作人/备注可见
    off = client.get("/api/admin/orders?source=offline").json()
    assert off["total"] == 2
    assert all(it["operator"] == "管理员" for it in off["items"])
    # 用户详情包含会员与会员记录
    detail = client.get(f"/api/admin/users/{uid}").json()
    assert detail["membership"]["rank"] == 2 and len(detail["memberships"]) == 1
    assert any(o["source"] == "offline" for o in detail["orders"])
    # 会员列表 + 作废
    ms = client.get(f"/api/admin/memberships?user_id={uid}").json()
    assert ms["total"] == 1 and ms["items"][0]["status"] == "active"
    mid = ms["items"][0]["id"]
    rr = client.post(f"/api/admin/memberships/{mid}/revoke")
    assert rr.status_code == 200 and rr.json()["membership"]["revoked_at"] is not None
    # 普通用户无权调用
    _logout(client)

    _login(client, monkeypatch, "m-user-6", "13800000026", "线下甲")
    orders = client.get("/api/me/orders").json()["items"]
    assert len(orders) == 2 and all(o["source"] == "offline" for o in orders)
    mine = [o for o in orders if o["order_type"] == "course"][0]
    assert mine["remark"] == "对公转账"
    # 人工开通单课 → 可完整观看
    r = client.get(f"/api/learn/chapters/{ch_id}/play")
    assert r.status_code == 200 and r.json()["mode"] == "full"
    my_courses = client.get("/api/me/courses").json()["items"]
    assert any(c["id"] == course["id"] for c in my_courses)
    r = client.post("/api/admin/orders/manual", json={"user_id": uid, "order_type": "course", "course_id": course["id"], "remark": "x"})
    assert r.status_code == 403


def test_admin_levels_and_entitlement_matrix_api(client, monkeypatch, db):
    _admin_first(client, monkeypatch)
    _seed_and_levels(db)
    _login(client, monkeypatch, "admin-1", "13900000001", "管理员")
    levels = client.get("/api/admin/member/levels").json()["items"]
    assert len(levels) == 2 and {l["rank"] for l in levels} == {1, 2}

    # 新建同 rank 第二张卡：VIP 两年卡
    r = client.post("/api/admin/member/levels", json={
        "name": "VIP两年卡", "rank": 1, "subtitle": "两年更划算", "price_cents": 49900,
        "period_type": "yearly", "sort": 15, "status": "on",
    })
    assert r.status_code == 200, r.text
    two_year = r.json()
    assert two_year["rank"] == 1 and two_year["price_cents"] == 49900
    # 非法参数
    assert client.post("/api/admin/member/levels", json={"name": "x", "rank": 0, "period_type": "yearly"}).status_code == 400
    assert client.post("/api/admin/member/levels", json={"name": "x", "rank": 1, "period_type": "monthly"}).status_code == 400

    plans = client.get("/api/member/plans").json()
    vip_col = [c for c in plans["columns"] if c["rank"] == 1][0]
    assert len(vip_col["cards"]) == 2 and vip_col["price_cents"] == 29900  # 起售价取最低
    r = client.patch(f"/api/admin/member/levels/{two_year['id']}", json={"status": "off"})
    assert r.status_code == 200
    plans = client.get("/api/member/plans").json()
    assert len([c for c in plans["columns"] if c["rank"] == 1][0]["cards"]) == 1

    # 权益字典：13 条；更新 enabled/文案；未知 code 拒绝
    ents = client.get("/api/admin/member/entitlements").json()["items"]
    assert len(ents) == 13
    r = client.put("/api/admin/member/entitlements", json={"items": [
        {"code": "weekly_briefing", "enabled": True, "name": "每周前沿精选"},
    ]})
    assert r.status_code == 200
    updated = {e["code"]: e for e in r.json()["items"]}
    assert updated["weekly_briefing"]["enabled"] is True and updated["weekly_briefing"]["name"] == "每周前沿精选"
    r = client.put("/api/admin/member/entitlements", json={"items": [{"code": "no_such_code", "enabled": True}]})
    assert r.status_code == 400 and r.json()["code"] == "unknown_code"

    # 等级权益矩阵：读取 / 批量保存 / 校验
    matrix = client.get("/api/admin/member/level-entitlements").json()
    assert matrix["ranks"] == [0, 1, 2]
    items = matrix["items"]
    assert any(i["rank"] == 1 and i["code"] == "member_free_course" and i["text_only"] is False for i in items)
    # 把 weekly_briefing 在 rank1 改成真鉴权（enabled 已为 True）并加自定义文案
    new_items = [i for i in items if not (i["rank"] == 1 and i["code"] == "weekly_briefing")]
    new_items.append({"rank": 1, "code": "weekly_briefing", "text_only": False, "custom_text": "每周精选"})
    r = client.put("/api/admin/member/level-entitlements", json={"items": new_items})
    assert r.status_code == 200, r.text
    matrix2 = r.json()
    cell = [i for i in matrix2["items"] if i["rank"] == 1 and i["code"] == "weekly_briefing"][0]
    assert cell["text_only"] is False and cell["custom_text"] == "每周精选"
    # 非法 code / 重复
    assert client.put("/api/admin/member/level-entitlements", json={"items": [{"rank": 1, "code": "bad", "text_only": False}]}).status_code == 400
    dup = [{"rank": 1, "code": "free_download", "text_only": False}, {"rank": 1, "code": "free_download", "text_only": True}]
    assert client.put("/api/admin/member/level-entitlements", json={"items": dup}).status_code == 400

    # /vip 矩阵反映最新配置：rank1 列 weekly_briefing 为 active（enabled + text_only=0）
    plans = client.get("/api/member/plans").json()
    row = [r for r in plans["matrix"]["rows"] if r["code"] == "weekly_briefing"][0]
    assert row["cells"]["1"]["state"] == "active" and row["cells"]["1"]["text"] == "每周精选"