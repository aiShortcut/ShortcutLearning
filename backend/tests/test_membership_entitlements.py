"""P1 会员域测试：种子数据、有效 rank 计算、权益开关 / 仅展示 / rank 继承、矩阵与 /vip 数据。"""
from __future__ import annotations

from datetime import timedelta

from sqlalchemy import select

from app import members
from app.models import MemberLevel, User, UserMembership, utcnow


def _mk_user(db, sub="u1", phone="13800001111"):
    u = User(sso_sub=sub, phone=phone, nickname="测试", role="user", beans=0, status="active")
    db.add(u)
    db.flush()
    return u


def _add_ms(db, user_id, level, start=None, expire=None, period=None, revoked=None):
    now = utcnow()
    m = UserMembership(
        user_id=user_id, level_id=level.id, level_name=level.name, rank=level.rank,
        period_type=period or level.period_type, start_at=start or now, expire_at=expire,
        source="online", revoked_at=revoked,
    )
    db.add(m)
    db.flush()
    return m


def test_seed_defaults_idempotent(db):
    members.ensure_seeded(db)
    members.ensure_seeded(db)  # 再执行不重复
    ents = db.scalars(select(members.MemberEntitlement)).all()
    assert len(ents) == 13
    by_code = {e.code: e for e in ents}
    assert by_code["member_free_course"].enabled is True
    assert by_code["camp_discount"].enabled is False
    levels = db.scalars(select(MemberLevel).order_by(MemberLevel.rank)).all()
    assert [(l.rank, l.price_cents, l.period_type) for l in levels] == [(1, 29900, "yearly"), (2, 199900, "lifetime")]
    mar = db.scalars(select(members.LevelEntitlement)).all()
    assert len(mar) == len(members.DEFAULT_MATRIX)


def test_active_rank_and_expiry(db):
    members.ensure_seeded(db)
    u = _mk_user(db)
    db.commit()
    vip = db.scalar(select(MemberLevel).where(MemberLevel.rank == 1))
    now = utcnow()
    assert members.active_rank(db, u.id) == 0

    # 已过期：不算
    _add_ms(db, u.id, vip, start=now - timedelta(days=400), expire=now - timedelta(days=1))
    db.commit()
    assert members.active_rank(db, u.id) == 0

    # 有效年卡
    _add_ms(db, u.id, vip, start=now - timedelta(days=1), expire=now + timedelta(days=30))
    db.commit()
    assert members.active_rank(db, u.id) == 1

    # 未来顺延单不提前生效
    _add_ms(db, u.id, vip, start=now + timedelta(days=31), expire=now + timedelta(days=396))
    db.commit()
    assert members.active_rank(db, u.id) == 1

    # 撤销后失效
    rows = db.scalars(select(UserMembership).where(UserMembership.user_id == u.id)).all()
    for m in rows:
        m.revoked_at = now
    db.commit()
    assert members.active_rank(db, u.id) == 0


