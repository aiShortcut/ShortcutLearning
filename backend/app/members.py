"""会员领域服务：等级 / 权益字典 / 权益矩阵 / 有效会员判定 / 下单校验 / 履约（续费顺延、终身）/ 人工开通。

核心约定：
- 等级用 rank 数值比较：0=普通用户（基线，不可购买），1=VIP，2=共创者；rank 越大越高。
- 权益用 code 管理；后端只对 member_entitlements.enabled=1 且 level_entitlements.text_only=0 的 code 做真实鉴权。
- level_entitlements 以 (rank, code) 配置，语义为「rank 及以上享有」，因此高等级自动继承低等级权益。
"""
from __future__ import annotations

from datetime import datetime, timedelta

from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session as DbSession

from .deps import api_error
from .models import (
    LevelEntitlement,
    MemberEntitlement,
    MemberLevel,
    OrderSource,
    OrderType,
    PeriodType,
    User,
    UserMembership,
    UserStatus,
)
from .security import utcnow

BASE_RANK = 0
BASE_LEVEL_NAME = "普通用户"
_ONE_DAY = timedelta(days=1)

# 13 个权益 code 字典（顺序即后台/前台展示顺序）
DEFAULT_ENTITLEMENTS: list[dict] = [
    {"code": "signin_beans", "name": "每日签到得效率豆", "description": "每日签到领取效率豆奖励", "enabled": True, "sort": 10},
    {"code": "download_by_beans", "name": "用效率豆下载资源", "description": "使用效率豆解锁并下载资源库文件", "enabled": True, "sort": 20},
    {"code": "free_courses", "name": "学习免费课程", "description": "学习站内免费课程", "enabled": True, "sort": 30},
    {"code": "open_skills", "name": "使用社区开放的技能包", "description": "免费使用社区开放的 Agent 技能包", "enabled": True, "sort": 40},
    {"code": "member_free_course", "name": "免费学习全站所有课程", "description": "有效会员期内免费学习标记为「会员免费」的全站课程", "enabled": True, "sort": 50},
    {"code": "free_download", "name": "免效率豆下载资源", "description": "有效会员期内下载资源不扣效率豆", "enabled": True, "sort": 60},
    {"code": "camp_discount", "name": "行动营 5 折", "description": "报名行动营享 5 折优惠（敬请期待）", "enabled": False, "sort": 70},
    {"code": "weekly_briefing", "name": "《每周快捷键前沿》", "description": "每周精选 AI 快捷键与效率前沿资讯（敬请期待）", "enabled": False, "sort": 80},
    {"code": "commercial_license", "name": "商业版授权", "description": "课程与素材商业使用授权（敬请期待）", "enabled": False, "sort": 90},
    {"code": "become_teacher", "name": "入驻老师", "description": "申请入驻成为社区老师（敬请期待）", "enabled": False, "sort": 100},
    {"code": "invite_reward", "name": "主动邀请 50%", "description": "主动邀请新用户加入可获得 50% 奖励（敬请期待）", "enabled": False, "sort": 110},
    {"code": "profit_share", "name": "被动分红 20%", "description": "参与社区被动分红 20%（敬请期待）", "enabled": False, "sort": 120},
    {"code": "channel_partner", "name": "渠道合伙人", "description": "申请成为渠道合伙人（敬请期待）", "enabled": False, "sort": 130},
]

DEFAULT_LEVELS: list[dict] = [
    {
        "name": "VIP会员", "rank": 1, "subtitle": "全站课程免费学 · 资源免豆下载",
        "description": "适合个人长期学习，有效期内免费学习全站标记会员免费的课程，并免效率豆下载资源。",
        "price_cents": 29900, "period_type": PeriodType.YEARLY, "sort": 10, "status": "on",
    },
    {
        "name": "共创者", "rank": 2, "subtitle": "一次加入 · 终身有效 · 全部权益",
        "description": "终身有效，享有全部已启用权益并解锁共创者专属展示权益。",
        "price_cents": 199900, "period_type": PeriodType.LIFETIME, "sort": 20, "status": "on",
    },
]

