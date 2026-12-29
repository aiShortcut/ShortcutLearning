"""幂等播种「项目生态」演示数据（写入 ShortcutLearning 本地 MySQL 的 projects 表）。

只插入不存在的项目（按 url 判重），不会覆盖后台已编辑过的记录。

用法：
    backend\\.venv\\Scripts\\python.exe backend\\scripts\\seed_projects.py
"""
from __future__ import annotations

import sys
from pathlib import Path

BACKEND = Path(__file__).resolve().parents[1]
if str(BACKEND) not in sys.path:
    sys.path.insert(0, str(BACKEND))

from sqlalchemy import select  # noqa: E402

from app.db import Base, SessionLocal, engine  # noqa: E402
from app.models import ContentStatus, Project  # noqa: E402

SEEDS = [
    {
        "name": "ShortcutSSO",
        "tagline": "ShortcutSSO 统一账号中心：一次登录，接入生态内所有应用",
        "description": "ShortcutSSO 是生态的统一身份底座：只做认证不做授权，输出标准 OIDC（Authorization Code + PKCE），支持用户名密码、手机验证码、邮箱验证码、Google、微信扫码登录。",
        "url": "http://127.0.0.1:8000",
        "emoji": "🔐",
        "color": "#E7E0FF",
        "category": "账号与安全",
        "tags": "OIDC,统一登录,SSO",
        "sort": 10,
    },
    {
        "name": "ShortcutLearning",
        "tagline": "快捷键知识付费 + Agent 技能包：课程、效率豆、技能包一站学",
        "description": "ShortcutLearning 是接入 ShortcutSSO 的知识付费站点：视频 / 图文课程、效率豆签到与消费、资源下载，以及面向会员展示的 Agent 技能包。",
        "url": "http://127.0.0.1:8200",
        "emoji": "⚡",
        "color": "#FFF1BF",
        "category": "知识付费",
        "tags": "快捷键,课程,技能包",
        "sort": 20,
    },
]


def main() -> int:
    Base.metadata.create_all(bind=engine)
    db = SessionLocal()
    try:
        created, skipped = 0, 0
        for item in SEEDS:
            exists = db.scalar(select(Project).where(Project.url == item["url"]))
            if exists is not None:
                skipped += 1
                print(f"SKIP  {item['name']}（已存在 id={exists.id}）")
                continue
            p = Project(status=ContentStatus.PUBLISHED, **item)
            db.add(p)
            db.commit()
            db.refresh(p)
            created += 1
            print(f"NEW   {p.name} id={p.id} url={p.url}")
        print(f"done: created={created} skipped={skipped}")
    finally:
        db.close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())