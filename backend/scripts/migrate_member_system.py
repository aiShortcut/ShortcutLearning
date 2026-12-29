"""会员体系迁移脚本（幂等，默认作用于 backend/.env 的数据库）。

步骤：
1) 创建 5 张新表（member_levels / member_entitlements / level_entitlements / user_memberships / user_sessions）；
2) 给已有 orders / courses 表补列（MySQL 使用 ALTER；SQLite 仅新建表，旧表需重建库）；
3) 播种 13 条权益字典、2 张默认等级卡（VIP 年卡 299 元 / 共创者终身 1999 元）与默认权益矩阵。

用法（在 backend 目录）：
    .venv\\Scripts\\python.exe scripts\\migrate_member_system.py            # 执行迁移
    .venv\\Scripts\\python.exe scripts\\migrate_member_system.py --check    # 只检查缺哪些列，不改动
"""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

BACKEND_DIR = Path(__file__).resolve().parents[1]
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from sqlalchemy import inspect, text  # noqa: E402

from app import members  # noqa: E402
from app.db import Base, SessionLocal, engine  # noqa: E402
from app import models  # noqa: E402,F401  # 确保所有模型已注册到 Base.metadata


NEW_TABLES = ["member_levels", "member_entitlements", "level_entitlements", "user_memberships", "user_sessions"]

ORDER_COLUMNS = [
    ("order_type", "VARCHAR(16) NOT NULL DEFAULT 'course'"),
    ("level_id", "INT NULL"),
    ("period_type", "VARCHAR(16) NULL"),
    ("source", "VARCHAR(16) NOT NULL DEFAULT 'online'"),
    ("operator_id", "INT NULL"),
    ("remark", "VARCHAR(255) NOT NULL DEFAULT ''"),
    ("voucher_key", "VARCHAR(255) NULL"),
]

COURSE_COLUMNS = [
    ("member_free", "TINYINT(1) NOT NULL DEFAULT 0"),
    ("member_free_level", "TINYINT NOT NULL DEFAULT 1"),
]


def _columns(table: str) -> dict:
    insp = inspect(engine)
    if table not in insp.get_table_names():
        return {}
    return {c["name"]: c for c in insp.get_columns(table)}


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--check", action="store_true", help="只检查，不执行改动")
    args = ap.parse_args()
    dialect = engine.dialect.name
    print(f"[migrate] dialect={dialect} url={engine.url.render_as_string(hide_password=True)}")

    existing_tables = set(inspect(engine).get_table_names())
    missing_tables = [t for t in NEW_TABLES if t not in existing_tables]
    print(f"[migrate] 缺失新表: {missing_tables or '无'}")

    order_cols = _columns("orders")
    course_cols = _columns("courses")
    missing_order = [(n, d) for n, d in ORDER_COLUMNS if n not in order_cols]
    missing_course = [(n, d) for n, d in COURSE_COLUMNS if n not in course_cols]
    course_id_nullable = order_cols.get("course_id", {}).get("nullable", True)
    print(f"[migrate] orders 缺列: {[n for n, _ in missing_order] or '无'}；course_id 可空: {course_id_nullable}")
    print(f"[migrate] courses 缺列: {[n for n, _ in missing_course] or '无'}")

    if args.check:
        return 0

    # 1) 新表
    Base.metadata.create_all(bind=engine, tables=[Base.metadata.tables[t] for t in NEW_TABLES if t in Base.metadata.tables])
    print("[migrate] 新表已就绪")

    # 2) 扩列
    if dialect == "mysql":
        stmts: list[str] = []
        if not course_id_nullable:
            stmts.append("ALTER TABLE orders MODIFY COLUMN course_id INT NULL")
        for name, ddl in missing_order:
            stmts.append(f"ALTER TABLE orders ADD COLUMN {name} {ddl}")
        for name, ddl in missing_course:
            stmts.append(f"ALTER TABLE courses ADD COLUMN {name} {ddl}")
        # 索引：存在才跳过（MySQL 8 不支持 ADD INDEX IF NOT EXISTS，用异常兜底）
        stmts += [
            "ALTER TABLE orders ADD INDEX ix_orders_type_status (order_type, status)",
            "ALTER TABLE orders ADD INDEX ix_orders_source (source)",
            "ALTER TABLE courses ADD INDEX ix_courses_member_free (member_free)",
        ]
        with engine.begin() as conn:
            for s in stmts:
                try:
                    conn.execute(text(s))
                    print(f"[migrate] OK  {s}")
                except Exception as exc:  # 重复索引 / 重复列等幂等场景
                    msg = str(getattr(exc, "orig", exc))
                    if "Duplicate" in msg or "duplicate" in msg or "1060" in msg or "1061" in msg:
                        print(f"[migrate] SKIP {s}（已存在）")
                    else:
                        raise
    elif dialect == "sqlite":
        print("[migrate] SQLite：新表由 create_all 建好；SQLite 不支持原地 ALTER 补列，测试库直接重建即可。")
        # 尽力补列（SQLite 支持 ADD COLUMN）
        with engine.begin() as conn:
            for name, ddl in missing_order + missing_course:
                tbl = "orders" if (name, ddl) in missing_order else "courses"
                # course_id 可空无法在 SQLite 原地改，跳过
                try:
                    conn.execute(text(f"ALTER TABLE {tbl} ADD COLUMN {name} {ddl.replace('TINYINT(1)', 'BOOLEAN').replace('TINYINT', 'INTEGER')}"))
                    print(f"[migrate] OK  {tbl}.{name}")
                except Exception as exc:
                    print(f"[migrate] SKIP {tbl}.{name}: {exc}")
    else:
        print(f"[migrate] 未知方言 {dialect}，跳过 ALTER；请手工核对表结构")

    # 3) 种子数据
    db = SessionLocal()
    try:
        members.ensure_seeded(db)
        from app.models import LevelEntitlement, MemberEntitlement, MemberLevel
        print(
            f"[migrate] 种子完成：权益字典 {db.query(MemberEntitlement).count()} 条，等级卡 {db.query(MemberLevel).count()} 张，"
            f"权益矩阵 {db.query(LevelEntitlement).count()} 条"
        )
    finally:
        db.close()
    print("[migrate] done")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())