# (rank, code, text_only)：rank 及以上的会员享有
DEFAULT_MATRIX: list[tuple[int, str, bool]] = [
    (0, "signin_beans", False),
    (0, "download_by_beans", False),
    (0, "free_courses", False),
    (0, "open_skills", False),
    (1, "member_free_course", False),
    (1, "free_download", False),
    (1, "camp_discount", True),
    (1, "weekly_briefing", True),
    (1, "commercial_license", True),
    (2, "become_teacher", True),
    (2, "invite_reward", True),
    (2, "profit_share", True),
    (2, "channel_partner", True),
]

PERIOD_LABELS = {PeriodType.YEARLY: "年", PeriodType.LIFETIME: "终身", "free": "免费"}


# --------------------------------------------------------------------------- 基础工具

def _iso(dt: datetime | None) -> str | None:
    return dt.isoformat() + "Z" if dt else None


def add_years(dt: datetime, years: int = 1) -> datetime:
    """自然年加法：2/29 遇到非闰年顺延到 2/28。"""
    try:
        return dt.replace(year=dt.year + years)
    except ValueError:
        return dt.replace(year=dt.year + years, month=2, day=28)


def level_dict(level: MemberLevel) -> dict:
    return {
        "id": level.id,
        "name": level.name,
        "rank": level.rank,
        "subtitle": level.subtitle,
        "description": level.description,
        "price_cents": level.price_cents,
        "period_type": level.period_type,
        "period_label": PERIOD_LABELS.get(level.period_type, level.period_type),
        "sort": level.sort,
        "status": level.status,
    }


def entitlement_dict(ent: MemberEntitlement) -> dict:
    return {
        "code": ent.code,
        "name": ent.name,
        "description": ent.description,
        "enabled": bool(ent.enabled),
        "sort": ent.sort,
    }


def level_label(db: DbSession, rank: int) -> str:
    if rank <= BASE_RANK:
        return BASE_LEVEL_NAME
    row = db.scalar(
        select(MemberLevel).where(MemberLevel.rank == rank).order_by(MemberLevel.status.desc(), MemberLevel.sort.asc(), MemberLevel.id.asc()).limit(1)
    )
    return row.name if row else f"等级 {rank}"


# --------------------------------------------------------------------------- 种子数据

def ensure_seeded(db: DbSession, commit: bool = True) -> None:
    """幂等写入默认权益字典 / 等级卡 / 权益矩阵（缺失才补，不覆盖后台已有配置）。"""
    changed = False
    for item in DEFAULT_ENTITLEMENTS:
        if db.get(MemberEntitlement, item["code"]) is None:
            db.add(MemberEntitlement(**item))
            changed = True
    db.flush()

    if (db.scalar(select(func.count()).select_from(MemberLevel)) or 0) == 0:
        for item in DEFAULT_LEVELS:
            db.add(MemberLevel(**item))
            changed = True
        db.flush()

    if (db.scalar(select(func.count()).select_from(LevelEntitlement)) or 0) == 0:
        for rank, code, text_only in DEFAULT_MATRIX:
            db.add(LevelEntitlement(rank=rank, code=code, text_only=text_only, custom_text=""))
            changed = True
    if changed and commit:
        db.commit()


# --------------------------------------------------------------------------- 会员有效性 / 权益校验

def active_memberships(db: DbSession, user_id: int, now: datetime | None = None) -> list[UserMembership]:
    now = now or utcnow()
    rows = db.scalars(
        select(UserMembership).where(
            UserMembership.user_id == user_id,
            UserMembership.revoked_at.is_(None),
            UserMembership.start_at <= now,
            or_(UserMembership.expire_at.is_(None), UserMembership.expire_at > now),
        )
    ).all()
    return list(rows)


def active_rank(db: DbSession, user_id: int | None, now: datetime | None = None) -> int:
    """有效会员最大 rank；无有效会员返回 0（普通用户）。"""
    if not user_id:
        return BASE_RANK
    now = now or utcnow()
    rank = db.scalar(
        select(func.max(UserMembership.rank)).where(
            UserMembership.user_id == user_id,
            UserMembership.revoked_at.is_(None),
            UserMembership.start_at <= now,
            or_(UserMembership.expire_at.is_(None), UserMembership.expire_at > now),
        )
    )
    return int(rank or 0)


