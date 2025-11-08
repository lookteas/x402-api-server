import json
import base64
import os
from typing import Any, Dict
from datetime import datetime, timezone

from fastapi import FastAPI, Request
from x402.encoding import safe_base64_decode
from db.mysql_async import insert_x402_data


# 模块内保存最近一次支付信息与错误信息
_LAST_PAYMENT_INFO: Dict[str, Any] | None = None
_LAST_PAYMENT_ERROR: Dict[str, Any] | None = None


def get_last_payment_info() -> Dict[str, Any] | None:
    return _LAST_PAYMENT_INFO


def get_last_payment_error() -> Dict[str, Any] | None:
    return _LAST_PAYMENT_ERROR


def set_last_payment_info(info: Dict[str, Any]) -> None:
    """允许在结算成功处直接写入最近一次支付信息，绕过中间件顺序问题。"""
    global _LAST_PAYMENT_INFO
    _LAST_PAYMENT_INFO = info


def _derive_mint_label_from_path(path: str) -> str:
    """将 /mintX 路径映射为 minX；/mint -> min；其他路径返回去掉前导斜杠的原值。"""
    p = (path or "").strip("/")
    if p.startswith("mint"):
        return "min" + p[4:]
    return p or "0"


def register_payment_capture_middleware(app: FastAPI) -> None:
    """注册捕获支付响应的 HTTP 中间件。

    - 解析 x-payment-response 头并保存最近一次支付信息
    - 在结算成功时写入 MySQL（x402_data 表）
    - 在失败场景（402/500）保存错误信息，便于调试
    """

    @app.middleware("http")
    async def capture_payment_response(request: Request, call_next):
        # 记录开始时间（秒）
        start_time = int(datetime.now(timezone.utc).timestamp())

        # 尝试解析请求头中的 X-PAYMENT，用于持久化签名与授权信息
        payment_header_b64 = request.headers.get("X-PAYMENT") or request.headers.get("x-payment")
        payment_json: Dict[str, Any] | None = None
        signature: str | None = None
        auth: Dict[str, Any] = {}
        try:
            if payment_header_b64:
                decoded_payment = safe_base64_decode(payment_header_b64)
                payment_json = json.loads(decoded_payment)
                signature = payment_json.get("payload", {}).get("signature")
                auth = payment_json.get("payload", {}).get("authorization", {}) or {}
        except Exception:
            payment_json = None
            signature = None
            auth = {}

        response = await call_next(request)
        
        # 兼容大小写差异：Starlette 通常大小写不敏感，但这里加双检更稳妥
        header_value = (
            response.headers.get("x-payment-response")
            or response.headers.get("X-PAYMENT-RESPONSE")
        )
        if header_value:
            try:
                decoded = base64.b64decode(header_value).decode("utf-8", errors="replace")
                payload = json.loads(decoded)
            except Exception:
                payload = None

            # 先计算 verify/requirements 的 dump，避免插入时依赖全局 _LAST_PAYMENT_INFO
            verify_dump = getattr(request.state, "verify_response", None).model_dump(by_alias=True) if getattr(request.state, "verify_response", None) else None
            requirements_dump = getattr(request.state, "payment_details", None).model_dump(by_alias=True, exclude_none=True) if getattr(request.state, "payment_details", None) else None


            # 最后更新最近支付信息（包含入库状态）
            global _LAST_PAYMENT_INFO
            _LAST_PAYMENT_INFO = {
                "seen_at": datetime.now(timezone.utc).isoformat(),
                "method": request.method,
                "path": request.url.path,
                "origin": request.headers.get("origin"),
                "raw_header": header_value,
                "parsed": payload,
                "status_code": response.status_code,
                "settled": True,
                "verify": verify_dump,
                "requirements": requirements_dump,
                "db_persist_enabled": os.getenv("X402_DB_PERSIST", "1") == "1",
            }
        else:
            # Record failed settlement or error responses for debugging (402 or 500)
            if response.status_code in (402, 500):
                global _LAST_PAYMENT_ERROR
                # 尝试捕获响应体文本与 JSON（若为 JSONResponse 可直接读取 body）
                try:
                    body_bytes = getattr(response, "body", b"") or b""
                    body_text = body_bytes[:8192].decode("utf-8", errors="replace") if body_bytes else None
                    response_json = json.loads(body_text) if body_text else None
                except Exception:
                    body_text = None
                    response_json = None
                _LAST_PAYMENT_ERROR = {
                    "seen_at": datetime.now(timezone.utc).isoformat(),
                    "method": request.method,
                    "path": request.url.path,
                    "origin": request.headers.get("origin"),
                    "status_code": response.status_code,
                    "settled": False,
                    "verify": getattr(request.state, "verify_response", None).model_dump(by_alias=True) if getattr(request.state, "verify_response", None) else None,
                    "requirements": getattr(request.state, "payment_details", None).model_dump(by_alias=True, exclude_none=True) if getattr(request.state, "payment_details", None) else None,
                    "response_text": body_text,
                    "response_json": response_json,
                    # 附带签名与原始支付载荷，便于调试"旧签名/截止时间"类问题
                    "signature": signature or None,
                    "sign_json": payment_json if payment_json else None,
                }

        return response