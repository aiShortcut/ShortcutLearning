"""ShortcutLearningPro 配置。全部可用 SL_<字段名大写> 环境变量覆盖，或写在 backend/.env。"""
from __future__ import annotations

from functools import lru_cache
from pathlib import Path

from pydantic_settings import BaseSettings, SettingsConfigDict

BACKEND_DIR = Path(__file__).resolve().parents[1]


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=str(BACKEND_DIR / ".env"), env_prefix="SL_", extra="ignore")

    app_name: str = "ShortcutLearningPro"
    env: str = "dev"  # dev / prod
    base_url: str = "http://127.0.0.1:8300"

    # 部署实例心跳（默认开启）：启动上报一次，之后每 N 天心跳一次
    telemetry_endpoint: str = "https://telemetry.kuaijiejian.xyz"
    telemetry_interval_days: int = 7

    # MySQL 8.0（docker compose：127.0.0.1:3309，库 shortcut_learning_pro）；单测覆盖成内存 SQLite
    database_url: str = "mysql+pymysql://sl:sl@127.0.0.1:3309/shortcut_learning_pro?charset=utf8mb4"
    redis_url: str = "redis://127.0.0.1:6382/0"

    # 会话：服务端会话表 user_sessions + 签名 Cookie（Cookie 值 = uid:exp:sid.sig）
    # Cookie 不按端口隔离（127.0.0.1:8200 与 :8300 共用），名字必须与 ShortcutLearning 的 sl_session 区分
    secret_key: str = "dev-secret-change-me"
    session_cookie_name: str = "slp_session"
    device_cookie_name: str = "slp_did"
    session_ttl_days: int = 30
    cookie_secure: bool = False
    # 同时在线终端数上限与超限策略：kick_oldest=踢最早活跃（默认） / reject_new=拒绝新登录
    max_user_sessions: int = 3
    session_limit_policy: str = "kick_oldest"
    session_touch_interval_seconds: int = 300

    # ShortcutSSO（OIDC 客户端，Authorization Code + PKCE）
    sso_issuer: str = "http://127.0.0.1:8000"
    sso_client_id: str = ""
    sso_client_secret: str = ""
    sso_redirect_uri: str = "http://127.0.0.1:8300/api/auth/callback"
    sso_scopes: str = "openid profile phone"

    # 私有媒体目录（默认 backend/media）
    media_dir: str = ""
    image_token_ttl_seconds: int = 0  # 图片公开访问，不签时效

    # 效率豆（默认值；后台「效率豆管理」可写入 site_settings 覆盖）
    register_bonus_beans: int = 50
    checkin_bonus_beans: int = 5
    checkin_streak_enabled: bool = False
    checkin_streak_steps: str = "1:5,3:10,7:20"  # 连签天数:奖励豆，逗号分隔

    # 试看默认分钟数 * 60；后台设置项 trial_seconds_default 可覆盖
    trial_seconds_default: int = 180

    # 订单
    order_expire_hours: int = 48
    pay_mock: bool = True  # true=不调微信，返回站内模拟支付页

    # 微信支付 v3（pay_mock=false 时生效）
    wechat_mchid: str = ""
    wechat_appid: str = ""
    wechat_api_v3_key: str = ""  # 32 字节 APIv3 密钥
    wechat_cert_serial: str = ""  # 商户 API 证书序列号
    wechat_private_key_path: str = ""  # 商户 API 私钥 apiclient_key.pem
    wechat_platform_cert_path: str = ""  # 微信支付平台证书（用于回调验签，可空=只解密不验签）
    wechat_notify_url: str = ""  # 空 = {base_url}/api/pay/wechat/notify

    @property
    def is_dev(self) -> bool:
        return self.env != "prod"

    @property
    def use_secure_cookie(self) -> bool:
        return bool(self.cookie_secure) or not self.is_dev

    @property
    def media_path(self) -> Path:
        return Path(self.media_dir) if self.media_dir else BACKEND_DIR / "media"

    @property
    def sso_issuer_url(self) -> str:
        return self.sso_issuer.rstrip("/")

    @property
    def wechat_notify(self) -> str:
        return self.wechat_notify_url or f"{self.base_url.rstrip('/')}/api/pay/wechat/notify"


@lru_cache
def get_settings() -> Settings:
    return Settings()


settings = get_settings()