def current_membership(db: DbSession, user_id: int | None, now: datetime | None = None) -> dict:
    """当前生效会员（最高 rank；同 rank 终身优先，其次到期最晚）。无会员返回普通用户态。"""
    base = {
        "rank": BASE_RANK, "level_id": None, "level_name": BASE_LEVEL_NAME, "period_type": "free",
        "period_label": PERIOD_LABELS["free"], "start_at": None, "expire_at": None, "is_lifetime": False,
        "source": None, "operator_id": None, "order_id": None, "remark": "", "membership_id": None,
    }
    if not user_id:
        return base
    rows = active_memberships(db, user_id, now)
    if not rows:
        return base
    best = max(rows, key=lambda m: (m.rank, 1 if m.expire_at is None else 0, m.expire_at or datetime.min, m.start_at))
    # 年卡续费会生成一条 start_at=旧到期日 的待生效记录（active_memberships 过滤 start_at<=now 看不到它）；
    # 当前会员展示的到期日应体现续费顺延后的最晚到期日，避免前台在续费后仍显示旧有效期。
    expire_at = best.expire_at
    if best.period_type == PeriodType.YEARLY and expire_at is not None:
        latest = db.scalar(
            select(func.max(UserMembership.expire_at)).where(
                UserMembership.user_id == user_id,
                UserMembership.rank == best.rank,
                UserMembership.period_type == PeriodType.YEARLY,
                UserMembership.revoked_at.is_(None),
                UserMembership.expire_at.is_not(None),
                UserMembership.expire_at > expire_at,
                UserMembership.start_at <= (expire_at + _ONE_DAY),
            )
        )
        if latest is not None:
            expire_at = latest
    return {
        "rank": best.rank,
        "level_id": best.level_id,
        "level_name": best.level_name or level_label(db, best.rank),
        "period_type": best.period_type,
        "period_label": PERIOD_LABELS.get(best.period_type, best.period_type),
        "start_at": _iso(best.start_at),
        "expire_at": _iso(expire_at),
        "is_lifetime": best.expire_at is None,
        "source": best.source,
        "operator_id": best.operator_id,
        "order_id": best.order_id,
        "remark": best.remark or "",
        "membership_id": best.id,
    }


def membership_dict(m: UserMembership) -> dict:
    return {
        "id": m.id,
        "user_id": m.user_id,
        "level_id": m.level_id,
        "level_name": m.level_name,
        "rank": m.rank,
        "period_type": m.period_type,
        "period_label": PERIOD_LABELS.get(m.period_type, m.period_type),
        "start_at": _iso(m.start_at),
        "expire_at": _iso(m.expire_at),
        "is_lifetime": m.expire_at is None,
        "source": m.source,
        "order_id": m.order_id,
        "operator_id": m.operator_id,
        "remark": m.remark or "",
        "revoked_at": _iso(m.revoked_at),
        "created_at": _iso(m.created_at),
    }


def has_entitlement(db: DbSession, user_id: int | None, code: str, now: datetime | None = None) -> bool:
    """真实鉴权：权益总开关 enabled=1，且用户有效 rank 命中的阈值为 text_only=0。"""
    if not user_id:
        return False
    ent = db.get(MemberEntitlement, code)
    if ent is None or not ent.enabled:
        return False
    rank = active_rank(db, user_id, now)
    row = db.scalar(
        select(LevelEntitlement).where(
            LevelEntitlement.code == code,
            LevelEntitlement.rank <= rank,
            LevelEntitlement.text_only == False,  # noqa: E712
        ).limit(1)
    )
    return row is not None


def effective_entitlements(db: DbSession, user_id: int | None, now: datetime | None = None) -> list[dict]:
    """该用户当前真实生效的权益清单（按字典 sort 排序）。"""
    if not user_id:
        return []
    rank = active_rank(db, user_id, now)
    defs = db.scalars(
        select(MemberEntitlement).where(MemberEntitlement.enabled == True).order_by(MemberEntitlement.sort.asc(), MemberEntitlement.code.asc())  # noqa: E712
    ).all()
    result: list[dict] = []
    for ent in defs:
        row = db.scalar(
            select(LevelEntitlement).where(
                LevelEntitlement.code == ent.code,
                LevelEntitlement.rank <= rank,
                LevelEntitlement.text_only == False,  # noqa: E712
            ).limit(1)
        )
        if row is not None:
            result.append({
                "code": ent.code,
                "name": row.custom_text or ent.name,
                "description": ent.description,
                "enabled": True,
            })
    return result


# --------------------------------------------------------------------------- 权益矩阵 / 会员中心数据

