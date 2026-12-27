from __future__ import annotations

import os
import tempfile

# 必须在导入 app 之前设置环境变量（pydantic-settings 优先读环境变量）
os.environ.setdefault("SL_ENV", "dev")
os.environ.setdefault("SL_SECRET_KEY", "unit-test-secret")
os.environ.setdefault("SL_DATABASE_URL", "sqlite://")
os.environ.setdefault("SL_MEDIA_DIR", tempfile.mkdtemp(prefix="sl_test_media_"))
os.environ.setdefault("SL_PAY_MOCK", "true")
os.environ.setdefault("SL_SSO_CLIENT_ID", "test-client-id")
os.environ.setdefault("SL_SSO_CLIENT_SECRET", "test-client-secret")
os.environ.setdefault("SL_SSO_REDIRECT_URI", "http://testserver/api/auth/callback")
os.environ.setdefault("SL_REGISTER_BONUS_BEANS", "50")
os.environ.setdefault("SL_CHECKIN_BONUS_BEANS", "5")
os.environ.setdefault("SL_TRIAL_SECONDS_DEFAULT", "180")
os.environ.setdefault("SL_ORDER_EXPIRE_HOURS", "48")

import pytest  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402
from sqlalchemy import create_engine  # noqa: E402
from sqlalchemy.orm import sessionmaker  # noqa: E402
from sqlalchemy.pool import StaticPool  # noqa: E402

from app import settings_store as _ss  # noqa: E402,F401
from app.db import Base, get_db  # noqa: E402
from app.main import app as fastapi_app  # noqa: E402


@pytest.fixture()
def db_factory():
    engine = create_engine("sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool)
    Base.metadata.create_all(engine)
    factory = sessionmaker(bind=engine, autoflush=False, autocommit=False, expire_on_commit=False)
    yield factory
    engine.dispose()


@pytest.fixture()
def app(db_factory):
    def _get_db():
        db = db_factory()
        try:
            yield db
        finally:
            db.close()

    fastapi_app.dependency_overrides[get_db] = _get_db
    yield fastapi_app
    fastapi_app.dependency_overrides.pop(get_db, None)


@pytest.fixture()
def client(app):
    return TestClient(app)


@pytest.fixture()
def db(db_factory):
    session = db_factory()
    try:
        yield session
    finally:
        session.close()