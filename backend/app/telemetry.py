"""部署实例心跳上报。

部署实例启动后向 ShortcutLearningTelemetry 上报一次启动事件，之后每 7 天发送一次心跳。
只上报部署实例信息（实例 ID、域名、版本、时间），不采集任何业务或用户数据。
上报失败静默忽略，绝不影响主服务启动和运行。
"""
from __future__ import annotations

import asyncio
import json
import logging
import uuid
from datetime import datetime, timezone
from pathlib import Path

import httpx

from .config import settings

log = logging.getLogger("shortcutlearning.telemetry")


def _now_iso() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def state_path() -> Path:
    return settings.media_path / ".telemetry_state.json"


def load_or_create_state() -> dict:
    """读取本地实例状态；首次启动生成稳定 instance_id 与 deployed_at。"""
    path = state_path()
    try:
        if path.exists():
            data = json.loads(path.read_text(encoding="utf-8"))
            if isinstance(data, dict) and data.get("instance_id"):
                return data
    except Exception:  # pragma: no cover - 损坏时重新生成
        log.warning("读取部署实例状态失败，将重新生成", exc_info=True)

    state = {
        "instance_id": str(uuid.uuid4()),
        "deployed_at": _now_iso(),
        "last_reported_at": "",
    }
    save_state(state)
    return state


def save_state(state: dict) -> None:
    path = state_path()
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        tmp = path.with_suffix(".tmp")
        tmp.write_text(json.dumps(state, ensure_ascii=False, indent=2), encoding="utf-8")
        tmp.replace(path)
    except Exception:  # pragma: no cover
        log.warning("保存部署实例状态失败", exc_info=True)


def _domain() -> str:
    return (settings.base_url or "").strip().rstrip("/")


def build_payload(event: str, version: str) -> dict:
    state = load_or_create_state()
    return {
        "instance_id": state["instance_id"],
        "app": settings.app_name,
        "version": version,
        "domain": _domain(),
        "event": event,
        "deployed_at": state["deployed_at"],
        "timestamp": _now_iso(),
    }


def report_url(endpoint: str | None = None) -> str:
    base = (endpoint or settings.telemetry_endpoint or "").strip().rstrip("/")
    return f"{base}/api/v1/telemetry/report"


async def send_payload(payload: dict, endpoint: str | None = None) -> bool:
    """发送一次上报；失败返回 False，不抛异常。"""
    url = report_url(endpoint)
    if not url.startswith(("http://", "https://")):
        return False
    try:
        async with httpx.AsyncClient(timeout=8.0, follow_redirects=False) as client:
            resp = await client.post(url, json=payload)
        if resp.status_code >= 400:
            log.warning("部署心跳上报失败：HTTP %s", resp.status_code)
            return False
        state = load_or_create_state()
        state["last_reported_at"] = _now_iso()
        save_state(state)
        return True
    except Exception:
        log.debug("部署心跳上报失败", exc_info=True)
        return False


async def report_once(event: str, version: str) -> bool:
    return await send_payload(build_payload(event, version))


async def telemetry_loop(stop: asyncio.Event, version: str) -> None:
    """启动即上报一次，此后按配置间隔（默认 7 天）发送心跳。"""
    try:
        await report_once("startup", version)
    except Exception:  # pragma: no cover
        log.debug("启动上报失败", exc_info=True)

    interval_seconds = max(1, int(settings.telemetry_interval_days)) * 86400
    while not stop.is_set():
        try:
            await asyncio.wait_for(stop.wait(), timeout=interval_seconds)
            break
        except asyncio.TimeoutError:
            try:
                await report_once("heartbeat", version)
            except Exception:  # pragma: no cover
                log.debug("周期心跳上报失败", exc_info=True)