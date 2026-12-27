"""微信支付 v3 Native 下单 + 回调验签/解密；SL_PAY_MOCK=true 时走站内模拟支付。"""
from __future__ import annotations

import base64
import json
import time
from pathlib import Path

import httpx
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import padding
from cryptography.hazmat.primitives.ciphers.aead import AESGCM

from .config import settings

WECHAT_API = "https://api.mch.weixin.qq.com"


def is_mock() -> bool:
    return bool(settings.pay_mock)


def mock_pay_url(order_no: str) -> str:
    return f"{settings.base_url.rstrip('/')}/pay/mock?order_no={order_no}"


def _rsa_sign(message: str, private_key_pem: bytes) -> str:
    key = serialization.load_pem_private_key(private_key_pem, password=None)
    sig = key.sign(message.encode("utf-8"), padding.PKCS1v15(), hashes.SHA256())
    return base64.b64encode(sig).decode("ascii")


def _auth_header(method: str, url_path: str, body: str) -> str:
    pem = Path(settings.wechat_private_key_path).read_bytes()
    ts = str(int(time.time()))
    nonce = base64.b16encode(time.time_ns().to_bytes(8, "big")).decode("ascii").lower()[:32]
    msg = f"{method}\n{url_path}\n{ts}\n{nonce}\n{body}\n"
    signature = _rsa_sign(msg, pem)
    return (
        'WECHATPAY2-SHA256-RSA2048 '
        f'mchid="{settings.wechat_mchid}",nonce_str="{nonce}",signature="{signature}",'
        f'timestamp="{ts}",serial_no="{settings.wechat_cert_serial}"'
    )


def create_native_code_url(order_no: str, description: str, amount_cents: int) -> str:
    """返回微信 Native 支付二维码链接 code_url。mock 模式返回站内模拟支付页地址。"""
    if is_mock():
        return mock_pay_url(order_no)
    if not (settings.wechat_mchid and settings.wechat_appid and settings.wechat_cert_serial and settings.wechat_private_key_path):
        raise RuntimeError("微信支付配置不完整（SL_WECHAT_MCHID / APPID / CERT_SERIAL / PRIVATE_KEY_PATH）")
    url_path = "/v3/pay/transactions/native"
    body_obj = {
        "appid": settings.wechat_appid,
        "mchid": settings.wechat_mchid,
        "description": description[:120],
        "out_trade_no": order_no,
        "notify_url": settings.wechat_notify,
        "amount": {"total": int(amount_cents), "currency": "CNY"},
    }
    body = json.dumps(body_obj, ensure_ascii=False, separators=(",", ":"))
    headers = {
        "Authorization": _auth_header("POST", url_path, body),
        "Content-Type": "application/json",
        "Accept": "application/json",
        "User-Agent": "ShortcutLearning/1.0",
    }
    resp = httpx.post(WECHAT_API + url_path, content=body.encode("utf-8"), headers=headers, timeout=15.0)
    if resp.status_code != 200:
        raise RuntimeError(f"微信下单失败（HTTP {resp.status_code}）：{resp.text[:200]}")
    data = resp.json()
    code_url = data.get("code_url")
    if not code_url:
        raise RuntimeError(f"微信下单未返回 code_url：{data}")
    return code_url


def verify_notify_signature(headers: dict, raw_body: bytes) -> bool:
    """用微信支付平台证书验签（未配置平台证书时跳过，仅解密；生产必须配置）。"""
    cert_path = settings.wechat_platform_cert_path
    if not cert_path:
        return True
    ts = headers.get("wechatpay-timestamp") or headers.get("Wechatpay-Timestamp") or ""
    nonce = headers.get("wechatpay-nonce") or headers.get("Wechatpay-Nonce") or ""
    sig = headers.get("wechatpay-signature") or headers.get("Wechatpay-Signature") or ""
    if not (ts and nonce and sig):
        return False
    try:
        from cryptography import x509

        cert = x509.load_pem_x509_certificate(Path(cert_path).read_bytes())
        message = f"{ts}\n{nonce}\n".encode("utf-8") + raw_body + b"\n"
        cert.public_key().verify(base64.b64decode(sig), message, padding.PKCS1v15(), hashes.SHA256())
        return True
    except Exception:
        return False


def decrypt_notify(raw_body: bytes, headers: dict) -> dict:
    """解析微信回调 JSON → 解密 resource → 返回明文交易对象（含 out_trade_no / transaction_id / trade_state / amount.total）。"""
    if not verify_notify_signature(headers, raw_body):
        raise ValueError("回调验签失败")
    body = json.loads(raw_body.decode("utf-8"))
    res = body.get("resource") or {}
    key = settings.wechat_api_v3_key.encode("utf-8")
    if len(key) != 32:
        raise ValueError("SL_WECHAT_API_V3_KEY 必须为 32 字节")
    aesgcm = AESGCM(key)
    plaintext = aesgcm.decrypt(
        (res.get("nonce") or "").encode("utf-8"),
        base64.b64decode(res.get("ciphertext") or ""),
        (res.get("associated_data") or "").encode("utf-8"),
    )
    return json.loads(plaintext.decode("utf-8"))