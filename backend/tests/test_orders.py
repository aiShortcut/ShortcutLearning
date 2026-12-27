"""订单：下单 / 去重待付单 / 模拟支付 / 幂等 / 48h 关单 / 免费课 / 退款标记。"""
from __future__ import annotations

from datetime import timedelta

from helpers import buy_course, create_article_course, create_video_course, sso_login

from app.models import Order, OrderStatus, User
from app.security import utcnow


def test_order_flow_and_duplicate_handling(client, monkeypatch, db):
    sso_login(client, monkeypatch)
    course = create_article_course(client, price_cents=500)
    cid = course["id"]

    r = client.post("/api/orders", json={"course_id": cid})
    assert r.status_code == 200
    o1 = r.json()
    assert o1["status"] == 0 and o1["amount_cents"] == 500 and o1["code_url"].startswith("http://127.0.0.1:8200/pay/mock")

    # 再次下单：旧的待付单被关闭，只留一条待付
    o2 = client.post("/api/orders", json={"course_id": cid}).json()
    assert o2["order_no"] != o1["order_no"]
    assert client.get(f"/api/orders/{o1['order_no']}").json()["status"] == OrderStatus.CLOSED
    pending = db.query(Order).filter(Order.course_id == cid, Order.status == OrderStatus.PENDING).all()
    assert len(pending) == 1 and pending[0].order_no == o2["order_no"]

    # 模拟支付 → 已付；重复调用幂等
    r = client.post(f"/api/pay/mock/{o2['order_no']}")
    assert r.status_code == 200 and r.json()["status"] == 1 and r.json()["already"] is False
    r = client.post(f"/api/pay/mock/{o2['order_no']}")
    assert r.status_code == 200 and r.json()["already"] is True
    # 已付后不能再下单
    r = client.post("/api/orders", json={"course_id": cid})
    assert r.status_code == 409 and r.json()["code"] == "already_purchased"
    # 我看到的订单：最新有效单标记
    mine = client.get("/api/me/orders").json()["items"]
    assert mine[0]["order_no"] == o2["order_no"] and mine[0]["is_latest"] is True and mine[0]["status"] == 1


def test_pay_callback_is_idempotent_and_checks_amount(client, monkeypatch, db):
    sso_login(client, monkeypatch)
    course = create_article_course(client, price_cents=300)
    order = client.post("/api/orders", json={"course_id": course["id"]}).json()
    uid = client.get("/api/auth/me").json()["user"]["id"]

    from app import payments
    monkeypatch.setattr(payments, "decrypt_notify", lambda raw, headers: {
        "out_trade_no": order["order_no"], "transaction_id": "wx-tx-1", "trade_state": "SUCCESS", "amount": {"total": 300},
    })
    r = client.post("/api/pay/wechat/notify", content=b"{}")
    assert r.status_code == 200 and r.json()["code"] == "SUCCESS"
    # 重放同一回调：幂等，仍成功
    r = client.post("/api/pay/wechat/notify", content=b"{}")
    assert r.status_code == 200 and r.json()["code"] == "SUCCESS"
    db.expire_all()
    o = db.query(Order).filter_by(order_no=order["order_no"]).one()
    assert o.status == OrderStatus.PAID and o.paid_at is not None
    # 不同 trade_no 但订单已付：忽略
    monkeypatch.setattr(payments, "decrypt_notify", lambda raw, headers: {
        "out_trade_no": order["order_no"], "transaction_id": "wx-tx-2", "trade_state": "SUCCESS", "amount": {"total": 300},
    })
    assert client.post("/api/pay/wechat/notify", content=b"{}").status_code == 200
    db.expire_all()
    assert db.query(Order).filter_by(order_no=order["order_no"]).one().status == OrderStatus.PAID


def test_callback_amount_mismatch_rejected(client, monkeypatch, db):
    sso_login(client, monkeypatch)
    course = create_article_course(client, price_cents=300)
    order = client.post("/api/orders", json={"course_id": course["id"]}).json()
    from app import payments
    monkeypatch.setattr(payments, "decrypt_notify", lambda raw, headers: {
        "out_trade_no": order["order_no"], "transaction_id": "wx-tx-bad", "trade_state": "SUCCESS", "amount": {"total": 1},
    })
    r = client.post("/api/pay/wechat/notify", content=b"{}")
    assert r.status_code == 400
    db.expire_all()
    assert db.query(Order).filter_by(order_no=order["order_no"]).one().status == OrderStatus.PENDING


def test_free_course_paid_directly(client, monkeypatch):
    sso_login(client, monkeypatch)
    course = create_article_course(client, price_cents=0)
    r = client.post("/api/orders", json={"course_id": course["id"]})
    assert r.status_code == 200 and r.json()["status"] == 1 and r.json()["paid_at"]
    assert client.get(f"/api/learn/courses/{course['id']}").json()["access"]["purchased"] is True


def test_expired_orders_auto_closed(client, monkeypatch, db):
    sso_login(client, monkeypatch)
    course = create_article_course(client, price_cents=100)
    o = client.post("/api/orders", json={"course_id": course["id"]}).json()
    db.expire_all()
    row = db.query(Order).filter_by(order_no=o["order_no"]).one()
    row.created_at = utcnow() - timedelta(hours=49)
    db.commit()
    # 任何一次下单/查询/管理端列表都会顺手清理
    r = client.post("/api/admin/maintenance/close-orders")
    assert r.json()["closed"] == 1
    db.expire_all()
    assert db.query(Order).filter_by(order_no=o["order_no"]).one().status == OrderStatus.CLOSED
    o2 = client.post("/api/orders", json={"course_id": course["id"]}).json()
    assert o2["status"] == 0


def test_refund_marks_and_revokes_access(client, monkeypatch):
    sso_login(client, monkeypatch)
    course = create_article_course(client, price_cents=200)
    order = buy_course(client, course["id"])
    assert client.get(f"/api/learn/courses/{course['id']}").json()["access"]["purchased"] is True
    r = client.post(f"/api/admin/orders/{order['order_no']}/refund")
    assert r.status_code == 200 and r.json()["status"] == 2
    # 退款后权限失效，可重新购买
    assert client.get(f"/api/learn/courses/{course['id']}").json()["access"]["purchased"] is False
    again = client.post("/api/orders", json={"course_id": course["id"]})
    assert again.status_code == 200


def test_order_of_other_user_not_visible(client, monkeypatch):
    sso_login(client, monkeypatch, sub="sub-1", phone="13800000001", name="甲")
    course = create_article_course(client, price_cents=100)
    order = client.post("/api/orders", json={"course_id": course["id"]}).json()
    client.post("/api/auth/logout")
    sso_login(client, monkeypatch, sub="sub-2", phone="13800000002", name="乙")
    assert client.get(f"/api/orders/{order['order_no']}").status_code == 404
    assert client.post(f"/api/pay/mock/{order['order_no']}").status_code == 404