def test_entitlement_switch_and_inheritance(db):
    members.ensure_seeded(db)
    u1 = _mk_user(db, "u1", "13800001111")
    u2 = _mk_user(db, "u2", "13800001112")
    u3 = _mk_user(db, "u3", "13800001113")
    now = utcnow()
    vip = db.scalar(select(MemberLevel).where(MemberLevel.rank == 1))
    co = db.scalar(select(MemberLevel).where(MemberLevel.rank == 2))
    _add_ms(db, u1.id, vip, start=now - timedelta(days=1), expire=now + timedelta(days=10))  # VIP
    _add_ms(db, u2.id, co, start=now, expire=None)  # 共创者终身
    db.commit()

    # 普通用户：无会员权益；基线权益按 rank0 配置
    assert members.has_entitlement(db, u3.id, "member_free_course") is False
    assert members.has_entitlement(db, u3.id, "free_download") is False

    # VIP：真实启用 + 仅展示不鉴权
    assert members.has_entitlement(db, u1.id, "member_free_course") is True
    assert members.has_entitlement(db, u1.id, "free_download") is True
    assert members.has_entitlement(db, u1.id, "camp_discount") is False  # text_only=1
    assert members.has_entitlement(db, u1.id, "become_teacher") is False

    # 共创者：自动继承 rank1 权益 + 自身仅展示权益仍不鉴权
    assert members.has_entitlement(db, u2.id, "member_free_course") is True
    assert members.has_entitlement(db, u2.id, "free_download") is True
    assert members.has_entitlement(db, u2.id, "become_teacher") is False

    # 把 become_teacher 打开 enabled + text_only=0 → 共创者生效、VIP 不生效
    ent = db.get(members.MemberEntitlement, "become_teacher")
    ent.enabled = True
    row = db.scalar(select(members.LevelEntitlement).where(
        members.LevelEntitlement.rank == 2, members.LevelEntitlement.code == "become_teacher"))
    row.text_only = False
    db.commit()
    assert members.has_entitlement(db, u2.id, "become_teacher") is True
    assert members.has_entitlement(db, u1.id, "become_teacher") is False

    # 关闭全局开关 → 已配置的也失效
    ent = db.get(members.MemberEntitlement, "member_free_course")
    ent.enabled = False
    db.commit()
    assert members.has_entitlement(db, u1.id, "member_free_course") is False
    assert members.has_entitlement(db, u2.id, "member_free_course") is False

    # 生效权益清单
    ent.enabled = True
    db.commit()
    codes = [e["code"] for e in members.effective_entitlements(db, u2.id)]
    assert "member_free_course" in codes and "free_download" in codes and "become_teacher" in codes


def test_matrix_and_plans_payload(db):
    members.ensure_seeded(db)
    u = _mk_user(db)
    db.commit()
    matrix = members.build_matrix(db)
    assert matrix["ranks"] == [0, 1, 2]
    col_ranks = [c["rank"] for c in matrix["columns"]]
    assert col_ranks == [0, 1, 2]
    rows = {r["code"]: r for r in matrix["rows"]}
    # VIP 列的 member_free_course：active；camp_discount：coming（仅展示）
    assert rows["member_free_course"]["cells"]["1"]["state"] == "active"
    assert rows["camp_discount"]["cells"]["1"]["state"] == "coming"
    assert rows["become_teacher"]["cells"]["1"] is None
    assert rows["become_teacher"]["cells"]["2"]["state"] == "coming"
    # 继承：共创者列也显示 rank1 配置的 member_free_course（active）
    assert rows["member_free_course"]["cells"]["2"]["state"] == "active"

    payload = members.plans_payload(db, u.id)
    assert payload["base"]["rank"] == 0
    ranks = [c["rank"] for c in payload["columns"]]
    assert ranks == [0, 1, 2]
    assert payload["columns"][1]["cards"][0]["price_cents"] == 29900
    assert payload["current"]["rank"] == 0
    base_codes = {e["code"] for e in payload["current"]["entitlements"]}
    assert base_codes == {"signin_beans", "download_by_beans", "free_courses", "open_skills"}


def test_current_membership_prefers_highest_and_lifetime(db):
    members.ensure_seeded(db)
    u = _mk_user(db)
    now = utcnow()
    vip = db.scalar(select(MemberLevel).where(MemberLevel.rank == 1))
    co = db.scalar(select(MemberLevel).where(MemberLevel.rank == 2))
    _add_ms(db, u.id, vip, start=now - timedelta(days=1), expire=now + timedelta(days=10))
    _add_ms(db, u.id, co, start=now, expire=None)
    db.commit()
    cur = members.current_membership(db, u.id)
    assert cur["rank"] == 2
    assert cur["level_name"] == "共创者"
    assert cur["is_lifetime"] is True and cur["expire_at"] is None
    assert cur["period_label"] == "终身"


def test_add_years_leap_day():
    from datetime import datetime
    assert members.add_years(datetime(2028, 2, 29, 12, 30)) == datetime(2029, 2, 28, 12, 30)
    assert members.add_years(datetime(2027, 3, 1)) == datetime(2028, 3, 1)