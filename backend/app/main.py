"""ShortcutLearning —— 快捷键知识付费 + Agent 技能包展示站（FastAPI 单服务：API + 静态站）。"""
from __future__ import annotations

import asyncio
import logging
from contextlib import asynccontextmanager, suppress
from pathlib import Path

from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles

from . import members, telemetry
from .config import settings
from .db import Base, SessionLocal, engine
from .routers import (
    admin,
    admin_camps,
    admin_members,
    auth,
    beans,
    blog,
    camps,
    catalog,
    learn,
    me,
    media,
    member,
    orders,
    projects,
    resources,
    skills,
)

STATIC_DIR = Path(__file__).resolve().parent / "static"
log = logging.getLogger("shortcutlearning")


def _close_orders_job() -> None:
    from .routers.orders import close_expired_orders

    db = SessionLocal()
    try:
        n = close_expired_orders(db)
        if n:
            log.info("closed %s expired orders", n)
    except Exception:  # pragma: no cover
        log.exception("close_expired_orders failed")
    finally:
        db.close()


async def _order_janitor(stop: asyncio.Event) -> None:
    while not stop.is_set():
        try:
            await asyncio.to_thread(_close_orders_job)
        except Exception:  # pragma: no cover
            pass
        try:
            await asyncio.wait_for(stop.wait(), timeout=1800)
        except asyncio.TimeoutError:
            continue


def _ensure_order_camp_column() -> None:
    """已有库的 orders 表不会由 create_all 自动加列：检测到缺失时安全 ALTER 补 camp_id。"""
    from sqlalchemy import inspect, text

    insp = inspect(engine)
    if "orders" not in insp.get_table_names():
        return
    cols = {c["name"] for c in insp.get_columns("orders")}
    if "camp_id" in cols:
        return
    with engine.begin() as conn:
        conn.execute(text("ALTER TABLE orders ADD COLUMN camp_id INTEGER NULL"))


@asynccontextmanager
async def lifespan(app: FastAPI):
    Base.metadata.create_all(bind=engine)
    try:
        _ensure_order_camp_column()
    except Exception:  # pragma: no cover
        log.exception("orders.camp_id migration failed")
    # 会员体系种子数据（幂等：仅补缺失的权益字典 / 等级卡 / 权益矩阵，不覆盖后台修改）
    try:
        db = SessionLocal()
        try:
            members.ensure_seeded(db)
        finally:
            db.close()
    except Exception:  # pragma: no cover - 表结构未迁移时不阻塞启动
        log.exception("member seed failed (run scripts/migrate_member_system.py)")
    stop = asyncio.Event()
    task = asyncio.create_task(_order_janitor(stop))
    # 部署实例心跳：异步执行，失败不阻塞、不影响主服务
    telemetry_stop = asyncio.Event()
    telemetry_task = asyncio.create_task(telemetry.telemetry_loop(telemetry_stop, app.version))
    try:
        yield
    finally:
        stop.set()
        task.cancel()
        telemetry_stop.set()
        telemetry_task.cancel()
        with suppress(asyncio.CancelledError):
            await telemetry_task


def create_app() -> FastAPI:
    app = FastAPI(title=settings.app_name, version="0.5.1", lifespan=lifespan)

    app.include_router(auth.router)
    app.include_router(catalog.router)
    app.include_router(learn.router)
    app.include_router(orders.router)
    app.include_router(beans.router)
    app.include_router(resources.router)
    app.include_router(skills.router)
    app.include_router(projects.router)
    app.include_router(blog.router)
    app.include_router(me.router)
    app.include_router(member.router)
    app.include_router(camps.router)
    app.include_router(media.router)
    app.include_router(admin.router)
    app.include_router(admin_camps.router)
    app.include_router(admin_members.router)

    @app.exception_handler(HTTPException)
    async def http_error_handler(request: Request, exc: HTTPException):
        detail = exc.detail
        if isinstance(detail, dict):
            body = {"code": detail.get("code", "error"), "message": detail.get("message", "")}
            for k, v in detail.items():
                if k not in ("code", "message"):
                    body[k] = v
        else:
            body = {"code": "error", "message": str(detail)}
        return JSONResponse(status_code=exc.status_code, content=body, headers=getattr(exc, "headers", None))

    @app.get("/healthz")
    def healthz():
        return {"ok": True, "app": settings.app_name, "env": settings.env}

    pages = [
        ("/", "index.html"),
        ("/courses", "courses.html"),
        ("/course/{course_id}", "course.html"),
        ("/camps", "camps.html"),
        ("/camp/{slug}", "camp.html"),
        ("/camp/{slug}/room", "camp-room.html"),
        ("/learn/{course_id}", "learn.html"),
        ("/resources", "resources.html"),
        ("/resource/{resource_id}", "resource.html"),
        ("/skills", "skills.html"),
        ("/skill/{slug}", "skill.html"),
        ("/projects", "projects.html"),
        ("/blog", "blog.html"),
        ("/blog/{slug}", "blogpost.html"),
        ("/about", "about.html"),
        ("/vip", "vip.html"),
        ("/me/membership", "membership.html"),
        ("/me", "me.html"),
        ("/login", "login.html"),
        ("/admin", "admin.html"),
        ("/pay/mock", "paymock.html"),
    ]

    def _page(name: str):
        def handler():
            return FileResponse(STATIC_DIR / name, media_type="text/html; charset=utf-8",
                                headers={"Cache-Control": "no-cache"})
        return handler

    for path, filename in pages:
        app.add_api_route(path, _page(filename), methods=["GET"], include_in_schema=False)

    assets_dir = STATIC_DIR / "assets"
    assets_dir.mkdir(parents=True, exist_ok=True)
    app.mount("/assets", StaticFiles(directory=str(assets_dir)), name="assets")
    return app


app = create_app()