def _matrix_ranks(db: DbSession) -> list[int]:
    ranks = {BASE_RANK}
    for r in db.scalars(select(MemberLevel.rank)).all():
        ranks.add(int(r))
    for r in db.scalars(select(LevelEntitlement.rank)).all():
        ranks.add(int(r))
    return sorted(ranks)


def build_matrix(db: DbSession) -> dict:
    """权益对比矩阵：行=权益，列=rank；单元格按「rank 及以上继承」取该列命中的最高阈值配置。"""
    ranks = _matrix_ranks(db)
    levels = list(db.scalars(select(MemberLevel).order_by(MemberLevel.rank.asc(), MemberLevel.sort.asc(), MemberLevel.id.asc())).all())
    columns = [{"rank": BASE_RANK, "name": BASE_LEVEL_NAME, "price_cents": 0, "period_type": "free"}]
    for r in ranks:
        if r == BASE_RANK:
            continue
        cand = [l for l in levels if l.rank == r]
        on_cand = [l for l in cand if l.status == "on"]
        pick = (on_cand or cand or [None])[0]
        columns.append({
            "rank": r,
            "name": pick.name if pick else f"等级 {r}",
            "price_cents": min((l.price_cents for l in on_cand), default=(pick.price_cents if pick else 0)),
            "period_type": pick.period_type if pick else PeriodType.YEARLY,
        })

    ents = list(db.scalars(select(MemberEntitlement).order_by(MemberEntitlement.sort.asc(), MemberEntitlement.code.asc())).all())
    cfg_rows = list(db.scalars(select(LevelEntitlement)).all())
    cfg_by_code: dict[str, list[LevelEntitlement]] = {}
    for row in cfg_rows:
        cfg_by_code.setdefault(row.code, []).append(row)

    rows: list[dict] = []
    cells: dict[str, dict] = {}
    for ent in ents:
        code_cfgs = sorted(cfg_by_code.get(ent.code, []), key=lambda r: r.rank)
        row_cells: dict[str, dict | None] = {}
        for col in columns:
            r = col["rank"]
            matched = [c for c in code_cfgs if c.rank <= r]
            if not matched:
                row_cells[str(r)] = None
                continue
            cfg = matched[-1]
            active = bool(ent.enabled) and not bool(cfg.text_only)
            cell = {
                "configured": True,
                "threshold_rank": cfg.rank,
                "text_only": bool(cfg.text_only),
                "enabled": bool(ent.enabled),
                "text": cfg.custom_text or ent.name,
                "state": "active" if active else "coming",
            }
            row_cells[str(r)] = cell
            cells[f"{r}:{ent.code}"] = cell
        rows.append({
            "code": ent.code,
            "name": ent.name,
            "description": ent.description,
            "enabled": bool(ent.enabled),
            "sort": ent.sort,
            "cells": row_cells,
        })
    return {
        "ranks": ranks,
        "columns": columns,
        "rows": rows,
        "cells": cells,
        "config": [
            {"rank": c.rank, "code": c.code, "text_only": bool(c.text_only), "custom_text": c.custom_text or ""}
            for c in cfg_rows
        ],
    }


def plans_payload(db: DbSession, user_id: int | None = None) -> dict:
    """/api/member/plans：上架等级卡 + 权益矩阵 + 当前会员态。"""
    levels = list(db.scalars(
        select(MemberLevel).where(MemberLevel.status == "on").order_by(MemberLevel.rank.asc(), MemberLevel.sort.asc(), MemberLevel.id.asc())
    ).all())
    matrix = build_matrix(db)
    # 按 rank 归组卡
    grouped: dict[int, list[MemberLevel]] = {}
    for l in levels:
        grouped.setdefault(l.rank, []).append(l)
    columns: list[dict] = [{
        "rank": BASE_RANK, "name": BASE_LEVEL_NAME, "subtitle": "注册即得", "description": "免费注册即享基础权益",
        "price_cents": 0, "period_type": "free", "cards": [], "purchasable": False,
    }]
    for r in sorted(grouped):
        cards = grouped[r]
        first = cards[0]
        columns.append({
            "rank": r,
            "name": first.name,
            "subtitle": first.subtitle,
            "description": first.description,
            "price_cents": min(c.price_cents for c in cards),
            "period_type": first.period_type,
            "cards": [level_dict(c) for c in cards],
            "purchasable": True,
        })
    current = None
    if user_id:
        current = current_membership(db, user_id)
        current["entitlements"] = effective_entitlements(db, user_id)
    return {
        "base": {"rank": BASE_RANK, "name": BASE_LEVEL_NAME, "price_cents": 0, "period_type": "free"},
        "levels": [level_dict(l) for l in levels],
        "columns": columns,
        "matrix": matrix,
        "current": current,
    }


