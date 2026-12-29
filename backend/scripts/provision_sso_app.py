"""在本地 ShortcutSSO 中创建 / 复用 ShortcutLearningPro 的 OIDC 应用，并把 client_id / client_secret 写入 backend/.env。

用法（用能访问 httpx 的 venv 运行，如 Pro 自己的 venv）：
    E:\\localproject\\ShortcutLearningPro\\backend\\.venv\\Scripts\\python.exe backend\\scripts\\provision_sso_app.py

幂等：已存在同名应用则只更新配置，不重置密钥；只有新建或被 --reset-secret 才更新 .env 里的密钥。
只操作名为 ShortcutLearningPro 的应用，不会改动 ShortcutLearning 的 SSO 应用。
"""
from __future__ import annotations

import argparse
import re
import sys
from pathlib import Path

import httpx

ROOT = Path(__file__).resolve().parents[2]          # E:\localproject\ShortcutLearningPro
BACKEND = ROOT / "backend"
ENV_PATH = BACKEND / ".env"
CRED_PATH = ROOT / "docs" / ".sso_bootstrap_admin.txt"

SSO = "http://127.0.0.1:8000"
APP_NAME = "ShortcutLearningPro"
HOMEPAGE = "http://127.0.0.1:8300"
REDIRECT_URI = "http://127.0.0.1:8300/api/auth/callback"
POST_LOGOUT = "http://127.0.0.1:8300/"


def read_creds() -> tuple[str, str]:
    text = CRED_PATH.read_text(encoding="utf-8-sig")
    user = re.search(r"username:\s*(\S+)", text)
    pw = re.search(r"password:\s*(\S+)", text)
    if not user or not pw:
        raise SystemExit(f"无法从 {CRED_PATH} 解析账号密码")
    return user.group(1), pw.group(1)


def upsert_env(values: dict[str, str]) -> None:
    lines = ENV_PATH.read_text(encoding="utf-8").splitlines() if ENV_PATH.exists() else []
    for k, v in values.items():
        found = False
        for i, line in enumerate(lines):
            if line.startswith(k + "="):
                lines[i] = f"{k}={v}"
                found = True
                break
        if not found:
            lines.append(f"{k}={v}")
    ENV_PATH.write_text("\n".join(lines) + "\n", encoding="utf-8")


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--reset-secret", action="store_true")
    args = ap.parse_args()

    account, password = read_creds()
    client = httpx.Client(base_url=SSO, timeout=15.0, follow_redirects=False)
    r = client.post("/api/auth/signin", json={"account": account, "password": password})
    if r.status_code != 200:
        print("SSO 登录失败:", r.status_code, r.text[:300])
        return 1
    print("SSO 登录成功:", r.json().get("username"))

    apps = client.get("/api/console/apps").json()
    existing = next((a for a in apps if a["name"] == APP_NAME), None)
    body = {
        "name": APP_NAME,
        "homepage": HOMEPAGE,
        "redirect_uris": [REDIRECT_URI],
        "post_logout_uri": POST_LOGOUT,
        "login_methods": ["password", "code", "google", "wechat"],
        "allow_signup": True,
        "require_phone": False,
        "scopes": ["openid", "profile", "phone"],
    }
    secret: str | None = None
    if existing is None:
        r = client.post("/api/console/apps", json=body)
        if r.status_code != 201:
            print("创建应用失败:", r.status_code, r.text[:500])
            return 1
        data = r.json()
        app_id, secret = data["id"], data["client_secret"]
        print("已创建 SSO 应用:", app_id)
    else:
        app_id = existing["id"]
        r = client.patch(f"/api/console/apps/{app_id}", json=body)
        if r.status_code != 200:
            print("更新应用失败:", r.status_code, r.text[:500])
            return 1
        print("已复用 SSO 应用并刷新配置:", app_id)
        if args.reset_secret:
            r = client.post(f"/api/console/apps/{app_id}/secret/reset")
            if r.status_code != 200:
                print("重置密钥失败:", r.status_code, r.text[:300])
                return 1
            secret = r.json()["client_secret"]

    updates = {"SL_SSO_ISSUER": SSO, "SL_SSO_CLIENT_ID": app_id,
               "SL_SSO_REDIRECT_URI": REDIRECT_URI, "SL_SSO_SCOPES": "openid profile phone"}
    if secret:
        updates["SL_SSO_CLIENT_SECRET"] = secret
    upsert_env(updates)
    print("已写入 backend/.env:", ", ".join(k for k in updates if "SECRET" not in k),
          "(含密钥)" if secret else "(密钥沿用 .env 原值)")
    return 0


if __name__ == "__main__":
    sys.exit(main())