# --------------------------------------------------------------------------- 课程 / 资源会员判定

def course_member_ok(db: DbSession, user: User | None, course, now: datetime | None = None) -> tuple[bool, int]:
    """课程级「会员免费看课」判定：返回 (是否放行, 用户有效 rank)。"""
    if user is None or not bool(course.member_free):
        return False, 0
    base_rank = active_rank(db, user.id, now)
    need = int(course.member_free_level or 1)
    if base_rank <= 0 or base_rank < need:
        return False, base_rank
    if not has_entitlement(db, user.id, "member_free_course", now):
        return False, base_rank
    return True, base_rank


def resource_free_download(db: DbSession, user: User | None, now: datetime | None = None) -> bool:
    if user is None:
        return False
    return has_entitlement(db, user.id, "free_download", now)


# --------------------------------------------------------------------------- 会员下单 / 履约

def validate_member_order(db: DbSession, user: User, level: MemberLevel | None, now: datetime | None = None) -> None:
    if level is None or level.status != "on":
        raise api_error(404, "level_not_found", "会员等级不存在或已下架")
    if level.period_type not in (PeriodType.YEARLY, PeriodType.LIFETIME):
        raise api_error(400, "invalid_period", "会员周期配置无效")
    if level.price_cents < 0:
        raise api_error(400, "invalid_price", "会员价格配置无效")
    now = now or utcnow()
    rows = active_memberships(db, user.id, now)
    if any(m.period_type == PeriodType.LIFETIME and m.rank >= level.rank for m in rows):
        raise api_error(409, "already_lifetime", "你已拥有该等级或更高的终身会员，无需重复开通")
    cur_rank = max((m.rank for m in rows), default=0)
    if level.rank < cur_rank:
        raise api_error(409, "already_higher_level", "你当前会员等级更高，无需购买该等级")


def fulfill_member_order(db: DbSession, order) -> UserMembership:
    """支付成功 / 人工开通后的会员履约（幂等：order_id 唯一）。续费从现有到期日顺延。"""
    existing = db.scalar(select(UserMembership).where(UserMembership.order_id == order.id))
    if existing is not None:
        return existing
    level = db.get(MemberLevel, order.level_id) if order.level_id else None
    if level is None:
        raise api_error(400, "level_not_found", "会员等级不存在，无法开通会员")
    # 截断到秒：MySQL DATETIME(0) 会对小数秒四舍五入，若 start_at 落到「未来」<1 秒，
    # 紧接其后的会员判定会误判为尚未生效（表现为支付成功后瞬间仍显示普通用户）。
    now = utcnow().replace(microsecond=0)
    if level.period_type == PeriodType.LIFETIME:
        start_at, expire_at = now, None
    else:
        rows = db.scalars(
            select(UserMembership).where(
                UserMembership.user_id == order.user_id,
                UserMembership.rank == level.rank,
                UserMembership.period_type == PeriodType.YEARLY,
                UserMembership.revoked_at.is_(None),
                UserMembership.expire_at.is_not(None),
                UserMembership.expire_at > now,
            )
        ).all()
        base = max((r.expire_at for r in rows if r.expire_at), default=None)
        start_at = base if (base is not None and base > now) else now
        expire_at = add_years(start_at)
    m = UserMembership(
        user_id=order.user_id,
        level_id=level.id,
        level_name=level.name,
        rank=level.rank,
        period_type=level.period_type,
        start_at=start_at,
        expire_at=expire_at,
        source=order.source,
        order_id=order.id,
        operator_id=order.operator_id,
        remark=order.remark or "",
    )
    db.add(m)
    db.flush()
    return m


def revoke_memberships_for_order(db: DbSession, order_id: int, now: datetime | None = None) -> int:
    now = now or utcnow()
    rows = db.scalars(
        select(UserMembership).where(UserMembership.order_id == order_id, UserMembership.revoked_at.is_(None))
    ).all()
    n = 0
    for m in rows:
        m.revoked_at = now
        n += 1
    return n